"""T14: communities, channel fit (ordinal, no fake precision) and content opportunities.

Channels are recommended only where evidence was observed. Each recommendation cites evidence IDs.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from audience.audience import Extraction, dominant_intent
from audience.schemas import (
    KPI,
    AudienceSegment,
    ChannelFit,
    ChannelRecommendation,
    Community,
    ContentOpportunity,
    Evidence,
    Intent,
)

CATALOG_PATH = Path(__file__).parent / "catalog" / "channels.yaml"
HN_GUIDELINES = "https://news.ycombinator.com/newsguidelines.html"


def load_catalog(path: Path = CATALOG_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _strength(n: int) -> int:
    if n == 0:
        return 0
    if n == 1:
        return 1
    if n <= 3:
        return 2
    return 3


def _on_domains(ev: Evidence, domains: list[str]) -> bool:
    return any(ev.domain == d or ev.domain.endswith("." + d) for d in domains)


# ------------------------------------------------------------- communities
def _community_key(ev: Evidence) -> tuple[str, str, str, str | None, str]:
    """(platform, name, url, rules_url, rules_status)"""
    parts = urlsplit(ev.url)
    if "reddit.com" in ev.domain and parts.path.startswith("/r/"):
        sub = parts.path.split("/")[2]
        return ("reddit", f"r/{sub}", f"https://www.reddit.com/r/{sub}/",
                f"https://www.reddit.com/r/{sub}/about/rules", "unverified")
    if "news.ycombinator.com" in ev.domain:
        return ("hacker_news", "Hacker News", "https://news.ycombinator.com/",
                HN_GUIDELINES, "unverified")
    return ("forum", ev.domain, f"https://{ev.domain}/", None, "unavailable")


def build_communities(evidence: list[Evidence], segments: list[AudienceSegment]) -> list[Community]:
    groups: dict[tuple, list[Evidence]] = defaultdict(list)
    for ev in evidence:
        groups[_community_key(ev)].append(ev)
    out: list[Community] = []
    for n, (key, evs) in enumerate(sorted(groups.items(), key=lambda kv: kv[0][1]), start=1):
        platform, name, url, rules_url, status = key
        ev_ids = {e.evidence_id for e in evs}
        seg_ids = [s.id for s in segments if ev_ids & set(s.evidence_ids)]
        out.append(Community(
            id=f"c_{n:02d}", platform=platform, name=name, url=url,
            audience_ids=seg_ids, evidence_ids=sorted(ev_ids),
            rules_url=rules_url, rules_status=status,  # type: ignore[arg-type]
        ))
    return out


# ---------------------------------------------------------------- channels
def build_channels(
    catalog: list[dict],
    evidence: list[Evidence],
    segments: list[AudienceSegment],
) -> tuple[list[ChannelRecommendation], list[str]]:
    """Returns (ranked recommendations, names of catalog channels not observed in the sample)."""
    recs: list[tuple[tuple, ChannelRecommendation]] = []
    not_observed: list[str] = []
    for entry in catalog:
        domains = entry.get("match_domains") or []
        ev_here = [e for e in evidence if domains and _on_domains(e, domains)]
        if not ev_here:
            not_observed.append(entry["name"])
            continue
        ev_ids = {e.evidence_id for e in ev_here}
        linked = [s for s in segments if ev_ids & set(s.evidence_ids)]
        supported = [s for s in linked if s.supported]
        strength = _strength(len(ev_here))
        relevance = min(3, len(supported))
        effort = entry["base_effort"]
        fit = ChannelFit(relevance=relevance, evidence_strength=strength,
                         rules_risk=entry["rules_risk"], effort=effort)
        rec = ChannelRecommendation(
            name=entry["name"],
            audience_ids=[s.id for s in linked],
            rationale=(f"{len(ev_here)} kept item(s) from this channel in the sample; "
                       f"{len(supported)} supported segment(s) link to them."),
            participation_rules=entry["participation_rules"],
            suggested_format=", ".join(entry["formats"]),
            effort=effort,
            evidence_ids=sorted(ev_ids),
            fit=fit,
        )
        order = {"low": 0, "medium": 1, "high": 2}
        key = (-relevance, -strength, order[fit.rules_risk], order[effort])
        recs.append((key, rec))
    recs.sort(key=lambda kv: kv[0])
    return [r for _, r in recs], not_observed


# ------------------------------------------------------- content opportunities
_TEMPLATES: dict[Intent, tuple[str, str, str | None]] = {
    "troubleshooting": (
        "Fixing common problems with {uc}",
        "Publish a step-by-step fix guide for '{uc}' that addresses: {theme}. "
        "Answer existing threads only where the answer genuinely helps, with disclosure.",
        None),
    "learning": (
        "Beginner guide: {uc}",
        "Create a beginner tutorial for {uc}, covering the steps people asked about.",
        None),
    "comparison": (
        "Choosing software for {uc}",
        "Publish a neutral explainer on choosing software for {uc}. No competitor claims here.",
        "competitor analysis POC"),
    "purchase": (
        "Is it worth paying for? {uc}",
        "Explain what is free versus paid for {uc}, and what the free option covers.",
        None),
}


def build_content(
    segments: list[AudienceSegment],
    recs: list[ChannelRecommendation],
    extractions: list[Extraction],
    pain_theme: dict[str, str],
) -> list[ContentOpportunity]:
    out: list[ContentOpportunity] = []
    for seg in segments:
        if not seg.supported:
            continue
        channel = next((r for r in recs if seg.id in r.audience_ids), None)
        if channel is None:
            continue
        intent = dominant_intent(seg, extractions)
        topic_t, action_t, handoff = _TEMPLATES[intent]
        theme = pain_theme.get(seg.pain_point_ids[0], "")
        out.append(ContentOpportunity(
            id=f"co_{len(out) + 1:02d}",
            topic=topic_t.format(uc=seg.use_case),
            intent=intent,
            channel=channel.name,
            audience_id=seg.id,
            proposed_action=action_t.format(uc=seg.use_case, theme=theme),
            kpis=[
                KPI(name="qualified_traffic", measurement="UTM-tagged link to web analytics"),
                KPI(name="attributed_installs", measurement="store campaign link",
                    attribution_available=None),
                KPI(name="downstream_subscriptions", measurement="subscription event tagged by campaign",
                    attribution_available=None),
            ],
            evidence_ids=seg.evidence_ids,
            handoff=handoff,
        ))
    return out
