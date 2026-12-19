from datetime import datetime, timezone

from audience.audience import build_pain_points, build_segments, confidence_for, extract
from audience.profile import build_profile, load_poc01
from audience.schemas import Evidence, ProfileOverrides

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


def _ev(i, excerpt, domain, src="discussion"):
    return Evidence(evidence_id=f"ev_{i}", url=f"https://{domain}/{i}", retrieved_at=NOW,
                    source_type=src, excerpt=excerpt, content_hash=str(i),
                    adapter="manual", domain=domain)


def _profile(poc01_path):
    return build_profile(load_poc01(poc01_path), ProfileOverrides(
        category="image editor", use_cases=["edit photos"],
        customer_problems=["hard to learn"]))[0]


def test_troubleshooting_detected(poc01_path):
    ev = [_ev(1, "Gimp is not working on my laptop.", "reddit.com")]
    x = extract(ev, _profile(poc01_path))
    assert x and "troubleshooting" in x[0].intents


def test_comparison_detected(poc01_path):
    ev = [_ev(1, "GIMP vs Photoshop for beginners?", "quora.com", "qa")]
    assert any("comparison" in e.intents for e in extract(ev, _profile(poc01_path)))


def test_neutral_sentence_extracts_nothing(poc01_path):
    ev = [_ev(1, "The sky was blue over the hills.", "example.com", "article")]
    assert extract(ev, _profile(poc01_path)) == []


def test_quote_is_exact_substring_of_excerpt(poc01_path):
    text = "I can't learn gimp quickly. It is hard to learn layers. Thanks."
    ev = [_ev(1, text, "reddit.com")]
    for x in extract(ev, _profile(poc01_path)):
        assert x.quote in text


def test_pain_point_counts_come_from_sample(poc01_path):
    p = _profile(poc01_path)
    ev = [_ev(1, "I can't learn gimp easily.", "reddit.com"),
          _ev(2, "Honestly I can't learn gimp at all.", "quora.com", "qa")]
    pts = build_pain_points(extract(ev, p), ev)
    assert len(pts) == 1
    assert pts[0].sample_count == 2 and pts[0].distinct_domains == 2
    assert pts[0].basis == "observed"


def test_confidence_rubric():
    assert confidence_for(4, 3, 2) == "high"
    assert confidence_for(2, 2, 1) == "medium"
    assert confidence_for(3, 1, 1) == "low"
    assert confidence_for(4, 3, 1) == "medium"  # needs 2 source types for high


def test_segment_is_inferred_and_thresholded(poc01_path):
    p = _profile(poc01_path)
    ev = [_ev(i, f"I can't learn to edit photos, sample {i}.", d, t)
          for i, (d, t) in enumerate([("reddit.com", "discussion"), ("quora.com", "qa"),
                                       ("youtube.com", "video"), ("reddit.com", "discussion")])]
    pts = build_pain_points(extract(ev, p), ev)
    segs = build_segments(p, pts, ev)
    assert segs and all(s.basis == "inferred" for s in segs)
    assert segs[0].confidence == "high" and segs[0].supported
    assert "People trying to edit photos" in segs[0].hypothesis
