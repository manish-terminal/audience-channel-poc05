import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REAL_POC01 = ROOT / "fixtures" / "poc01" / "gimp.product_profile.json"


@pytest.fixture
def poc01_path() -> Path:
    return REAL_POC01


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A throwaway input folder: a copy of the real POC 01 profile, no network."""
    (tmp_path / "poc01").mkdir()
    shutil.copy(REAL_POC01, tmp_path / "poc01" / "gimp.product_profile.json")
    return tmp_path


def write_input(folder: Path, overrides: dict | None = None, **extra) -> Path:
    data = {
        "product_id": "gimp",
        "profile_path": "poc01/gimp.product_profile.json",
        "overrides": overrides if overrides is not None else {
            "category": "image editor",
            "use_cases": ["edit and retouch photos", "create digital artwork"],
            "customer_problems": ["hard to learn", "missing features compared to paid editors"],
            "excluded_terms": ["gimp mask"],
        },
        "market": {"country": "IN", "language": "en"},
        "marketing_goal": "test run",
        "source_urls": [],
    }
    data.update(extra)
    path = folder / "input.gimp.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
