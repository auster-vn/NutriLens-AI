import csv
import importlib
import json

import pytest


@pytest.fixture
def source(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend("tools")
    sync = importlib.import_module("sync_nin")
    apple = {"code": "5051", "name_vi": "Táo tây", "energy": 44, "nutrition": [
        {"unit": "g", "key": "carbohydrate-by-difference", "value": 11},
        {"name_en": "Sugars, total", "unit": "g", "key": "sugars-total", "value": 10},
    ]}
    dish = {"code": "VPF-000006", "name_vi": "Món", "total_energy": 44, "nutritional_components": [
        {"unit_name": "Kcal", "key": "nang-luong", "amount": 44},
        {"unit_name": "g", "key": "chat-bot-duong", "amount": 11},
    ]}
    pages = {
        ("foodNatunal", 1): {"current_page": 1, "total": 1, "data": [apple]},
        ("tool", 1): {"current_page": 1, "last_page": 1, "total": 1, "data": [dish]},
    }

    def read(table, page):
        return json.dumps(pages[table, page]).encode()

    monkeypatch.setattr("import_nin.SUGAR_SOURCE", sync.hashlib.sha256(read("foodNatunal", 1)).hexdigest())
    target = tmp_path / "nin.csv"
    data, manifest = sync.snapshot(read)
    target.write_bytes(data)
    target.with_suffix(".manifest.json").write_text(json.dumps(manifest))
    return sync, pages, read, target


def test_unchanged_creates_no_artifact(source, tmp_path):
    sync, _, read, target = source
    output = tmp_path / "review"
    assert sync.stage(output, read, target) is None
    assert not output.exists()


def test_changed_page_preserves_approved_sugar_for_review(source, tmp_path):
    sync, pages, read, target = source
    old = target.read_bytes()
    pages["foodNatunal", 1]["data"][0]["energy"] = 45
    output = tmp_path / "review"
    result = sync.stage(output, read, target)
    assert result["lost_sugar"] == result["changed"] == ["5051"]
    assert target.read_bytes() == old
    assert next(csv.DictReader((output / "nin.csv").read_text().splitlines()))["sugar"] == ""
    assert json.loads((output / "nin.manifest.json").read_text())["sugar"]["5051"] == "pending_review"
    with pytest.raises(FileExistsError):
        sync.stage(output, read, target)


@pytest.mark.parametrize("failure", ["incomplete", "too_many_pages", "formula", "offline", "corrupt"])
def test_no_partial_candidate_on_error(source, tmp_path, failure):
    sync, pages, read, target = source
    dish = pages["tool", 1]
    if failure == "incomplete":
        dish["total"] += 1
    elif failure == "too_many_pages":
        dish["last_page"] = 1000
    elif failure == "formula":
        dish["data"][0]["name_vi"] = "=1+2"
    elif failure == "offline":
        def read(table, page):
            raise TimeoutError
    else:
        target.write_bytes(b"bad data")
    output = tmp_path / "review"
    with pytest.raises((ValueError, TimeoutError)):
        sync.stage(output, read, target)
    assert not output.exists()
