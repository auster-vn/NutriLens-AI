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


def test_hosted_partial_checkpoint_restores_before_a_run_finishes(tmp_path, monkeypatch):
    import shutil
    from types import SimpleNamespace

    file = Path(__file__).parents[1] / ".github/scripts/public_checkpoints.py"
    script = importlib.util.spec_from_file_location("public_checkpoints", file)
    hosted = importlib.util.module_from_spec(script)
    script.loader.exec_module(hosted)

    # Emulate only the remote file transfer. Both SQLite databases are real files.
    remote = tmp_path / "remote"
    remote.mkdir()
    monkeypatch.setattr(hosted, "upload", lambda tag, p: shutil.copy(p, remote / p.name))
    monkeypatch.setattr(hosted, "assets", lambda tag: {p.name: {} for p in remote.iterdir()})

    def download(action, tag, *args):
        assert action == "download"
        name = args[args.index("--pattern") + 1]
        dest = Path(args[args.index("--dir") + 1])
        shutil.copy(remote / name, dest / name)

    monkeypatch.setattr(hosted, "github", download)
    path = tmp_path / "source.sqlite"
    tag = "test-public-run"
    with module.open_session("ocr-fit", path, {"revision": "A"}) as session:
        assert hosted.save_progress(path, "ocr-fit", tag, None) is None
        session.put("image/0", [[0.95, True]])
        first = hosted.save_progress(path, "ocr-fit", tag, None)
        session.put("image/1", [[0.91, False]])
        second = hosted.save_progress(path, "ocr-fit", tag, first)
        assert first != second
        assert hosted.save_progress(path, "ocr-fit", tag, second) == second
    assert len(list(remote.iterdir())) == 2
    recovery = SimpleNamespace(path=tmp_path / "restored.sqlite", task="ocr-fit", tag=tag)
    hosted.restore(recovery)
    with module.open_session("ocr-fit", recovery.path, {"revision": "A"}) as restored:
        assert restored.get("image/1") == [[0.91, False]] and restored.get("result") is None
    latest = max(remote.iterdir())
    latest.write_bytes(b"damaged copy")
    with pytest.raises(ValueError, match="checksum mismatch"):
        hosted.restore(SimpleNamespace(path=tmp_path / "discard.sqlite", task="ocr-fit", tag=tag))
    assert not (tmp_path / "discard.sqlite").exists()
