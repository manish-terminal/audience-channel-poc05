from datetime import datetime, timezone

from audience.adapters.base import RawItem
from audience.evidence import canonical_url, clean_items, pii_scrub, source_type

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
TERMS = {"photo", "photos", "edit", "retouch", "gimp", "learn", "hard"}


def item(url, excerpt, adapter="manual"):
    return RawItem(url=url, excerpt=excerpt, adapter=adapter)


def test_canonical_url_variants_collapse():
    a = canonical_url("https://www.example.com/post/?utm_source=x&b=2&a=1#frag")
    b = canonical_url("https://example.com/post?a=1&b=2")
    assert a == b == "https://example.com/post?a=1&b=2"


def test_youtu_be_becomes_watch_url():
    assert canonical_url("https://youtu.be/abc123?si=zz") == "https://youtube.com/watch?v=abc123"


def test_pii_scrubbed():
    text = "Contact me at a.b@mail.com or @rahul_99, u/gimpfan said so, call +91 98765 43210"
    out = pii_scrub(text)
    assert "a.b@mail.com" not in out and "[email]" in out
    assert "@rahul_99" not in out and "u/gimpfan" not in out
    assert "98765" not in out


def test_duplicate_url_dropped():
    res = clean_items([item("https://a.com/x", "I want to edit photos and learn gimp"),
                       item("https://www.a.com/x/?utm_source=q", "something else about photos gimp edit")],
                      TERMS, [], NOW)
    assert len(res.evidence) == 1
    assert res.counts == {"duplicate_url": 1}


def test_near_duplicate_syndication_dropped():
    base = "I find it really hard to learn gimp and edit my photos every single day"
    res = clean_items([item("https://a.com/1", base),
                       item("https://b.com/2", base + " ok")], TERMS, [], NOW)
    assert len(res.evidence) == 1
    assert res.counts.get("near_duplicate") == 1


def test_irrelevant_source_dropped():
    res = clean_items([item("https://a.com/1", "The weather in Delhi is hot today")], TERMS, [], NOW)
    assert res.evidence == []
    assert res.counts == {"irrelevant": 1}


def test_generic_problem_words_alone_do_not_pass():
    # "learn" and "hard" are problem words, not product anchors: must be dropped.
    res = clean_items([item("https://a.com/1", "Learn how to do quality checks, it is hard work")],
                      TERMS, [], NOW, anchors={"gimp", "photos"})
    assert res.evidence == []
    assert res.counts == {"irrelevant": 1}


def test_excluded_term_without_profile_terms_dropped():
    res = clean_items([item("https://a.com/1", "I bought a gimp mask for the party photos")],
                      TERMS, ["gimp mask"], NOW)
    assert res.evidence == []


def test_evidence_ids_are_stable_across_runs():
    raw = [item("https://a.com/1", "I find it hard to learn gimp and edit photos")]
    a = clean_items(raw, TERMS, [], NOW).evidence[0].evidence_id
    b = clean_items(raw, TERMS, [], NOW).evidence[0].evidence_id
    assert a == b and a.startswith("ev_")


def test_source_type_rules():
    assert source_type("reddit.com", "/r/x") == "discussion"
    assert source_type("quora.com", "/q") == "qa"
    assert source_type("youtube.com", "/watch") == "video"
    assert source_type("example.com", "/docs/x") == "docs"
    assert source_type("example.com", "/blog") == "article"
