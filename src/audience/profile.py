"""T3: load POC 01's profile and turn it into the ProductProfile used by the pipeline."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import ValidationError

from audience.schemas import Poc01Profile, ProductProfile, ProfileOverrides


class ProfileError(Exception):
    """Input or profile problem. The CLI maps this to exit code 2."""


SENTINEL = re.compile(r"does not (state|mention)|not stated|no .* mentioned", re.IGNORECASE)


def load_poc01(path: Path) -> Poc01Profile:
    if not path.exists():
        raise ProfileError(f"POC 01 profile not found: {path}")
    try:
        return Poc01Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as e:
        raise ProfileError(f"POC 01 profile has unexpected shape: {e}") from e


def short_use_case(feature: str) -> str:
    """'High quality photo manipulation, including retouching' -> 'high quality photo manipulation'."""
    head = re.split(r"[:,]| including ", feature, maxsplit=1)[0]
    head = re.sub(r"\s*\(.*$", "", head)  # drop "(gnu/linux" style leftovers
    return " ".join(head.lower().split()[:8])


def short_name(name: str) -> str:
    """'GIMP (GNU Image Manipulation Program)' -> 'GIMP'."""
    return re.sub(r"\s*\(.*\)", "", name).strip()


def build_profile(poc01: Poc01Profile, ov: ProfileOverrides) -> tuple[ProductProfile, list[str]]:
    """Returns (profile, warnings). Warnings must go into the report's limitations."""
    if not ov.category.strip():
        raise ProfileError("overrides.category is required (POC 01 has no category)")
    warnings: list[str] = []
    origin: dict[str, str] = {}

    if ov.use_cases:
        use_cases = list(ov.use_cases)
        origin["use_cases"] = "override"
    else:
        use_cases = [short_use_case(f.value) for f in poc01.features if f.confidence == "fact"]
        use_cases = [u for u in use_cases if u]
        origin["use_cases"] = "poc01_fact"
        warnings.append("use_cases derived from POC 01 features; review them (set overrides.use_cases)")

    if ov.customer_problems:
        problems = list(ov.customer_problems)
        origin["customer_problems"] = "override"
    else:
        problems = [p.value for p in poc01.pain_points if not SENTINEL.search(p.value)]
        origin["customer_problems"] = "poc01_hypothesis"
        warnings.append("customer_problems are vendor-page hypotheses, not customer evidence")

    if not use_cases:
        raise ProfileError("no use cases: add overrides.use_cases (POC 01 had no usable features)")
    if not problems:
        raise ProfileError("no customer problems: add overrides.customer_problems")

    profile = ProductProfile(
        product_id=poc01.product_id,
        name=poc01.name,
        category=ov.category,
        description=poc01.positioning.value,
        use_cases=use_cases,
        customer_problems=problems,
        features=[f.value for f in poc01.features if f.confidence == "fact"],
        excluded_terms=list(ov.excluded_terms),
        seed_origin=origin,  # type: ignore[arg-type]
    )
    return profile, warnings
