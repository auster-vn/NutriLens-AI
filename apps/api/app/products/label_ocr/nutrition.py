from __future__ import annotations

import re
from dataclasses import dataclass

from app.products.label_ocr.contracts import DocumentBlock, ExtractedField, OcrDocument, union_bbox
from app.rag.text import fold_vietnamese

VALUE_PATTERN = re.compile(r"^(<?)(\d+(?:[.,]\d+)?)(kcal|kj|mg|g)?$", re.I)
SERVING = re.compile(r"(?:(?:per\s+)?serving(?:\s+size)?|(?:m[oỗ]i\s+)?kh[ẩa]u\s+ph[ầa]n)", re.I)
QUANTITY = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ml|g)\b", re.I)
INLINE_BASIS = re.compile(
    r"(?<![\w.,])(?P<op><\s*)?(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>kcal|kj|mg|g)\b"
    r"\s*(?:/\s*|\bper\s+|\btrên\s+|\bmỗi\s+)"
    r"(?:(?:100\s*(?P<hundred>ml|g))|(?:(?:khẩu\s+phần|serving)"
    r"(?:\s*[:(]?\s*(?P<size>\d+(?:[.,]\d+)?)\s*(?P<serving_unit>ml|g)\s*\)?)?))\s*[.;]?\s*$",
    re.I,
)
PER_HUNDRED = re.compile(r"\b100\s*(ml|g)\b", re.I)

NUMERAL = r"\d+(?:[.,]\d+)?"
MASS_ENERGY_UNIT = r"(?:kcal|kj|mg|g)\b"
PARENTHETICAL_UNIT = re.compile(r"\(\s*(kcal|kj|mg|g)\s*\)", re.I)
# Printed limits and intervals are evidence to review, never scalar measurements.
QUALIFIED = re.compile(
    rf"(?:(?<!\w)(?P<low>{NUMERAL})(?:\s*{MASS_ENERGY_UNIT})?\s*"
    rf"(?:[-‐‑‒–—−~～]|\b(?:to|đến|den|bis|à)\b)\s*(?P<high>{NUMERAL})"
    rf"|(?P<operator><=|>=|[<>≤≥~≈≃～])\s*(?P<limit>{NUMERAL}))(?:\s*(?P<unit>{MASS_ENERGY_UNIT}))?",
    re.I,
)
PARSER_VERSION = "bbox-nutrition-v4"
COLUMN_HEADER = re.compile(r"serving|portion|biscuit|khau|phan|[%％]|^\d", re.I)


@dataclass(frozen=True)
class Basis:
    name: str = "unknown"
    amount: float | None = None
    unit: str | None = None
    column_bounds: tuple[float, float] | None = None


# Match folded text so OCR without accents still maps to the printed nutrient.
# Some fat and sugar subrows are deliberately distinct from the reported totals.
OTHER_SUBROW = re.compile(
    r"unsaturat|insatur|ungesattig|onverzadig|khong bao hoa|chua bao hoa|trans[ -]?(?:fat|fett)|beo chuyen hoa"
    r"|added sugars?|sucres? ajoutes?|duong bo sung|duong them"
)
KEY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("saturated-fat_100g", re.compile(r"\bsaturat|\bsatures?\b|gesattigt|verzadigd|bao\s*hoa")),
    (
        "carbohydrates_100g",
        re.compile(r"carbohydrat|cacbohydrat|hydrat\s+cacbon|bot\s*duong|glucid|kohlenhydrat|koolhydrat"),
    ),
    ("sugars_100g", re.compile(r"\bsugars?\b|\bduong\b|\bsucres?\b|\bzucker\b|\bsuikers?\b")),
    ("proteins_100g", re.compile(r"\bproteines?\b|\bproteins?\b|\bdam\b|eiwei(?:ss|ß)|eiwitten")),
    ("fiber_100g", re.compile(r"fib(?:er|re)|chat\s*xo|ballaststoff|\bvezels?\b")),
    ("sodium_100g", re.compile(r"\bsodium\b|\bnatri(?:um)?\b")),
    ("salt_100g", re.compile(r"\b(?:salt|muoi|sel|salz|zout)\b")),
    ("fat_100g", re.compile(r"\bfats?\b|chat\s*beo|matieres? grasses?|\blipides?\b|\bfett\b|\bvet(?:ten)?\b")),
    ("energy-kcal_100g", re.compile(r"\benerg(?:y|ie)\b|nang\s*(?:luong|ludng|lupng)|\bbrennwert\b")),
]


