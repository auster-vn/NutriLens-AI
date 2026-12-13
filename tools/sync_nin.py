"""Fetch both NIN tables, validate a complete snapshot and stage only changed data."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import HTTPRedirectHandler, Request, build_opener

from import_nin import TARGET, build

MAX_PAGE = 8 * 1024 * 1024
MAX_DISH_PAGES = 6


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(table, page):
    url = f"https://viendinhduong.vn/api/fe/{table}/getPageFoodData?page={page}&pageSize=1000"
    request = Request(url, headers={
        "Accept": "application/json", "Accept-Encoding": "gzip",
        "User-Agent": "NutriLens-AI/1.0 (+https://github.com/auster-vn/NutriLens-AI)",
    })
    with build_opener(NoRedirect).open(request, timeout=30) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("Unexpected NIN response")
        raw = response.read(MAX_PAGE + 1)
        if len(raw) > MAX_PAGE:
            raise ValueError("NIN download too large")
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_PAGE + 1)
            if len(raw) > MAX_PAGE:
                raise ValueError("Expanded NIN page too large")
        return raw


def snapshot(read):
    with TemporaryDirectory() as temp:
        def download(table, page):
            data = read(table, page)
            path = Path(temp, f"{table}-{page}.json")
            path.write_bytes(data)
            return path

        foods = download("foodNatunal", 1)
        dishes = [download("tool", 1)]
        pages = json.loads(dishes[0].read_bytes())["last_page"]
        if type(pages) is not int or not 1 <= pages <= MAX_DISH_PAGES:
            raise ValueError("Unexpected NIN page count")
        dishes.extend(download("tool", page) for page in range(2, pages + 1))
        return build(foods, dishes)


def records(content):
    rows = {}
    for row in csv.DictReader(io.StringIO(content.decode())):
        if not re.fullmatch(r"(?:(?:VPF|SFF)-)?[0-9]+", row["code"]):
            raise ValueError("Invalid food code")
        if not row["name"] or row["name"].lstrip().startswith(("=", "+", "-", "@")):
            raise ValueError("Invalid food name")
        rows[row["code"]] = row
    return rows


def stage(output, read=fetch, target=TARGET):
    old = target.read_bytes()
    baseline = json.loads(target.with_suffix(".manifest.json").read_bytes())
    if hashlib.sha256(old).hexdigest() != baseline["csv_sha256"]:
        raise ValueError("Bundled NIN checksum mismatch")
    content, manifest = snapshot(read)
    if not manifest["accepted"]:
        raise ValueError("Empty NIN candidate")
    if content == old and manifest == baseline:
        print(f'unchanged, {manifest["accepted"]} accepted, {len(manifest["rejected"])} rejected')
        return None

    before, after = records(old), records(content)
    report = {
        "status": "needs_review",
        "base_sha256": baseline["csv_sha256"],
        "csv_sha256": manifest["csv_sha256"],
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
        "lost_sugar": sorted(k for k, row in before.items() if row["sugar"] and not after.get(k, {}).get("sugar")),
    }
    # Require a fresh path so an old candidate can never be mistaken for a new result.
    output.mkdir(parents=True, exist_ok=False)
    (output / "nin.csv").write_bytes(content)
    for name, value in [("nin.manifest", manifest), ("changes", report)]:
        (output / f"{name}.json").write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    print("needs_review", {k: len(v) for k, v in report.items() if isinstance(v, list)})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if options.output.exists():
        parser.error("--output must be a new directory")
    stage(options.output)
