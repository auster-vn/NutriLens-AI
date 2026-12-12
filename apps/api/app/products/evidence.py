"""Produce label evidence for a particular version without estimating missing values."""

import math
import re

from app.products.label_ocr.ingredients import ALLERGEN_ONTOLOGY
from app.rag.food_lookup import asks_for_ingredient, food_lookup, without_food_names
from app.rag.service import is_unrelated_homonym, split_explanation
from app.rag.text import fold_vietnamese
from app.schemas.products import ProductOut
from app.schemas.rag import AllergenReading, FoodReading, NutrientFact, NutritionReading

NUTRIENTS = {
    "carbohydrates": ("Carbohydrate", r"\b(carbs?|carbohydrates?|bot duong)\b"),
    "saturated-fat": ("Béo bão hòa", r"\b((?:chat )?beo bao hoa|bao hoa|saturated(?: fat)?)\b"),
    "added-sugars": ("Đường bổ sung", r"\b(duong (?:bo sung|(?:duoc )?them(?: vao)?)|added sugars?)\b"),
    "sugars": ("Đường", r"\b(duong|sugars?)\b"),
    "proteins": ("Đạm", r"\b(proteins?|dam)\b"),
    "sodium": ("Natri", r"\b(sodium|natri)\b"),
    "salt": ("Muối", r"\b(muoi|salt)\b"),
    "energy-kcal": ("Năng lượng", r"\b(nang luong|calo|kcal|calories?|energy)\b"),
    "fiber": ("Chất xơ", r"\b(xo|fibre|fiber)\b"),
    "fat": ("Chất béo", r"\b(beo|fat)\b"),
}