def _hundred_column(document: OcrDocument, indexes: list[int], unit: str) -> Basis:
    if document.provider == "synthetic":
        return Basis()
    words = [document.words[i] for i in indexes]
    anchors = [w for w in words if re.fullmatch(r"100(?:g|ml)?", w.text, re.I)]
    if len(anchors) != 1:
        return Basis()
    anchor = anchors[0]
    center = (anchor.bbox[0] + anchor.bbox[2]) / 2
    neighbours = []
    for word in words:
        if word is anchor or not COLUMN_HEADER.search(fold_vietnamese(word.text.strip("()[]:;"))):
            continue
        # The recognizer sometimes assigns an entire fused heading one bounding box.
        if word.bbox[0] < anchor.bbox[2] and word.bbox[2] > anchor.bbox[0]:
            return Basis()
        neighbours.append((word.bbox[0] + word.bbox[2]) / 2)
    if not neighbours:
        return Basis()
    # Mirror the nearest spacing on an unbounded side of an outer column.
    radius = min(abs(x - center) for x in neighbours) / 2
    left = max(((x + center) / 2 for x in neighbours if x < center), default=center - radius)
    right = min(((x + center) / 2 for x in neighbours if x > center), default=center + radius)
    return Basis("100" + unit.lower(), column_bounds=(left, right))


def _source_indexes(document: OcrDocument, indexes: list[int], start: int, end: int) -> list[int]:
    offset = 0
    selected = []
    for idx in indexes:
        stop = offset + len(document.words[idx].text)
        if start < stop and end > offset:
            selected.append(idx)
        offset = stop + 1
    return selected


