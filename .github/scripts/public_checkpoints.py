"""Back up only the hosted workflow's public-benchmark numerical sessions."""

import argparse
import hashlib
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

PROGRESS = re.compile(r"progress-(\d{20})-([0-9a-f]{64})\.sqlite")
KINDS = {"ranker": "passage-ranker", "ocr-fit": "ocr-fit", "ocr-test": "ocr-test"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def github(*arguments):
    return subprocess.run(["gh", "release", *arguments], check=True, capture_output=True, text=True).stdout


def assets(tag):
    return {a["name"]: a for a in json.loads(github("view", tag, "--json", "assets"))["assets"]}


def upload(tag, path):
    # A response can get lost after GitHub has accepted the file. Retry without
    # deleting the last good copy, and accept an existing asset only by digest.
    expected = "sha256:" + digest(path)
    for attempt in range(3):
        try:
            github("upload", tag, str(path))
            return
        except subprocess.CalledProcessError as exc:
            existing = assets(tag).get(path.name)
            if existing:
                remote_digest = existing.get("digest")
                if not remote_digest:
                    with tempfile.TemporaryDirectory() as folder:
                        github("download", tag, "--dir", folder, "--pattern", path.name)
                        remote_digest = "sha256:" + digest(Path(folder) / path.name)
                if remote_digest != expected:
                    raise ValueError("Existing release asset has a different checksum") from exc
                return
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def validate(db, task):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("The session failed its integrity check")
    record = db.execute("SELECT payload FROM entries WHERE key='identity'").fetchone()
    if not record or json.loads(record[0])["kind"] != KINDS[task]:
        raise ValueError("Unexpected training session identity")


def save_progress(path, task, tag, previous):
    if not path.exists():
        return previous
    with (
        tempfile.TemporaryDirectory() as temp,
        closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as src,
    ):
        if not src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entries'").fetchone():
            return previous
        if not src.execute("SELECT 1 FROM entries WHERE key LIKE 'image/%' OR key LIKE 'example/%' LIMIT 1").fetchone():
            return previous
        target = Path(temp) / "consistent.sqlite"
        with closing(sqlite3.connect(target)) as copy:
            src.backup(copy)
            validate(copy, task)
        checksum = digest(target)
        if checksum != previous:
            snapshot = target.with_name(f"progress-{time.time_ns():020d}-{checksum}.sqlite")
            target.rename(snapshot)
            upload(tag, snapshot)
            print(f"Saved {task} checkpoint {checksum[:12]} outside the runner.", flush=True)
        return checksum


def run(args):
    # The trainer needs no publishing credentials. Checkpoints are published
    # by this separate supervisor, using the connection already held by Actions.
    env = {k: v for k, v in os.environ.items() if k not in {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"}}
    child = subprocess.Popen(args.command, env=env)

    def terminate(*_):
        child.terminate()

    old_handler = signal.signal(signal.SIGTERM, terminate)
    previous = None
    next_save = 0.0
    try:
        while child.poll() is None:
            if time.monotonic() >= next_save:
                previous = save_progress(args.path, args.task, args.tag, previous)
                next_save = time.monotonic() + (30 if previous else 1)
            time.sleep(0.5)
    finally:
        signal.signal(signal.SIGTERM, old_handler)
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        save_progress(args.path, args.task, args.tag, previous)
    return child.returncode


def restore(args):
    if args.path.exists():
        raise FileExistsError("Choose an empty destination when restoring a training session")
    available = assets(args.tag)
    final = args.task + ".sqlite"
    args.path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.path.parent) as temp:
        directory = Path(temp)
        if final in available and "SHA256SUMS" in available:
            github("download", args.tag, "--dir", temp, "--pattern", final, "--pattern", "SHA256SUMS")
            contents = (directory / "SHA256SUMS").read_text().split()
            if len(contents) != 2 or contents[1] != final:
                raise ValueError("Invalid final checkpoint manifest")
            name, expected = final, contents[0]
        else:
            snapshots = sorted(name for name in available if PROGRESS.fullmatch(name))
            if not snapshots:
                raise ValueError("This run has no saved checkpoint yet")
            name = snapshots[-1]
            expected = PROGRESS.fullmatch(name)[2]
            github("download", args.tag, "--dir", temp, "--pattern", name)
        recovered = directory / name
        if digest(recovered) != expected:
            raise ValueError("Downloaded checkpoint checksum mismatch")
        with closing(sqlite3.connect(recovered)) as db:
            validate(db, args.task)
        recovered.replace(args.path)
    print(f"Restored {args.task} from {args.tag} ({expected[:12]}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for cmd in ("run", "restore", "seal"):
        sub = actions.add_parser(cmd)
        sub.add_argument("task", choices=KINDS)
        sub.add_argument("tag")
        sub.add_argument("path", type=Path)
        if cmd == "run":
            sub.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == "run":
        return run(args)
    if args.action == "restore":
        restore(args)
    else:
        upload(args.tag, args.path)
        upload(args.tag, args.path.with_name("SHA256SUMS"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
