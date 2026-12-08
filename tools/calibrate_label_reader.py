"""Calibrate numeric OCR confidence from independently annotated package photos.

Install pyarrow and the image's OCR dependencies, set PYTHONPATH=apps/api,
then run "fetch", "fit" and "test" with the same --cache and --model.
Open Food Facts nutrient-detection-layout, CC BY-SA 3.0. The printed
accuracy measures transcription of annotated crops, before table parsing.
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pyarrow.parquet as pq
from app.products.label_ocr.package_reader import _recognizer
from app.products.label_ocr.photo_dataset import MANIFEST
from PIL import Image
from training_session import add_session_argument, file_hash, open_session

SOURCE = "https://huggingface.co/datasets/openfoodfacts/nutrient-detection-layout"
REVISION = "7d3245ca596f0c8f41dc740ca0fa5987b1e0fd4d"
SHARDS = {
    "train-00000-of-00002": "1bb7d4ef1d77313302eb55300e3805e1543ef16886dc416ac49af06c3b31fde9",
    "train-00001-of-00002": "b13f189eba62e22691cc306abb58ec58ec9896d656937bb75d7e66dd0e9cd068",
    "test-00000-of-00001": "b4da7395d741da899349d56a07d95558e404729730d3a97043fe1d5ff0d7863e",
}
NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)(mg|g|kcal|kj)$", re.I)


def shard(cache, name, fetch=False):
    path = cache / f"nutri-layout-{name}.parquet"
    if fetch and not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
            with urlopen(f"{SOURCE}/resolve/{REVISION}/data/{name}.parquet", timeout=120) as response:
                shutil.copyfileobj(response, temp)
        tmp = Path(temp.name)
        try:
            with tmp.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != SHARDS[name]:
                    raise ValueError(f"Invalid source hash for {name}")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != SHARDS[name]:
            raise ValueError(f"Invalid source hash for {name}")
    return pq.ParquetFile(path)


def quantity(text):
    match = NUMBER.fullmatch("".join(text.lower().split()))
    if match:
        return float(match[1].replace(",", ".")), match[2]
    return None


def annotated_spans(row, tags):
    span = None
    for token, tag, box in zip(row["tokens"], row["ner_tags"], row["bboxes"], strict=True):
        name = tags[tag]
        if span and name != "I-" + span[0]:
            yield span
            span = None
        if name.startswith("B-"):
            span = (name[2:], [token], [box])
        elif span:
            span[1].append(token)
            span[2].append(box)
    if span:
        yield span


def prepared_file(args):
    manifest = json.loads((args.prepared / "manifest.json").read_text())
    name = "public-labels/" + args.action + ".parquet"
    if manifest["revision"] != REVISION or manifest["upstream_shards_sha256"] != SHARDS:
        raise ValueError("The prepared labels came from a different source revision")
    path = args.prepared / name
    digest = file_hash(path)
    if digest != manifest["files_sha256"][name]:
        raise ValueError("Invalid prepared label file checksum")
    return path, digest


def source_rows(args):
    if getattr(args, "prepared", None):
        path, _ = prepared_file(args)
        data = pq.ParquetFile(path)
        features = json.loads(data.schema_arrow.metadata[b"huggingface"])["info"]["features"]
        tags = features["ner_tags"]["feature"]["names"]
        for batch in data.iter_batches(batch_size=12):
            for row in batch.to_pylist():
                yield row, tags
        return
    pilot = {r["gtin"] for r in json.loads(MANIFEST.read_text())["photos"]}
    # Exclude repeated GTINs across splits from all training.
    test_ids = {
        r["barcode"] for r in shard(args.cache, "test-00000-of-00001").read(columns=["meta"])["meta"].to_pylist()
    }
    for name in SHARDS:
        if name.startswith("train") != (args.action == "fit"):
            continue
        data = shard(args.cache, name)
        features = json.loads(data.schema_arrow.metadata[b"huggingface"])["info"]["features"]
        tags = features["ner_tags"]["feature"]["names"]
        for batch in data.iter_batches(batch_size=12):
            for row in batch.to_pylist():
                barcode = row["meta"]["barcode"]
                if not row["meta"]["checked"] or barcode in pilot or (args.action == "fit" and barcode in test_ids):
                    continue
                # Fixed, content-blind sampling for fast CPU calibration.
                if args.action == "fit" and int(hashlib.sha256(barcode.encode()).hexdigest()[:8], 16) % 8:
                    continue
                yield row, tags


def recognize_image(reader, row, tags):
    im = Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB")
    crops, expected = [], []
    for _, words, boxes in annotated_spans(row, tags):
        value = quantity("".join(words))
        if not value:
            continue
        x0, y0, x1, y1 = zip(*boxes, strict=True)
        rect = (
            int(min(x0) * im.width / 1000),
            int(min(y0) * im.height / 1000),
            int(np.ceil(max(x1) * im.width / 1000)),
            int(np.ceil(max(y1) * im.height / 1000)),
        )
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            continue
        crops.append(np.asarray(im.crop(rect))[:, :, ::-1].copy())
        expected.append(value)
    if not crops:
        return []
    readings, _ = reader.text_rec(crops)
    return [[float(conf), quantity(text) == value] for (text, conf), value in zip(readings, expected, strict=True)]


def recognize_spans(args, journal):
    reader = _recognizer(str(args.model))
    images = set()
    results = []
    for index, (row, tags) in enumerate(source_rows(args)):
        barcode = row["meta"]["barcode"]
        key = f"image/{index}/{barcode}"
        readings = journal.get(key)
        if readings is None:
            readings = recognize_image(reader, row, tags)
            journal.put(key, readings)
        if readings:
            images.add(barcode)
            results.extend(readings)
    return results, len(images)


def summarize(results, threshold):
    chosen = [bool(ok) for c, ok in results if c >= threshold]
    return {
        "correct": sum(chosen),
        "accepted": len(chosen),
        "all": len(results),
        "precision": round(sum(chosen) / len(chosen), 4) if chosen else None,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["fetch", "fit", "test"])
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--cache", type=Path, help="Directory containing the pinned original data shards")
    source.add_argument("--prepared", type=Path, help="Extracted training-source snapshot for offline fit or test")
    cli.add_argument("--model", type=Path)
    cli.add_argument("--threshold", type=float, help="Frozen development threshold for test")
    add_session_argument(cli)
    args = cli.parse_args()
    if args.action == "fetch":
        if args.prepared:
            cli.error("Fetching requires --cache")
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda name: shard(args.cache, name, True), SHARDS))
        return
    if not args.model or (args.action == "test" and args.threshold is None):
        cli.error("A model is required; test also needs the frozen threshold")
    inputs = {
        "revision": REVISION,
        "shards": SHARDS,
        "pilot": file_hash(MANIFEST),
        "model": file_hash(args.model),
        "threshold": args.threshold,
        "code": file_hash(__file__),
        "reader": file_hash(Path(__file__).resolve().parents[1] / "apps/api/app/products/label_ocr/package_reader.py"),
        "dependencies": {name: version(name) for name in ("rapidocr-onnxruntime", "onnxruntime", "Pillow", "numpy")},
    }
    if args.prepared:
        _, inputs["prepared_sha256"] = prepared_file(args)
    with open_session("ocr-" + args.action, args.session, inputs) as journal:
        results, images = recognize_spans(args, journal)
        report = evaluate(args, results, images)
        journal.put("result", report)
    print(json.dumps(report))


def evaluate(args, results, images):
    if args.action == "fit":
        # Choose the lowest confidence meeting the target on development crops.
        # 1.001 disables prefill if none of the thresholds qualify.
        threshold = 1.001
        for candidate in [*np.arange(0.80, 0.995, 0.005), 0.995, 0.997, 0.998, 0.999, 0.9995]:
            stats = summarize(results, candidate)
            if stats["accepted"] >= 100 and stats["precision"] >= 0.98:
                threshold = round(float(candidate), 4)
                break
    else:
        threshold = args.threshold
    return {
        "split": args.action,
        "images": images,
        "revision": REVISION,
        "threshold": threshold,
        "confidence_curve": {str(t): summarize(results, t) for t in (0, 0.85, 0.95, 0.98, 0.995, 0.999, 0.9995)},
        **summarize(results, threshold),
    }


if __name__ == "__main__":
    main()
