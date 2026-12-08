from __future__ import annotations

import re
from dataclasses import dataclass

from app.products.label_ocr.contracts import DocumentBlock, ExtractedField, OcrDocument
from app.rag.text import fold_vietnamese

VALUE_PATTERN = re.compile(r"^(<?)(\d+(?:[.,]\d+)?)(kcal|kj|mg|g)?$", re.I)
SERVING = re.compile(r"(?:(?:per\s+)?serving(?:\s+size)?|(?:mỗi\s+)?khẩu\s+phần)", re.I)
QUANTITY = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ml|g)\b", re.I)
INLINE_BASIS = re.compile(
    r"(?<![\w.,])(?P<op><\s*)?(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>kcal|kj|mg|g)\b"
    r"\s*(?:/\s*|\bper\s+|\btrên\s+|\bmỗi\s+)"
    r"(?:(?:100\s*(?P<hundred>ml|g))|(?:(?:khẩu\s+phần|serving)"
    r"(?:\s*[:(]?\s*(?P<size>\d+(?:[.,]\d+)?)\s*(?P<serving_unit>ml|g)\s*\)?)?))\s*[.;]?\s*$",
    re.I,
)
PER_HUNDRED = re.compile(r"\b100\s*(ml|g)\b", re.I)


@dataclass(frozen=True)
class Basis:
    name: str = "unknown"
    amount: float | None = None
    unit: str | None = None
    column: float | None = None


KEY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("saturated-fat_100g", re.compile(r"saturated|saturates|bão\s*hòa", re.I)),
    ("carbohydrates_100g", re.compile(r"carbohydrat|cacbohydrat|bột\s*đường", re.I)),
    ("sugars_100g", re.compile(r"sugars?|đường", re.I)),
    ("proteins_100g", re.compile(r"proteins?|chất\s*đạm|\bđạm\b|\bchat\s*dam\b", re.I)),
    ("fiber_100g", re.compile(r"fib(?:er|re)|chất\s*xơ", re.I)),
    ("sodium_100g", re.compile(r"sodium|natri", re.I)),
    ("salt_100g", re.compile(r"salt|muối", re.I)),
    ("fat_100g", re.compile(r"(?:total\s*)?fat|chất\s*béo|\bchat\s*beo\b", re.I)),
    ("energy-kcal_100g", re.compile(r"energy|năng\s*lượng|\bnang\s*(?:luong|ludng)\b", re.I)),
]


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
        key = next((key for key, pattern in KEY_PATTERNS if pattern.search(text) or pattern.search(folded)), None)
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
                and re.match(r"^\s*[:(]?\s*\d", text[serving.end() :])
                and ("(" in text[serving.end() :] or "size" in serving.group().lower() or len(indexes) < 4)
            ):
                basis = Basis("serving", float(size[1].replace(",", ".")), size[2].lower())
            elif hundred and (
                not re.search(r"\b(?:net|tinh|tịnh)\b", folded)
                and not re.search(r"\b(?:vitamin|calcium|canxi|kẽm)\b", folded)
            ):
                column = next(
                    (
                        sum(document.words[idx].bbox[::2]) / 2
                        for idx in indexes
                        if re.fullmatch(r"100(?:g|ml)?", document.words[idx].text, re.I)
                    ),
                    None,
                )
                basis = Basis("100" + hundred[1].lower(), column=column if serving or "%" in text else None)
            elif serving:
                basis = Basis(
                    "serving", float(size[1].replace(",", ".")) if size else None, size[2].lower() if size else None
                )
            elif re.search(r"nutrition|dinh dưỡng", text, re.I):
                basis = Basis()
            continue
        candidates = []
        for pos, idx in enumerate(indexes):
            word = document.words[idx]
            match = VALUE_PATTERN.fullmatch(word.text.strip())
            if not match:
                continue
            following = document.words[indexes[pos + 1]].text.lower() if pos + 1 < len(indexes) else ""
            if following.startswith("%"):
                continue
            unit = (match[3] or following).lower()
            if unit not in {"g", "mg", "kcal", "kj"}:
                continue
            op = match[1] or ("<" if pos and document.words[indexes[pos - 1]].text == "<" else "")
            candidates.append((idx, match[2], unit, op))
        inline = INLINE_BASIS.search(text)
        effective = basis
        if inline:
            offset = 0
            for idx in indexes:
                end = offset + len(document.words[idx].text)
                if offset <= inline.start("value") < end:
                    break
                offset = end + 1
            else:
                idx = None
            if idx is not None:
                candidates = [(idx, inline["value"], inline["unit"].lower(), "<" if inline["op"] else "")]
                if inline["hundred"]:
                    effective = Basis("100" + inline["hundred"].lower())
                else:
                    effective = Basis(
                        "serving",
                        float(inline["size"].replace(",", ".")) if inline["size"] else None,
                        inline["serving_unit"].lower() if inline["serving_unit"] else None,
                    )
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
                    parser="bbox-nutrition-v3",
                    raw_value=raw.text,
                    basis=basis.name,
                    serving_size=basis.amount,
                    serving_unit=basis.unit,
                )
            continue
        if effective.column is not None:
            candidates.sort(
                key=lambda candidate: abs(sum(document.words[candidate[0]].bbox[::2]) / 2 - effective.column)
            )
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
            parser="bbox-nutrition-v3",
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
