"""Crash-recoverable checkpoints for numerical training on one machine."""

import hashlib
import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def add_session_argument(parser):
    parser.add_argument("--session", type=Path, help="Checkpoint file to create or resume (default: a new session)")


class Journal:
    def __init__(self, db):
        self.db = db

    def get(self, key):
        row = self.db.execute("SELECT payload FROM entries WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value):
        payload = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO entries VALUES (?,?)", (key, payload))


@contextmanager
def open_session(kind, path, inputs):
    import fcntl

    if path is None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        directory = Path(os.environ.get("NUTRILENS_TRAINING_DIR", ROOT / ".training-sessions"))
        path = directory / f"{kind}-{stamp}-{uuid4().hex}.sqlite"
    path = Path(path).resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    print(f"Training session: {path}", file=sys.stderr, flush=True)
    # Lock the session itself; leaving a sibling lock file behind is unnecessary.
    with path.open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("This training session is already running") from exc
        db = sqlite3.connect(path)
        try:
            db.execute("PRAGMA synchronous=FULL")
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Damaged training checkpoint")
            db.execute("CREATE TABLE IF NOT EXISTS entries (key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            journal = Journal(db)
            identity = {"format": 1, "kind": kind, "inputs": inputs}
            existing = journal.get("identity")
            if existing is None:
                journal.put("identity", identity)
            elif existing != identity:
                raise ValueError("Training inputs or code changed. Start a new session; the previous run is intact.")
            yield journal
        finally:
            db.close()
