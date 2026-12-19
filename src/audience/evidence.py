"""T8: turn raw items into clean Evidence records. Every drop is recorded with a reason."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from audience.adapters.base import RawItem
from audience.schemas import Evidence, ProductProfile, SourceType

TRACKING_PARAMS = {"fbclid", "gclid", "ref", "si", "feature"}
NEAR_DUP_THRESHOLD = 0.8
MIN_RELEVANT_TERMS = 2  # profile terms that must appear in an excerpt
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "you", "are", "not",
    "how", "can", "app", "tool", "tools", "software", "free", "use", "using", "make",
    "get", "all", "any", "more", "about", "into", "over", "also", "very", "its", "but",
}

PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),  # before @handle, or emails get half-replaced
    (re.compile(r"\bu/[A-Za-z0-9_-]+"), "[user]"),
    (re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,}"), "[user]"),
    (re.compile(r"(\+?\d[\d\s-]{8,}\d)"), "[phone]"),
]


def canonical_url(url: str) -> str:
    s = urlsplit(url.strip())
    host = s.netloc.lower().removeprefix("www.").removeprefix("m.")
    path, query = s.path, parse_qsl(s.query)
    if host == "youtu.be":
        host, query, path = "youtube.com", [("v", path.strip("/"))], "/watch"
    if host in ("old.reddit.com", "np.reddit.com"):
        host = "reddit.com"
    query = sorted((k, v) for k, v in query if not k.startswith("utm_") and k not in TRACKING_PARAMS)
    path = path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(query), ""))


def pii_scrub(text: str) -> str:
    for pattern, repl in PII_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def content_hash(text: str) -> str:
    norm = " ".join(text.lower().split())
    return hashlib.sha256(norm.encode()).hexdigest()


def shingles(text: str, n: int = 5) -> set[str]:
    w = text.lower().split()
    return {" ".join(w[i : i + n]) for i in range(max(1, len(w) - n + 1))}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if (a | b) else 0.0


def source_type(domain: str, path: str) -> SourceType:
    if any(k in domain for k in ("reddit", "forum", "community", "discuss")):
        return "discussion"
    if any(k in domain for k in ("quora", "stackexchange", "stackoverflow")):
        return "qa"
    if "youtube" in domain:
        return "video"
    if domain in ("play.google.com", "apps.apple.com"):
        return "review"
    if "/docs" in path or "/help" in path:
        return "docs"
    if "news.ycombinator.com" in domain:
        return "discussion"
    return "article"


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in STOPWORDS}


def anchor_terms(profile: ProductProfile, product_short_name: str) -> set[str]:
    """Terms that tie an excerpt to THIS product: the product name only.

    Category and use-case words are NOT anchors: "editor", "image", "design" match general
    discussion (a text editor, a design system), which a live HN run showed.
    Problems and features only add to the hit count.
    """
    return tokens(product_short_name) or set()


def profile_terms(profile: ProductProfile, product_short_name: str) -> set[str]:
    """All terms that count toward the relevance threshold."""
    parts = [*profile.use_cases, *profile.customer_problems, profile.category, *profile.features]
    return set().union(*(tokens(p) for p in parts)) | tokens(product_short_name)


@dataclass
class CleanResult:
    evidence: list[Evidence] = field(default_factory=list)
    dropped: list[dict] = field(default_factory=list)  # {url, reason, adapter}
    counts: dict[str, int] = field(default_factory=dict)

    def drop(self, item: RawItem, reason: str) -> None:
        self.dropped.append({"url": item.url, "reason": reason, "adapter": item.adapter})
        self.counts[reason] = self.counts.get(reason, 0) + 1


def clean_items(
    items: list[RawItem],
    terms: set[str],
    excluded_terms: list[str],
    retrieved_at: datetime,
    anchors: set[str] | None = None,
) -> CleanResult:
    anchors = anchors if anchors is not None else terms
    out = CleanResult()
    seen_urls: set[str] = set()
    kept_shingles: list[tuple[str, set[str]]] = []
    kept_ids: set[str] = set()
    excluded = [e.lower() for e in excluded_terms if e]

    for item in items:
        url = canonical_url(item.url)
        if url in seen_urls:
            out.drop(item, "duplicate_url")
            continue
        seen_urls.add(url)

        excerpt = pii_scrub(item.excerpt.strip())[:600]
        if not excerpt:
            out.drop(item, "empty_excerpt")
            continue

        ex_tokens = tokens(excerpt)
        hits = len(terms & ex_tokens)
        anchored = len(anchors & ex_tokens) >= 1
        lowered = excerpt.lower()
        excluded_hit = any(e in lowered for e in excluded)
        if not anchored or hits < MIN_RELEVANT_TERMS or (excluded_hit and hits < MIN_RELEVANT_TERMS + 1):
            out.drop(item, "irrelevant")
            continue

        sh = shingles(excerpt)
        if any(jaccard(sh, other) >= NEAR_DUP_THRESHOLD for _, other in kept_shingles):
            out.drop(item, "near_duplicate")
            continue

        digest = content_hash(excerpt)
        ev_id = "ev_" + digest[:12]
        if ev_id in kept_ids:
            out.drop(item, "duplicate_content")
            continue
        kept_ids.add(ev_id)
        kept_shingles.append((url, sh))

        parts = urlsplit(url)
        domain = parts.netloc
        out.evidence.append(
            Evidence(
                evidence_id=ev_id,
                url=url,
                retrieved_at=retrieved_at,
                source_type=source_type(domain, parts.path),
                excerpt=excerpt,
                content_hash=digest,
                adapter=item.adapter,  # type: ignore[arg-type]
                domain=domain,
                title=pii_scrub(item.title) if item.title else None,
                published_at=item.published_at,
                query_id=item.query_id,
            )
        )
    return out
