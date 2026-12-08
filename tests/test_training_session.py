import importlib.util
import sqlite3
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "training_session", Path(__file__).parents[1] / "tools/training_session.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_checkpoints_survive_interruption_and_prevent_conflicting_writers(tmp_path):
    journal_path = tmp_path / "checkpoint.sqlite"
    with pytest.raises(InterruptedError), module.open_session("ocr-fit", journal_path, {"model": "A"}) as run:
        run.put("image/0", [[0.95, True]])
        with pytest.raises(RuntimeError, match="already running"), module.open_session("ocr-fit", journal_path, {}):
            pytest.fail("concurrent writer")
        raise InterruptedError()
    with (
        pytest.raises(ValueError, match="inputs or code changed"),
        module.open_session("ocr-fit", journal_path, {"model": "B"}),
    ):
        pytest.fail("different input")
    with module.open_session("ocr-fit", journal_path, {"model": "A"}) as restored:
        assert restored.get("image/0") == [[0.95, True]]
        assert restored.get("result") is None
        restored.put("result", {"threshold": 0.99})
    with sqlite3.connect(journal_path) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
