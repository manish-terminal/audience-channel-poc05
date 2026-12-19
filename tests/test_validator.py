from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from audience.schemas import (AudienceReport, AudienceSegment, Coverage, Envelope, Evidence,
                              Market, PainPoint)

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
EXCERPT = "I can't learn gimp quickly."


def _env(pain=None, segs=None, evidence=None):
    ev = evidence if evidence is not None else [Evidence(
        evidence_id="ev_1", url="https://reddit.com/r/x/1", retrieved_at=NOW,
        source_type="discussion", excerpt=EXCERPT, content_hash="h", adapter="manual",
        domain="reddit.com")]
    pain = pain if pain is not None else [PainPoint(
        id="pp_1", statement="learn", theme="learn", intents=[], evidence_ids=["ev_1"],
        quotes=["I can't learn gimp quickly."], sample_count=1, distinct_domains=1)]
    segs = segs if segs is not None else []
    return Envelope(
        product_id="gimp", run_id="r1", generated_at=NOW, market=Market(country="IN", language="en"),
        status="partial", evidence=ev, limitations=["test"],
        data=AudienceReport(
            coverage=Coverage(queries_planned=1, queries_executed=1, requests_used=1,
                              request_budget=10, adapters={"manual": "ok"},
                              evidence_retrieved=1, evidence_kept=len(ev)),
            pain_points=pain, audience_segments=segs))


def _seg(**kw):
    base = dict(id="seg_01", use_case="edit photos", pain_point_ids=["pp_1"],
                evidence_ids=["ev_1"], confidence="low", hypothesis="h", supported=False)
    base.update(kw)
    return AudienceSegment(**base)


def test_valid_report_passes():
    _env(segs=[_seg()])


def test_unknown_evidence_id_rejected():
    with pytest.raises(ValidationError, match="unknown evidence"):
        _env(pain=[PainPoint(id="pp_1", statement="s", theme="t", intents=[],
                             evidence_ids=["ev_missing"], quotes=["x"],
                             sample_count=1, distinct_domains=1)])


def test_fabricated_quote_rejected():
    with pytest.raises(ValidationError, match="quote not found"):
        _env(pain=[PainPoint(id="pp_1", statement="s", theme="t", intents=[],
                             evidence_ids=["ev_1"], quotes=["Something nobody said"],
                             sample_count=1, distinct_domains=1)])


def test_segment_pointing_to_missing_pain_point_rejected():
    with pytest.raises(ValidationError, match="unknown pain points"):
        _env(segs=[_seg(pain_point_ids=["pp_99"])])


def test_wrong_sample_count_rejected():
    with pytest.raises(ValidationError, match="sample_count"):
        _env(pain=[PainPoint(id="pp_1", statement="s", theme="t", intents=[],
                             evidence_ids=["ev_1"], quotes=["I can't learn gimp quickly."],
                             sample_count=3, distinct_domains=1)])


def test_missing_evidence_list_rejected_by_schema():
    with pytest.raises(ValidationError):
        PainPoint(id="pp_1", statement="s", theme="t", intents=[], evidence_ids=[],
                  quotes=["q"], sample_count=1, distinct_domains=1)
