import pytest

from audience.profile import ProfileError, build_profile, load_poc01, short_use_case, short_name
from audience.schemas import ProfileOverrides


def test_real_gimp_profile_parses(poc01_path):
    """Contract test: if POC 01 changes shape, this fails first."""
    p = load_poc01(poc01_path)
    assert p.product_id == "gimp"
    assert p.positioning.confidence == "fact"


def test_sentinel_pain_point_is_dropped(poc01_path):
    p = load_poc01(poc01_path)
    profile, warnings = build_profile(p, ProfileOverrides(category="image editor"))
    assert not any("does not state" in s for s in profile.customer_problems)
    assert len(profile.customer_problems) == 2
    assert profile.seed_origin["customer_problems"] == "poc01_hypothesis"
    assert any("hypotheses" in w for w in warnings)


def test_overrides_win_and_no_warning_for_them(poc01_path):
    p = load_poc01(poc01_path)
    ov = ProfileOverrides(category="image editor", use_cases=["edit photos"],
                          customer_problems=["hard to learn"])
    profile, warnings = build_profile(p, ov)
    assert profile.use_cases == ["edit photos"]
    assert profile.seed_origin == {"use_cases": "override", "customer_problems": "override"}
    assert warnings == []


def test_derived_use_cases_warn(poc01_path):
    p = load_poc01(poc01_path)
    profile, warnings = build_profile(p, ProfileOverrides(category="image editor",
                                                          customer_problems=["hard to learn"]))
    assert profile.use_cases
    assert any("use_cases derived" in w for w in warnings)


def test_empty_category_is_rejected(poc01_path):
    with pytest.raises(ProfileError, match="category"):
        build_profile(load_poc01(poc01_path), ProfileOverrides(category="  "))


def test_missing_file_is_profile_error(tmp_path):
    with pytest.raises(ProfileError, match="not found"):
        load_poc01(tmp_path / "nope.json")


def test_malformed_file_is_profile_error(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"product_id": "x"}')
    with pytest.raises(ProfileError, match="unexpected shape"):
        load_poc01(bad)


def test_short_use_case_cuts_at_separators():
    assert short_use_case("High quality photo manipulation, including retouching") == "high quality photo manipulation"
    assert short_use_case("Extensibility: many options") == "extensibility"
    assert short_use_case("Cross-platform availability (GNU/Linux, macOS)") == "cross-platform availability"


def test_short_name():
    assert short_name("GIMP (GNU Image Manipulation Program)") == "GIMP"