def parse_nutrition_table(
    document: OcrDocument,
    blocks: list[DocumentBlock],
    provider_agreement: dict[int, float],
) -> tuple[dict[str, float], dict[str, ExtractedField]]:
    fields: dict[str, ExtractedField] = {}
    values: dict[str, float] = {}
    basis = Basis()
    previous_energy = False
    for block in blocks:
        if block.kind != "nutrition":
            basis = Basis()
            previous_energy = False
            continue
        text = block.text
        folded = fold_vietnamese(text)
        if OTHER_SUBROW.search(folded):
            previous_energy = False
            continue
        # Dưỡng in a bilingual table heading folds to the same spelling as đường.
        # The word đường also belongs to the carbohydrate name "chất bột đường".
        sugar_text = re.sub(r"\b(?:dinh|bot)\s+duong\b", "", folded)
        keys = [key for key, pattern in KEY_PATTERNS if pattern.search(sugar_text if key == "sugars_100g" else folded)]
        if "saturated-fat_100g" in keys and "fat_100g" in keys:
            keys.remove("fat_100g")
        if len(keys) > 1:  # Several different rows merged by the detector.
            previous_energy = False
            continue
        key = keys[0] if keys else None
        if previous_energy and re.fullmatch(r"\d+(?:[.,]\d+)?\s*kcal", text, re.I):
            key = "energy-kcal_100g"
        previous_energy = key == "energy-kcal_100g" and "kcal" not in folded
        indexes = sorted(block.word_indexes, key=lambda idx: document.words[idx].bbox[0])
        if not key:
            # A nutrient sub-row or serving-count line does not set a table denominator.
            if re.search(r"servings? per (?:container|jar|pack)|so khau phan", folded):
                continue
            serving = SERVING.search(text)
            size = QUANTITY.search(text[serving.end() :]) if serving else None
            # Parenthesized 100 g after "per serving" can itself be a serving size.
            hundred = PER_HUNDRED.search(text)
            if (
                serving
                and size
                and len(QUANTITY.findall(text)) == 1
                and re.match(r"^\s*[:(]?\s*\d", text[serving.end() :])
                and ("(" in text[serving.end() :] or "size" in serving.group().lower() or len(indexes) < 4)
            ):
                basis = Basis("serving", float(size[1].replace(",", ".")), size[2].lower())
            elif hundred and (
                not re.search(r"\b(?:net|tinh|tịnh)\b", folded)
                and not re.search(r"\b(?:vitamin|calcium|canxi|kẽm)\b", folded)
            ):
                multi = bool(serving or "%" in text or len(QUANTITY.findall(text)) > 1)
                basis = _hundred_column(document, indexes, hundred[1]) if multi else Basis("100" + hundred[1].lower())
            elif serving:
                basis = Basis(
                    "serving", float(size[1].replace(",", ".")) if size else None, size[2].lower() if size else None
                )
            elif re.search(r"nutrition|dinh dưỡng", text, re.I):
                basis = Basis()
            continue
        row_units = PARENTHETICAL_UNIT.findall(text)
        candidates = []
        for pos, idx in enumerate(indexes):
            word = document.words[idx]
            match = VALUE_PATTERN.fullmatch(word.text.strip(" ()[]:;"))
            if not match:
                continue
            following = document.words[indexes[pos + 1]].text.lower().strip(" ()[]:;") if pos + 1 < len(indexes) else ""
            if not match[3] and following.startswith(("%", "％")):
                continue
            unit = (match[3] or following).lower()
            if unit not in {"g", "mg", "kcal", "kj"}:
                # Some labels put the unit in parentheses beside the nutrient name.
                if len(row_units) != 1 or following in {"ml", "l", "kg", "mcg", "µg", "μg"}:
                    continue
                unit = row_units[0].lower()
            op = match[1] or ("<" if pos and document.words[indexes[pos - 1]].text == "<" else "")
            candidates.append((idx, match[2], unit, op))
        inline = INLINE_BASIS.search(text)
        effective = basis
        if inline:
            covering = _source_indexes(document, indexes, *inline.span("value"))
            if covering:
                idx = covering[0]
                candidates = [(idx, inline["value"], inline["unit"].lower(), "<" if inline["op"] else "")]
                if inline["hundred"]:
                    effective = Basis("100" + inline["hundred"].lower())
                else:
                    effective = Basis(
                        "serving",
                        float(inline["size"].replace(",", ".")) if inline["size"] else None,
                        inline["serving_unit"].lower() if inline["serving_unit"] else None,
                    )
        qualified = QUALIFIED.search(text)
        if qualified:
            source = _source_indexes(document, indexes, *qualified.span())
            if effective.column_bounds:
                left, right = effective.column_bounds
                if any(not left < sum(document.words[i].bbox[::2]) / 2 < right for i in source):
                    continue
            dest = key.replace("_100g", "_100ml") if effective.name == "100ml" or effective.unit == "ml" else key
            if source and dest not in values:
                raw = qualified[0]
                if qualified["operator"]:
                    raw = qualified["operator"] + qualified["limit"]
                    if qualified["unit"]:
                        raw += " " + qualified["unit"].lower()
                if not qualified["unit"] and len(row_units) == 1:
                    raw += " " + row_units[0].lower()
                fields[dest] = ExtractedField(
                    key=dest,
                    value=None,
                    raw_value=raw,
                    basis=effective.name,
                    serving_size=effective.amount,
                    serving_unit=effective.unit,
                    qualifier=qualified["operator"] or "range",
                    confidence=min(document.words[idx].confidence for idx in source),
                    provider_agreement=min(provider_agreement.get(idx, 1.0) for idx in source),
                    source_bbox=union_bbox([document.words[idx].bbox for idx in source]),
                    parser=PARSER_VERSION,
                )
            continue
        if effective.column_bounds:
            left, right = effective.column_bounds
            candidates = [c for c in candidates if left < sum(document.words[c[0]].bbox[::2]) / 2 < right]
            if not candidates:
                # Evidence surviving in a different column has a different denominator.
                continue
        if not candidates:
            raw = next(
                (document.words[idx] for idx in indexes if VALUE_PATTERN.fullmatch(document.words[idx].text)), None
            )
            dest = key.replace("_100g", "_100ml") if basis.name == "100ml" or basis.unit == "ml" else key
            if raw and dest not in fields:
                fields[dest] = ExtractedField(
                    key=dest,
                    value=None,
                    confidence=raw.confidence,
                    source_bbox=raw.bbox,
                    provider_agreement=provider_agreement.get(indexes[0], 1.0),
                    parser=PARSER_VERSION,
                    raw_value=raw.text,
                    basis=basis.name,
                    serving_size=basis.amount,
                    serving_unit=basis.unit,
                )
            continue
        if key == "energy-kcal_100g" and len(candidates) == 2 and {c[2] for c in candidates} == {"kj", "kcal"}:
            # Both units can describe one printed energy value. Require numerical agreement.
            kj = next(c for c in candidates if c[2] == "kj")
            kcal = next(c for c in candidates if c[2] == "kcal")
            equivalent = float(kj[1].replace(",", ".")) / 4.184
            printed = float(kcal[1].replace(",", "."))
            if not kj[3] and not kcal[3] and abs(equivalent - printed) <= max(1.0, 0.025 * printed):
                candidates = [kcal]
            else:
                effective = Basis()
        elif len(candidates) != 1:
            effective = Basis()
        idx, raw, unit, op = candidates[0]
        word = document.words[idx]
        normalized = float(raw.replace(",", "."))
        if unit == "mg":
            normalized /= 1000
        elif unit == "kj":
            normalized /= 4.184
        basis_unit = effective.unit if effective.name == "serving" else effective.name.removeprefix("100")
        dest = key.replace("_100g", "_100ml") if basis_unit == "ml" else key
        if dest in values:
            # For the same basis, prefer the explicitly printed kcal to a rounded kJ conversion.
            if not (
                key == "energy-kcal_100g"
                and unit == "kcal"
                and fields[dest].raw_value.endswith(" kj")
                and fields[dest].basis == effective.name
                and fields[dest].serving_size == effective.amount
            ):
                continue
        known = effective.name in {"100g", "100ml"} or (
            effective.name == "serving" and effective.amount is not None and effective.amount > 0
        )
        if known and not op and ((unit in {"kcal", "kj"}) == key.startswith("energy-")):
            if effective.name == "serving":
                normalized *= 100 / effective.amount
            if basis_unit != "g" or normalized <= (1000 if key.startswith("energy-") else 100):
                values[dest] = round(normalized, 4)
        agreement = provider_agreement.get(idx, 1.0)
        fields[dest] = ExtractedField(
            key=dest,
            value=values.get(dest),
            confidence=round(word.confidence * (0.82 + 0.18 * agreement), 3),
            source_bbox=word.bbox,
            provider_agreement=round(agreement, 3),
            parser=PARSER_VERSION,
            raw_value=f"{op}{raw} {unit}",
            basis=effective.name,
            serving_size=effective.amount,
            serving_unit=effective.unit,
            qualifier=op or None,
        )
    return values, fields


def validate_nutriments(values: dict[str, float]) -> list[str]:
    issues: list[str] = []
    for key, value in values.items():
        if value < 0 or (not key.startswith("energy-kcal_") and value > 100):
            issues.append(f"Giá trị {key} nằm ngoài phạm vi hợp lý.")
    if values.get("sugars_100g", 0) > values.get("carbohydrates_100g", 100):
        issues.append("Đường lớn hơn tổng carbohydrate.")
    if values.get("saturated-fat_100g", 0) > values.get("fat_100g", 100):
        issues.append("Chất béo bão hòa lớn hơn tổng chất béo.")
    macros = sum(
        values.get(key, 0) * factor
        for key, factor in (("proteins_100g", 4), ("carbohydrates_100g", 4), ("fat_100g", 9))
    )
    energy = values.get("energy-kcal_100g")
    if energy and macros and abs(energy - macros) / max(energy, 1) > 0.35:
        issues.append("Calories không khớp với tổng năng lượng ước tính từ macro.")
    return issues
