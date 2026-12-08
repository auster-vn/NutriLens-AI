"""Read oriented text regions on a package before assembling table rows."""

from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from app.products.label_ocr.contracts import OcrDocument, OcrWord
from PIL import Image


@lru_cache(maxsize=1)
def _recognizer(model_path: str):
    import cv2
    from rapidocr_onnxruntime import RapidOCR

    if not Path(model_path).is_file():
        raise FileNotFoundError("The Latin recognition model has not been installed")
    cv2.setNumThreads(1)
    return RapidOCR(
        rec_model_path=model_path, intra_op_num_threads=1, inter_op_num_threads=1, det_limit_type="max", rec_batch_num=1
    )


# The adapter keeps mutable inference state. Queued and synchronous uploads
# share the same CPU session within this process.
_read_lock = Lock()


def read_package(image: Image.Image, model_path: str) -> OcrDocument | None:
    with _read_lock:
        engine = _recognizer(model_path)
        # The input is RGB. RapidOCR arrays use OpenCV's BGR order.
        regions, _ = engine(np.asarray(image.convert("RGB"))[:, :, ::-1].copy(), use_cls=False)
    if not regions:
        return None
    return region_document(regions, image.width, image.height)


def region_document(regions, width: int, height: int) -> OcrDocument:
    boxes = []
    for points, text, confidence in regions:
        xs, ys = zip(*points, strict=True)
        bbox = (max(0, int(min(xs))), max(0, int(min(ys))), min(width, int(max(xs))), min(height, int(max(ys))))
        if text.strip() and bbox[2] > bbox[0] and bbox[3] > bbox[1]:
            boxes.append(OcrWord(text.strip(), float(confidence), bbox, "rapidocr-latin"))
    # Anchor each row to its first region rather than chaining boundaries.
    rows: list[list[OcrWord]] = []
    for box in sorted(boxes, key=lambda w: (sum(w.bbox[1::2]), w.bbox[0])):
        x0, y0, x1, y1 = box.bbox
        candidates = []
        for index, row in enumerate(rows):
            ax, ay, bx, by = row[0].bbox
            if min(y1 - y0, by - ay) * 2 < max(y1 - y0, by - ay):
                continue
            delta = abs((y0 + y1 - ay - by) / 2) / min(y1 - y0, by - ay)
            if delta <= 0.42 and all(x0 >= w.bbox[2] or x1 <= w.bbox[0] for w in row):
                candidates.append((delta, index))
        if candidates:
            rows[min(candidates)[1]].append(box)
        else:
            rows.append([box])
    words, lines = [], []
    for line, regions_in_row in enumerate(rows):
        regions_in_row.sort(key=lambda word: word.bbox[0])
        lines.append(" ".join(word.text for word in regions_in_row))
        for word in regions_in_row:
            # Retain the actual region as evidence; never invent per-glyph coordinates.
            words.extend(replace(word, text=token, line_id=line) for token in word.text.split())
    return OcrDocument(
        "\n".join(lines),
        words,
        sum(w.confidence for w in boxes) / max(1, len(boxes)),
        "rapidocr-latin",
        width,
        height,
        "oriented-package",
    )
