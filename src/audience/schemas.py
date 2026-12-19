"""All data shapes for POC 05. Every other module imports from here."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Intent = Literal["learning", "comparison", "purchase", "troubleshooting"]
SourceType = Literal["discussion", "qa", "article", "video", "review", "docs", "other"]
AdapterName = Literal["manual", "hn", "tavily", "youtube"]
Confidence = Literal["low", "medium", "high"]
Effort = Literal["low", "medium", "high"]
RunStatus = Literal["complete", "partial", "failed"]


class Strict(BaseModel):
    """Our own contracts: typos in field names must fail loudly."""

    model_config = ConfigDict(extra="forbid")


class External(BaseModel):
    """Another team's contract (POC 01): tolerate new fields."""

    model_config = ConfigDict(extra="ignore")


# --------------------------------------------------------------------------- input
class Market(Strict):
    country: str = Field(pattern=r"^[A-Z]{2}$")  # "IN"
    language: str = Field(min_length=2)  # "en"


class ProfileOverrides(Strict):
    """Facts POC 01 does not provide; a person fills these in the run input."""

    category: str
    use_cases: list[str] = []
    customer_problems: list[str] = []
    excluded_terms: list[str] = []


class RunInput(Strict):
    product_id: str
    profile_path: str  # relative to the input file
    overrides: ProfileOverrides
    market: Market
    marketing_goal: str
    source_urls: list[str] = []
    synthetic: bool = False


# ------------------------------------------------------------- POC 01 (external)
class SourcedClaim(External):
    """Mirrors growth-intelligence/internal/models/product.go SourcedClaim."""

    value: str
    source_url: str
    confidence: Literal["fact", "hypothesis"]


class Poc01Profile(External):
    product_id: str
    name: str
    website_url: str
    fetched_at: datetime
    positioning: SourcedClaim
    pricing: list[SourcedClaim] = []
    features: list[SourcedClaim] = []
    pain_points: list[SourcedClaim] = []


class ProductProfile(Strict):
    """What the rest of POC 05 uses. Built by profile.build_profile()."""

    product_id: str
    name: str
    category: str
    description: str
    use_cases: list[str]
    customer_problems: list[str]
    features: list[str] = []
    excluded_terms: list[str] = []
    seed_origin: dict[str, Literal["override", "poc01_fact", "poc01_hypothesis"]] = {}


# --------------------------------------------------------------------- evidence
class Evidence(Strict):
    evidence_id: str
    url: str
    retrieved_at: datetime
    source_type: SourceType
    excerpt: str = Field(max_length=600)
    content_hash: str
    adapter: AdapterName
    domain: str
    title: str | None = None
    published_at: str | None = None
    query_id: str | None = None


# ----------------------------------------------------------------------- report
class PainPoint(Strict):
    id: str
    statement: str
    theme: str
    intents: list[Intent]
    evidence_ids: list[str] = Field(min_length=1)
    quotes: list[str] = Field(min_length=1)
    sample_count: int = Field(ge=1)
    distinct_domains: int = Field(ge=1)
    basis: Literal["observed"] = "observed"


class AudienceSegment(Strict):
    id: str
    use_case: str
    pain_point_ids: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    confidence: Confidence
    hypothesis: str
    basis: Literal["inferred"] = "inferred"
    supported: bool


class Community(Strict):
    id: str
    platform: str
    name: str
    url: str
    audience_ids: list[str]
    evidence_ids: list[str] = Field(min_length=1)
    rules_url: str | None = None
    rules_status: Literal["verified_manual", "unverified", "unavailable"]


class ChannelFit(Strict):
    relevance: int = Field(ge=0, le=3)
    evidence_strength: int = Field(ge=0, le=3)
    rules_risk: Literal["low", "medium", "high"]
    effort: Effort


class ChannelRecommendation(Strict):
    name: str
    audience_ids: list[str]
    rationale: str
    participation_rules: list[str]
    suggested_format: str
    effort: Effort
    evidence_ids: list[str] = Field(min_length=1)
    fit: ChannelFit


class KPI(Strict):
    """Names are fixed. Baseline and target are always null: we never predict numbers."""

    name: Literal["qualified_traffic", "attributed_installs", "downstream_subscriptions"]
    measurement: str
    attribution_available: bool | None = None
    baseline: None = None
    target: None = None


class ContentOpportunity(Strict):
    id: str
    topic: str
    intent: Intent
    channel: str
    audience_id: str
    proposed_action: str
    kpis: list[KPI] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    handoff: str | None = None


class Coverage(Strict):
    queries_planned: int
    queries_executed: int
    requests_used: int
    request_budget: int
    adapters: dict[str, Literal["ok", "skipped_no_key", "quota_exhausted", "blocked", "error"]]
    evidence_retrieved: int
    evidence_kept: int
    dropped: dict[str, int] = {}


class AudienceReport(Strict):
    coverage: Coverage
    audience_segments: list[AudienceSegment] = []
    pain_points: list[PainPoint] = []
    communities: list[Community] = []
    channel_recommendations: list[ChannelRecommendation] = []
    content_opportunities: list[ContentOpportunity] = []


class Envelope(Strict):
    schema_version: Literal["1.0"] = "1.0"
    product_id: str
    run_id: str
    generated_at: datetime
    market: Market
    status: RunStatus
    evidence: list[Evidence]
    limitations: list[str]
    data: AudienceReport

    @model_validator(mode="after")
    def check_references(self) -> Envelope:
        """The anti-hallucination guard: every claim must point at real evidence."""
        ev = {e.evidence_id: e for e in self.evidence}
        d = self.data

        def need(ids: list[str], where: str) -> None:
            missing = [i for i in ids if i not in ev]
            if missing:
                raise ValueError(f"{where} cites unknown evidence: {missing}")

        for p in d.pain_points:
            need(p.evidence_ids, p.id)
            texts = [ev[i].excerpt for i in p.evidence_ids]
            for q in p.quotes:
                if not any(q in t for t in texts):
                    raise ValueError(f"{p.id} quote not found in its evidence: {q[:40]!r}")
            if p.sample_count != len(set(p.evidence_ids)):
                raise ValueError(f"{p.id} sample_count does not match its evidence")
            if p.distinct_domains != len({ev[i].domain for i in p.evidence_ids}):
                raise ValueError(f"{p.id} distinct_domains does not match its evidence")

        pp_ids = {p.id for p in d.pain_points}
        seg_ids = {s.id for s in d.audience_segments}
        for s in d.audience_segments:
            need(s.evidence_ids, s.id)
            if not set(s.pain_point_ids) <= pp_ids:
                raise ValueError(f"{s.id} references unknown pain points")
        for c in d.communities:
            need(c.evidence_ids, c.id)
            if not set(c.audience_ids) <= seg_ids:
                raise ValueError(f"community {c.id} references unknown segments")
        for c in d.channel_recommendations:
            need(c.evidence_ids, c.name)
            if not set(c.audience_ids) <= seg_ids:
                raise ValueError(f"channel {c.name} references unknown segments")
        for o in d.content_opportunities:
            need(o.evidence_ids, o.id)
            if o.audience_id not in seg_ids:
                raise ValueError(f"{o.id} references unknown segment")
        return self
