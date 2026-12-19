import pytest
from pydantic import ValidationError

from audience.schemas import PainPoint, Poc01Profile


def test_pain_point_requires_evidence():
    with pytest.raises(ValidationError):
        PainPoint(id="pp_1", statement="x", theme="t", intents=["learning"],
                  evidence_ids=[], quotes=["q"], sample_count=1, distinct_domains=1)


def test_extra_fields_rejected_in_our_models():
    with pytest.raises(ValidationError):
        PainPoint(id="pp_1", statement="x", theme="t", intents=["learning"],
                  evidence_ids=["ev_1"], quotes=["q"], sample_count=1,
                  distinct_domains=1, market_size=1000)


def test_no_size_or_metric_fields_exist_anywhere():
    from audience import schemas
    from pydantic import BaseModel
    banned = ("size", "reach", "ctr", "conversion", "engagement", "population")
    for name in dir(schemas):
        obj = getattr(schemas, name)
        if isinstance(obj, type) and issubclass(obj, BaseModel):
            for field in obj.model_fields:
                assert not any(b in field.lower() for b in banned), f"{name}.{field}"


def test_poc01_profile_ignores_new_fields(poc01_path):
    raw = poc01_path.read_text()
    text = raw.replace('"product_id": "gimp",', '"product_id": "gimp", "new_field": 1,', 1)
    assert Poc01Profile.model_validate_json(text).product_id == "gimp"
