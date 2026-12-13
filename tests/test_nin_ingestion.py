import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("import_nin", Path("tools/import_nin.py"))
nin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nin)


def test_sugar_approval_does_not_follow_a_changed_source():
    field = {"name_en": "Sugars, total", "unit": "g", "value": 10.39}
    observation = {"code": "5051", "carbohydrate": 11.71}
    for bad, reason in [(0, "verify_zero"), (None, "missing"), (12, "above_carbohydrate")]:
        assert nin.sugar_status([{**field, "value": bad}], observation, nin.SUGAR_SOURCE) == reason
    assert nin.sugar_status([field, field], observation, nin.SUGAR_SOURCE) == "check_schema"
    assert nin.sugar_status([field], observation, "changed") == "pending_review"
    assert "sugar" not in observation
    assert nin.sugar_status([field], observation, nin.SUGAR_SOURCE) == "technical_check"
    assert observation["sugar"] == 10.39


def test_batch_must_be_complete_and_unique(tmp_path):
    food = tmp_path / "source.json"
    record = {"code": "5051", "name_vi": "Táo tây", "energy": 44, "nutrition": [
        {"unit": "g", "key": "carbohydrate-by-difference", "value": 11},
    ]}
    for rows, error in [([record], "Incomplete"), ([record, record], "Repeated")]:
        food.write_text(json.dumps({"current_page": 1, "total": 2, "data": rows}))
        with pytest.raises(ValueError, match=error):
            nin.build(food, [])
