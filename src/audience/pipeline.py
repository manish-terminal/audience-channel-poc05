"""Runs every stage in order and writes the run directory. Only the collection stage touches the network."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from audience import audience as aud
from audience import channels as chn
from audience.adapters.base import AdapterResult, RawItem
from audience.adapters.hn import HNAdapter
from audience.adapters.manual import ManualAdapter
from audience.evidence import anchor_terms, clean_items, profile_terms
from audience.http import Budget, HttpClient
from audience.profile import ProfileError, build_profile, load_poc01, short_name
from audience.queries import Query, build_queries
from audience.schemas import AudienceReport, Coverage, Envelope, Market, RunInput

KNOWN_ADAPTERS = ("manual", "hn", "search", "youtube")
MIN_SUPPORTED_SEGMENTS = 3


class PipelineError(Exception):
    """Fatal run failure. exit_code tells the CLI which code to return."""

    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


@dataclass
class RunResult:
    run_dir: Path
    envelope: Envelope | None
    exit_code: int
    messages: list[str] = field(default_factory=list)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _run_id(product_id: str, when: datetime) -> str:
    short = hashlib.sha256(f"{product_id}{when.isoformat()}".encode()).hexdigest()[:6]
    return f"{product_id}-{when:%Y%m%dT%H%M%SZ}-{short}"


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _run_adapter(name: str, adapter, queries: list[Query], http: HttpClient) -> AdapterResult:
    try:
        return adapter.collect(queries, http)
    except Exception as e:  # one broken adapter must not kill the run
        return AdapterResult(status="error", errors=[f"{name}: {type(e).__name__}: {e}"])


def run_pipeline(
    input_path: Path,
    out_root: Path,
    adapters: list[str],
    max_queries: int = 20,
    max_requests: int = 40,
    cache_dir: Path = Path(".cache/http"),
    http: HttpClient | None = None,
) -> RunResult:
    # 1. input ------------------------------------------------------------------
    try:
        run_input = RunInput.model_validate_json(input_path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise PipelineError(f"input not found: {input_path}", 2) from e
    except ValidationError as e:
        raise PipelineError(f"invalid input {input_path.name}: {e}", 2) from e

    unknown = [a for a in adapters if a not in KNOWN_ADAPTERS]
    if unknown:
        raise PipelineError(f"unknown adapters: {unknown}", 2)

    base_dir = input_path.parent
    # 2. profile ----------------------------------------------------------------
    try:
        poc01 = load_poc01((base_dir / run_input.profile_path).resolve())
        profile, warnings = build_profile(poc01, run_input.overrides)
    except ProfileError as e:
        raise PipelineError(str(e), 2) from e
    if profile.product_id != run_input.product_id:
        raise PipelineError(
            f"product_id mismatch: input says {run_input.product_id!r}, profile says {profile.product_id!r}", 2)

    when = _now()
    run_id = _run_id(run_input.product_id, when)
    run_dir = out_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_json(run_dir / "input.json", json.loads(input_path.read_text(encoding="utf-8")))
    _write_json(run_dir / "profile.json", profile.model_dump())

    # 3. queries ----------------------------------------------------------------
    queries = build_queries(profile, max_queries=max_queries)
    _write_json(run_dir / "queries.json", [q.model_dump() for q in queries])

    # 4. collection (the only network stage) ------------------------------------
    budget = Budget(max_requests)
    http = http or HttpClient(budget, cache_dir=cache_dir)
    http.budget = budget
    adapter_status: dict[str, str] = {}
    adapter_errors: list[str] = []
    raw: list[RawItem] = []

    for name in adapters:
        if name == "manual":
            adapter = ManualAdapter(
                path=base_dir / f"manual_sources.{run_input.product_id}.jsonl",
                seed_urls=[str(u) for u in run_input.source_urls],
                terms=sorted(profile_terms(profile, short_name(profile.name))),
            )
        elif name == "hn":
            adapter = HNAdapter()
        else:  # search / youtube: keys are optional; this build does not implement them yet
            key = "TAVILY_API_KEY" if name == "search" else "YOUTUBE_API_KEY"
            if not os.environ.get(key):
                adapter_status[name] = "skipped_no_key"
                adapter_errors.append(f"{name}: skipped, {key} not set")
            else:
                adapter_status[name] = "error"
                adapter_errors.append(f"{name}: key present but adapter not implemented in this build")
            continue
        result = _run_adapter(name, adapter, queries, http)
        adapter_status[name] = result.status
        adapter_errors.extend(result.errors)
        raw.extend(result.items)

    _write_json(run_dir / "raw" / "evidence.json", [r.model_dump() for r in raw])

    # 5. clean ------------------------------------------------------------------
    terms = profile_terms(profile, short_name(profile.name))
    cleaned = clean_items(raw, terms, profile.excluded_terms, retrieved_at=when,
                          anchors=anchor_terms(profile, short_name(profile.name)))
    _write_json(run_dir / "derived" / "evidence.json", [e.model_dump() for e in cleaned.evidence])
    with (run_dir / "derived" / "dropped.jsonl").open("w", encoding="utf-8") as f:
        for d in cleaned.dropped:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    evidence = cleaned.evidence
    limitations: list[str] = [
        f"Counts describe this sample of {len(evidence)} kept evidence items only; they are not population estimates.",
        "Attribution availability unknown: no UTM, store-campaign or subscription data was provided.",
        "Community rules are summaries from the channel catalog and have not been manually verified.",
        "Intent and pain labels are rule-based keyword matches and can be wrong; spot-check the quotes.",
        "POC 01 gaps: its profile has no use cases, category or market, and its pain points are vendor-page hypotheses, used only as search seeds.",
    ]
    limitations.extend(warnings)
    if any(e.adapter == "hn" for e in evidence):
        limitations.append("Hacker News sample skews toward technical users.")
    for name, st in adapter_status.items():
        if st != "ok":
            limitations.append(f"Adapter {name} did not complete: {st}.")
    limitations.extend(adapter_errors)

    # 6. analyse ----------------------------------------------------------------
    extractions = aud.extract(evidence, profile)
    _write_json(run_dir / "derived" / "extractions.json", [x.__dict__ for x in extractions])
    pain_points = aud.build_pain_points(extractions, evidence)
    segments = aud.build_segments(profile, pain_points, evidence)
    supported_n = sum(1 for s in segments if s.supported)
    if supported_n < MIN_SUPPORTED_SEGMENTS:
        limitations.append(
            f"Supported segments: {supported_n} (target {MIN_SUPPORTED_SEGMENTS} not met). "
            "Thresholds were not lowered.")

    # 7. channels and content ---------------------------------------------------
    communities = chn.build_communities(evidence, segments)
    recs, not_observed = chn.build_channels(chn.load_catalog(), evidence, segments)
    if not_observed:
        limitations.append("Channels not observed in this sample (no recommendation made): "
                           + ", ".join(not_observed) + ".")
    pain_theme = {p.id: p.theme for p in pain_points}
    content = chn.build_content(segments, recs, extractions, pain_theme)

    # 8. status and envelope ----------------------------------------------------
    budget_hit = budget.used >= budget.max_requests or any(
        s == "quota_exhausted" for s in adapter_status.values())
    degraded = any(s in ("blocked", "quota_exhausted", "error", "skipped_no_key")
                   for s in adapter_status.values())
    if not evidence:
        status = "failed"
    elif degraded or budget_hit or supported_n < MIN_SUPPORTED_SEGMENTS:
        status = "partial"
    else:
        status = "complete"

    dropped_counts = dict(cleaned.counts)
    coverage = Coverage(
        queries_planned=len(queries),
        queries_executed=sum(1 for q in queries if any(a in adapter_status for a in q.adapters)),
        requests_used=budget.used,
        request_budget=budget.max_requests,
        adapters=adapter_status,  # type: ignore[arg-type]
        evidence_retrieved=len(raw),
        evidence_kept=len(evidence),
        dropped=dropped_counts,
    )
    report = AudienceReport(
        coverage=coverage,
        audience_segments=segments,
        pain_points=pain_points,
        communities=communities,
        channel_recommendations=recs,
        content_opportunities=content,
    )
    try:
        envelope = Envelope(
            product_id=run_input.product_id,
            run_id=run_id,
            generated_at=when,
            market=Market(country=run_input.market.country, language=run_input.market.language),
            status=status,  # type: ignore[arg-type]
            evidence=evidence,
            limitations=limitations,
            data=report,
        )
    except ValidationError as e:
        # The report is not trustworthy: write nothing claimed as valid.
        _write_json(run_dir / "report.failed.json", {"error": str(e)})
        raise PipelineError(f"report failed validation, nothing exported as valid: {e}", 1) from e

    _write_json(run_dir / "report.json", json.loads(envelope.model_dump_json()))
    (run_dir / "summary.md").write_text(render_summary(envelope, run_input), encoding="utf-8")

    exit_code = 1 if status == "failed" else 0
    messages = [f"status: {status}", f"evidence kept: {len(evidence)}",
                f"supported segments: {supported_n}", f"output: {run_dir}"]
    return RunResult(run_dir=run_dir, envelope=envelope, exit_code=exit_code, messages=messages)


def render_summary(env: Envelope, run_input: RunInput) -> str:
    d = env.data
    c = d.coverage
    lines = [
        f"# Audience & Channel Intelligence: {env.product_id}",
        "",
        f"- **Status:** {env.status}",
        f"- **Market:** {env.market.country} / {env.market.language}",
        f"- **Marketing goal:** {run_input.marketing_goal}",
        f"- **Run:** `{env.run_id}`",
        "",
        "## Sample coverage",
        f"- Queries planned / executed: {c.queries_planned} / {c.queries_executed}",
        f"- Requests used: {c.requests_used} of {c.request_budget} (cache hits are not counted)",
        f"- Evidence retrieved / kept: {c.evidence_retrieved} / {c.evidence_kept}",
        f"- Dropped: {', '.join(f'{k}={v}' for k, v in c.dropped.items()) or 'none'}",
        f"- Adapters: {', '.join(f'{k}={v}' for k, v in c.adapters.items())}",
        "",
        "## Audience segments (inferred)",
        "| id | use case | confidence | supported | evidence | hypothesis |",
        "|---|---|---|---|---|---|",
    ]
    for s in d.audience_segments:
        lines.append(f"| {s.id} | {s.use_case} | {s.confidence} | {'yes' if s.supported else 'no'} | "
                     f"{len(s.evidence_ids)} | {s.hypothesis} |")
    lines += ["", "## Pain points (observed in sample)"]
    for p in d.pain_points:
        lines.append(f"- **{p.theme}**: {p.sample_count} item(s), {p.distinct_domains} domain(s). "
                     f"Example: \"{p.quotes[0]}\" ({', '.join(p.evidence_ids[:3])})")
    lines += ["", "## Channels (ranked; rules are not verified)"]
    for r in d.channel_recommendations:
        lines.append(f"### {r.name}")
        lines.append(f"- {r.rationale}")
        lines.append(f"- Format: {r.suggested_format}; effort: {r.effort}; rules risk: {r.fit.rules_risk}")
        lines += [f"- Rule: {rule}" for rule in r.participation_rules]
    lines += ["", "## Content experiments"]
    for o in d.content_opportunities:
        lines.append(f"- **{o.topic}** ({o.intent}, channel: {o.channel}, audience: {o.audience_id})")
        lines.append(f"  - Action: {o.proposed_action}")
        lines.append("  - KPIs (no baselines or targets): " + ", ".join(k.name for k in o.kpis))
        if o.handoff:
            lines.append(f"  - Handoff: {o.handoff}")
    lines += ["", "## Limitations"] + [f"- {x}" for x in env.limitations]
    return "\n".join(lines) + "\n"
