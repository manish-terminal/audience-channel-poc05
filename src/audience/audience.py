"""T10 + T11: extract pain points and intent from evidence, then group them into themes and segments.

Rules only. Counts are counted from the sample, never estimated. No demographic traits.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from audience.evidence import tokens
from audience.schemas import (
    AudienceSegment,
    Confidence,
    Evidence,
    Intent,
    PainPoint,
    ProductProfile,
)

LEXICON_PATH = Path(__file__).parent / "lexicon" / "patterns.yaml"
INTENTS: tuple[Intent, ...] = ("learning", "comparison", "purchase", "troubleshooting")
THEME_JACCARD = 0.35
MAX_QUOTES = 5


@lru_cache(maxsize=1)
def _compiled() -> dict[str, list[re.Pattern[str]]]:
    raw = yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8"))
    return {group: [re.compile(p, re.IGNORECASE) for p in pats] for group, pats in raw.items()}


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


@dataclass
class Extraction:
    evidence_id: str
    quote: str  # exact sentence text from the excerpt
    intents: list[Intent]
    is_pain: bool
    matched_problem: str | None


def extract(evidence: list[Evidence], profile: ProductProfile) -> list[Extraction]:
    groups = _compiled()
    problem_tokens = {p: tokens(p) for p in profile.customer_problems}
    out: list[Extraction] = []
    for ev in evidence:
        for sentence in split_sentences(ev.excerpt):
            intents = [i for i in INTENTS if any(r.search(sentence) for r in groups.get(i, []))]
            is_pain = any(r.search(sentence) for r in groups.get("pain", []))
            if not intents and not is_pain:
                continue
            sent_tokens = tokens(sentence)
            best, best_overlap = None, 1  # need at least 2 shared tokens to match a problem
            for problem, ptoks in problem_tokens.items():
                overlap = len(sent_tokens & ptoks)
                if overlap > best_overlap:
                    best, best_overlap = problem, overlap
            out.append(Extraction(ev.evidence_id, sentence, intents, is_pain, best))
    return out


# --------------------------------------------------------------- themes (T11)
THEME_STOP = {
    # generic words that show up in pain sentences but say nothing about the problem
    "being", "cannot", "back", "lost", "still", "really", "much", "more", "just", "like",
    "people", "think", "know", "want", "make", "good", "best", "never", "even", "very",
}


def _theme_label(tokset_list: list[set[str]]) -> str:
    counts: Counter[str] = Counter()
    for ts in tokset_list:
        counts.update(t for t in ts if t not in THEME_STOP)
    top = [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    return ", ".join(top) if top else "unlabelled"


def _cluster(sets: list[set[str]]) -> list[list[int]]:
    """Single-link clustering by keyword Jaccard. Returns groups of indexes."""
    parent = list(range(len(sets)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            union = sets[i] | sets[j]
            if union and len(sets[i] & sets[j]) / len(union) >= THEME_JACCARD:
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(sets)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def build_pain_points(extractions: list[Extraction], evidence: list[Evidence]) -> list[PainPoint]:
    ev_by_id = {e.evidence_id: e for e in evidence}
    pain = [x for x in extractions if x.is_pain]
    groups: list[tuple[str, list[Extraction]]] = []

    by_problem: dict[str, list[Extraction]] = {}
    unmatched: list[Extraction] = []
    for x in pain:
        if x.matched_problem:
            by_problem.setdefault(x.matched_problem, []).append(x)
        else:
            unmatched.append(x)
    for problem in sorted(by_problem):
        groups.append((problem, by_problem[problem]))
    if unmatched:
        sets = [tokens(x.quote) for x in unmatched]
        for idxs in _cluster(sets):
            members = [unmatched[i] for i in sorted(idxs)]
            groups.append((_theme_label([tokens(m.quote) for m in members]), members))

    points: list[PainPoint] = []
    for n, (theme, members) in enumerate(groups, start=1):
        ev_ids = sorted({m.evidence_id for m in members})
        quotes = list(dict.fromkeys(m.quote for m in members))[:MAX_QUOTES]
        intents = sorted({i for m in members for i in m.intents}, key=INTENTS.index)
        domains = {ev_by_id[i].domain for i in ev_ids}
        points.append(
            PainPoint(
                id=f"pp_{n:02d}",
                statement=members[0].matched_problem or theme,
                theme=theme,
                intents=intents,  # may be empty: we never invent an intent
                evidence_ids=ev_ids,
                quotes=quotes,
                sample_count=len(ev_ids),
                distinct_domains=len(domains),
            )
        )
    return points


# ------------------------------------------------------------ segments (T11)
def confidence_for(n_items: int, n_domains: int, n_types: int) -> Confidence:
    if n_items >= 4 and n_domains >= 3 and n_types >= 2:
        return "high"
    if n_items >= 2 and n_domains >= 2:
        return "medium"
    return "low"


def _uc_matches(use_case: str, text: str) -> bool:
    uc = tokens(use_case)
    if not uc:
        return False
    need = max(1, math.ceil(len(uc) / 2))
    return len(uc & tokens(text)) >= need


def build_segments(
    profile: ProductProfile,
    pain_points: list[PainPoint],
    evidence: list[Evidence],
) -> list[AudienceSegment]:
    ev_by_id = {e.evidence_id: e for e in evidence}
    segments: list[AudienceSegment] = []
    for uc in profile.use_cases:
        for pp in pain_points:
            shared = sorted(
                i for i in pp.evidence_ids if _uc_matches(uc, ev_by_id[i].excerpt)
            )
            if not shared:
                continue
            n_domains = len({ev_by_id[i].domain for i in shared})
            n_types = len({ev_by_id[i].source_type for i in shared})
            conf = confidence_for(len(shared), n_domains, n_types)
            segments.append(
                AudienceSegment(
                    id=f"seg_{len(segments) + 1:02d}",
                    use_case=uc,
                    pain_point_ids=[pp.id],
                    evidence_ids=shared,
                    confidence=conf,
                    hypothesis=f"People trying to {uc} who report: {pp.theme}",
                    supported=conf in ("medium", "high"),
                )
            )
    return segments


def dominant_intent(segment: AudienceSegment, extractions: list[Extraction]) -> Intent:
    ids = set(segment.evidence_ids)
    counts: Counter[str] = Counter()
    for x in extractions:
        if x.evidence_id in ids:
            counts.update(x.intents)
    if not counts:
        return "learning"
    best = max(counts.items(), key=lambda kv: (kv[1], -INTENTS.index(kv[0])))  # type: ignore[arg-type]
    return best[0]  # type: ignore[return-value]
