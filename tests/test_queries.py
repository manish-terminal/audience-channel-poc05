from audience.queries import build_queries
from audience.profile import build_profile, load_poc01
from audience.schemas import ProfileOverrides


def _profile(poc01_path):
    ov = ProfileOverrides(category="image editor",
                          use_cases=["edit and retouch photos", "create digital artwork"],
                          customer_problems=["hard to learn", "missing features"])
    return build_profile(load_poc01(poc01_path), ov)[0]


def test_cap_is_respected(poc01_path):
    plan = build_queries(_profile(poc01_path), max_queries=5)
    assert len(plan) == 5


def test_deterministic(poc01_path):
    p = _profile(poc01_path)
    assert [q.model_dump() for q in build_queries(p)] == [q.model_dump() for q in build_queries(p)]


def test_all_intents_appear_when_cap_allows(poc01_path):
    plan = build_queries(_profile(poc01_path), max_queries=20)
    assert {q.intent_hint for q in plan} == {"troubleshooting", "learning", "comparison", "purchase"}


def test_no_duplicate_texts(poc01_path):
    texts = [q.text for q in build_queries(_profile(poc01_path))]
    assert len(texts) == len(set(texts))


def test_product_name_queries_are_hn_only(poc01_path):
    plan = build_queries(_profile(poc01_path), max_queries=50)
    named = [q for q in plan if q.seed == "product_name"]
    assert named and all(q.adapters == ["hn"] for q in named)
    assert all(q.text.startswith("gimp") for q in named)