def product_answer(question: str, product: ProductOut, reading: NutritionReading | None = None) -> tuple[str, bool]:
    label_question, _ = split_explanation(question)
    plain = fold_vietnamese(label_question)
    if is_unrelated_homonym(question):
        return "Câu hỏi này nằm ngoài thông tin trên nhãn thực phẩm.", True
    # Folded “đường” and “dưỡng” coincide. Match the complete phrases before
    # interpreting standalone nutrient names, including when both are requested.
    nutrient_text = re.sub(r"\bdinh duong\b", " ", plain)
    keys = []
    for key, (_, pattern) in NUTRIENTS.items():
        if re.search(pattern, nutrient_text):
            keys.append(key)
            nutrient_text = re.sub(pattern, " ", nutrient_text)
    if not keys and asks_for_ingredient(label_question) and not re.search(r"di ung|allerg", plain):
        ingredients = (product.ingredients_text or "").strip()
        if not ingredients or not food_lookup(label_question).keys.issubset(food_lookup(ingredients).keys):
            return "Nhãn chưa đủ thông tin để xác nhận thành phần bạn hỏi.", True
        return "Thành phần ghi trên nhãn: " + ingredients, False
    # Preserve distinctions lost by accent folding (e.g. “của” is not crab).
    allergen_text = fold_vietnamese(re.sub(r"\b(của|cả|mẹ|trùng)\b", " ", label_question, flags=re.I))
    allergen_text = without_food_names(allergen_text)
    if re.search(r"di ung|allerg", plain) or (
        not keys and re.search(r"\b(co (the )?chua|chua|contains?|co .+ khong)\b", plain)
    ):
        specific = {
            key
            for key, aliases in ALLERGEN_ONTOLOGY.items()
            if any(re.search(rf"\b{re.escape(alias)}\b", allergen_text) for alias in aliases)
        }

        if not specific and food_lookup(label_question).keys:
            return "Nhãn chưa đủ thông tin để xác nhận chất gây dị ứng bạn hỏi.", True

        def canonical(value: str) -> str:
            term = fold_vietnamese(value.removeprefix("en:")).strip()
            return next((key for key, aliases in ALLERGEN_ONTOLOGY.items() if term in aliases), term)

        present = [canonical(v) for v in product.allergens if not specific or canonical(v) in specific]
        possible = [canonical(v) for v in product.traces if not specific or canonical(v) in specific]
        statements = []
        if present:
            statements.append("Nhãn ghi có chứa: " + ", ".join(present) + ".")
        if possible:
            statements.append("Nhãn ghi có thể chứa: " + ", ".join(possible) + ".")
        missing = specific.difference(present, possible)
        if reading is not None and (present or possible or missing):
            reading.allergens = AllergenReading(present=present, possible=possible, unknown=sorted(missing))
        if missing or not statements:
            subject = ", ".join(sorted(missing)) or "chất gây dị ứng"
            statements.append(f"Nhãn chưa đủ thông tin để xác nhận {subject}.")
        return " ".join(statements), bool(missing or not (present or possible))
    serving = bool(re.search(r"\b(khau phan|serving|moi phan)\b", plain))
    requested_basis = re.search(r"\b100\s*(ml|g(?:am)?)\b", plain)
    generic = not keys
    if generic and not re.search(r"nhan|dinh duong|thanh phan|phu hop|san pham|nutrition|di ung|allerg", plain):
        return "Chưa có bằng chứng trên nhãn để trả lời câu hỏi này.", True
    if generic:
        keys = ["energy-kcal", "proteins", "carbohydrates", "sugars", "added-sugars",
                "fat", "saturated-fat", "fiber", "sodium", "salt"]
    observations = []
    missing = []
    item = FoodReading(name=product.name or product.barcode)
    notes = []

    def record(label: str, amount: str, basis: str) -> None:
        observations.append(f"{label} {amount}{basis}")
        item.facts.append(NutrientFact(label=label, amount=amount.replace(".", ","), basis=basis.lstrip("/ ")))

    for key in keys:
        label = NUTRIENTS[key][0]
        found = False
        for suffix, denominator in (("100g", "100 g"), ("100ml", "100 ml")):
            if requested_basis and not serving:
                suffix_requested = "100ml" if requested_basis.group(1) == "ml" else "100g"
                if suffix != suffix_requested:
                    continue
            field_key = f"{key}_{suffix}"
            field = product.label_fields.get(field_key) or {}
            raw_has_unit = re.search(r"\d\s*(?:g|mg|kcal|kj)$", str(field.get("raw_value") or ""), re.I)
            if (
                field.get("basis") == "serving"
                and raw_has_unit
                and (serving or field_key not in product.nutriments)
            ):
                amount, unit = field.get("serving_size"), field.get("serving_unit")
                size = f" {amount:g} {unit}" if isinstance(amount, (float, int)) and amount > 0 and unit else ""
                record(label, str(field["raw_value"]), f" mỗi khẩu phần{size}")
                if not size:
                    notes.append("Nhãn thiếu kích thước khẩu phần để quy đổi về 100 g hoặc 100 ml")
                found = True
                break
            if serving:
                continue
            if field.get("qualifier") and field.get("basis") == suffix and raw_has_unit:
                record(label, str(field["raw_value"]), f"/{denominator}")
                found = True
                break
            try:
                value = float(product.nutriments[field_key])
            except (TypeError, KeyError, ValueError):
                continue
            if math.isfinite(value) and value >= 0:
                unit = "kcal" if key == "energy-kcal" else "g"
                record(label, f"{value:g} {unit}", f"/{denominator}")
                found = True
                break
        if not found and not generic:
            missing.append(label.lower())
    if missing:
        notes.append(
            "Thiếu dữ liệu "
            + ", ".join(missing)
            + (" theo khẩu phần" if serving else (" trên " + requested_basis[0] if requested_basis else ""))
        )
    notes = list(dict.fromkeys(notes))
    if reading is not None and item.facts:
        reading.items.append(item)
        reading.note = ". ".join(notes) + "." if notes else None
    observations.extend(notes)
    name = f"{product.name} ({product.barcode})" if product.name else product.barcode
    return (
        f"{name}. " + ". ".join(observations) + "." if observations else f"{name} chưa có số liệu dinh dưỡng phù hợp."
    ), bool(missing or not observations)
