"""Versioned reference observations. Each row becomes one individually withdrawable source."""

import csv
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.rag.contracts import SourceDocument
from app.rag.text import question_key
from app.schemas.rag import Citation, FoodReading, NutrientFact, NutritionReading

BASE = "https://viendinhduong.vn/vi/cong-cu-va-tien-ich/gia-tri-dinh-duong-"
RICE = "https://www.ars.usda.gov/ARSUserFiles/80400535/Data/SR/SR28/reports/sr28fg20.pdf#page=325"
UNITS = {
    "energy": "kcal", "protein": "g đạm", "fat": "g chất béo", "carbohydrate": "g carbohydrate",
    "fiber": "g chất xơ", "sodium": "mg natri", "potassium": "mg kali", "calcium": "mg canxi",
    "iron": "mg sắt", "zinc": "mg kẽm", "vitamin_c": "mg vitamin C", "cholesterol": "mg cholesterol",
    "sugar": "g đường tổng số",
}
# Multiple examples for a broad dish name. They are kept separate, never averaged.
EXTRA = {
    "3024": "bột đậu phộng", "3027": "đậu hũ nướng|đậu hủ nướng",
    "3028": "hạt bí rang", "3031": "sữa bột đậu tương",
    "3041011": "hướng dương rang", "3044011": "hạt mắc ca rang|mắc ca rang",
    "3046011": "dẻ cười rang", "4002002": "bí xanh luộc|bí đao luộc",
    "4007002": "cà rốt luộc", "4011": "bắp cải đỏ", "4011002": "bắp cải đỏ luộc",
    "4015002": "cải thìa luộc", "4023": "củ sắn tươi", "4029002": "đậu que luộc",
    "4035": "giá đậu nành", "4036002": "giá đỗ luộc", "4038": "hành lá|hành hoa",
    "4073002": "rau dền đỏ luộc", "4076002": "rau lang luộc",
    "4096": "su hào", "4098": "su su|trái su su", "4099": "bông cải trắng",
    "4099002": "bông cải trắng luộc", "4125": "nấm mèo khô", "4126": "nấm đông cô khô",
    "4127": "nấm đông cô tươi", "4128": "nấm mỡ|nấm tây", "4135": "cải chíp",
    "4135002": "cải chíp luộc", "5003": "quả chanh|trái chanh", "5004": "chôm chôm",
    "5018": "quả roi", "5022": "sapoche|sa pô chê", "5023": "quả lê|trái lê",
    "5024": "quả lựu|trái lựu", "5034": "quả na|mãng cầu ta", "5041": "bơ vỏ tím",
    "5048": "sầu riêng", "5050": "quả táo ta", "5060": "trái dưa lưới",
    "6010": "dầu đậu nành", "8062": "cá diêu hồng",
    "1": "bát cơm|chén cơm|lưng bát cơm|bát cơm trắng|chén cơm trắng",
    "6": "bát cơm|chén cơm|đầy bát cơm|bát cơm trắng|chén cơm trắng",
    "13": "cơm sườn", "31": "canh khổ qua nhồi thịt|canh mướp đắng nhồi thịt",
    "33": "canh rau ngót thịt băm", "44": "cá lóc kho|cá quả kho", "53": "bò kho", "447": "bò khô", "7075": "bò khô",
    "56": "thịt kho tàu", "84": "bắp cải luộc",
    "94": "gà luộc", "95": "ba chỉ luộc", "124": "đậu hũ chiên|đậu phụ chiên|đậu hũ rán",
    "169": "khổ qua xào trứng",
    "219": "bún bò Huế|bún bò giò heo|bún bò", "223": "bún chả Hà Nội",
    "233": "bún riêu", "238": "cháo bồ câu", "255": "hủ tiếu|hủ tíu|hủ tíu nước",
    "270": "phở bò|phở bò chín|phở chín", "273": "phở bò|phở bò tái|phở tái",
    "275": "phở xào bò", "278": "phở gà", "287": "bánh bao thịt",
    "292": "bánh cuốn", "293": "bánh cuốn", "309": "bánh mì trứng", "352": "xôi đậu xanh",
    "356": "xôi đậu phộng", "374": "trứng cút luộc", "377": "trứng gà luộc|trứng luộc",
    "378": "trứng gà chiên|trứng gà rán", "379": "hột vịt lộn", "390": "sữa đậu nành",
    "464": "nước ép cam", "466": "nước dừa",
    "15063": "nem rán|chả giò chiên", "15067": "phở gà",
    "1004": "gạo trắng|gạo tẻ", "1007": "bắp tươi", "1005": "gạo lứt", "1020": "bún tươi", "1043": "mì ăn liền",
    "2008": "khoai lang sống", "3004": "đậu đen khô", "3007": "đậu nành khô|đậu tương khô",
    "3010": "đậu xanh khô", "3015": "hạt điều", "3017": "đậu phộng khô|lạc khô",
    "3025": "đậu hũ|đậu hủ|đậu hũ sống|tofu", "3025002": "đậu hũ luộc", "3032": "sữa đậu nành",
    "3042011": "hạnh nhân rang", "3043011": "óc chó rang", "4002": "bí đao|bí xanh",
    "4003": "bí đỏ|bí ngô", "4003002": "bí đỏ luộc", "4010": "bắp cải|cải bắp",
    "4010002": "bắp cải luộc", "4013": "tần ô", "4014": "cải xoong", "4015": "cải thìa",
    "4027": "dưa leo", "4036": "giá đỗ", "4055": "khổ qua", "4055002": "khổ qua luộc",
    "4076": "rau lang", "4080002": "mồng tơi luộc", "4100": "bông cải xanh",
    "4100002": "bông cải xanh luộc", "4133": "nấm kim châm", "5001": "quả bưởi|bưởi",
    "5002": "quả cam|trái cam|cam", "5006": "chuối", "5007": "chuối",
    "5014": "quả dứa|trái thơm", "5017": "đu đủ", "5035": "quả nhãn",
    "5040": "ổi|quả ổi|ổi chín", "5042": "quả bơ|trái bơ", "5044": "thanh long",
    "5051": "táo|quả táo", "5055": "xoài", "5056": "kiwi", "6014": "dầu ô liu",
    "7003": "thịt bò|thịt bò tươi", "7004": "thịt bò|thịt bò tươi",
    "7013": "thịt gà", "7017": "thịt heo nạc|thịt nạc heo",
    "7085": "thịt thăn heo",
    "7089": "ức gà|lườn gà|ức gà sống|ức gà tươi|thịt ức gà|thịt ức gà sống", "8022": "cá lóc",
    "9001": "trứng gà", "9007": "trứng cút", "9010": "hột vịt lộn",
    "15065": "phở bò|phở chín", "15066": "phở bò|phở tái", "15069": "xôi đậu xanh",
    "15071": "xôi đậu phộng", "us20045": "cơm trắng|cơm tẻ|cơm chín|cơm trắng chín|bát cơm trắng|chén cơm trắng",
}


def display(value: Decimal) -> str:
    if value and value < Decimal("0.005"):
        return "<0,01"
    number = value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return format(number.normalize(), "f").replace(".", ",")


def quantities(values: dict, nutrients=frozenset(), grams: Decimal = Decimal(100)) -> str:
    return ", ".join(f"{display(Decimal(values[k]) * grams / 100)} {unit}"
                     for k, unit in UNITS.items() if k in values and (not nutrients or k in nutrients))


def _records():
    with (Path(__file__).resolve().parents[2] / "data/food_tables/nin.csv").open(encoding="utf8") as f:
        for row in csv.DictReader(f):
            code = row.pop("code")
            name = row.pop("name").replace(", raw", ", sống")
            if code == "3032":
                name = "Sữa đậu nành (công thức một trăm gam đậu mỗi lít)"
            yield code, name, {k: v for k, v in row.items() if v}
    yield "us20045", "Cơm trắng hạt dài đã nấu, gạo tăng cường vi chất", {
        "energy": "130", "protein": "2.69", "fat": "0.28", "carbohydrate": "28.17", "fiber": "0.4",
        "sodium": "1", "potassium": "35", "calcium": "10", "iron": "1.2", "zinc": "0.49", "sugar": "0.05",
    }


def _build():
    sources = []
    names = defaultdict(set)
    for code, name, values in _records():
        dish = code.startswith(("VPF-", "SFF-"))
        short = str(int(code[4:])) if code.startswith("VPF-") else code
        key = "nin_" + code.lower().replace("-", "_") if code != "us20045" else "us20045"
        basis = "portion" if dish else "100g"
        label = "phần mẫu" if dish else "100 g phần ăn được"
        agency = "Viện Dinh dưỡng" if code != "us20045" else "USDA SR28"
        url = BASE + ("mon-an" if dish else "thuc-pham") if code != "us20045" else RICE
        title = f"{name} · {agency} · {code}"
        body = f"{name} ({label}) có {quantities(values)}."
        sources.append(SourceDocument(
            f"{key}.md", title, f"# {title}\n\n{body}",
            {"authority": agency, "jurisdiction": "VN" if code != "us20045" else "US",
             "source_url": url, "risk_level": "food", "evidence_level": "reference",
             "status": "approved", "review_owner": "nutrilens-data", "review_method": "automated-unit-and-energy",
             "effective_from": "2026-12-12", "expires_at": "2027-03-12",
             "reviewed_at": "2026-12-13" if "sugar" in values and code != "us20045" else "2026-12-12",
             "food_key": key, "food_view": "composition", "food_code": code, "domains": [key, name],
             "nutrients": list(values), "values": values, "basis": basis, "food_name": name},
        ))
        aliases = [name, *EXTRA.get(short, "").split("|")]
        stripped = name.removesuffix(", tươi").removesuffix(", sống")
        if len(stripped.split()) >= 2:
            aliases.append(stripped)
        for alias in aliases:
            if alias:
                names[question_key(alias)].add(key)
    return tuple(sources), dict(names)


TABLES, NAMES = _build()
BASES = {s.metadata["food_key"]: s.metadata["basis"] for s in TABLES}

# The older 2007 vegetable records quote a fixed sentence, including a
# cellulose measurement that must not be relabelled as total dietary fibre.
_VEGETABLE = re.compile(
    r"Với 100 g phần ăn được của (?P<name>[^,]+), Bảng thành phần thực phẩm Việt Nam năm 2007 ghi "
    r"(?P<energy>[\d,]+ kcal), (?P<protein>[\d,]+ g) đạm, (?P<carbohydrate>[\d,]+ g) glucid, "
    r"(?P<fiber>[\d,]+ g) xơ theo chỉ tiêu celluloza(?:, (?P<sugar>[\d,]+ g) đường tổng số)? "
    r"và (?P<vitamin_c>[\d,]+ mg) vitamin C\."
)
_VEGETABLE_LABELS = {
    "energy": "Năng lượng", "protein": "Đạm", "carbohydrate": "Glucid",
    "fiber": "Xơ (celluloza)", "sugar": "Đường tổng số", "vitamin_c": "Vitamin C",
}


def vegetable_reading(hits, citations: list[Citation], nutrients: frozenset[str]) -> NutritionReading | None:
    sources = {hit.chunk.source_filename: hit.chunk.metadata for hit in hits}
    intro = []
    reading = NutritionReading(basis="100 g phần ăn được")
    for i, citation in enumerate(citations, 1):
        meta = sources[citation.source]
        if meta.get("food_view") == "identity":
            intro.append(f"{' '.join(p.snippet for p in citation.passages)} [{i}]")
            continue
        match = _VEGETABLE.fullmatch(citation.snippet)
        if meta.get("food_view") != "composition" or not match:
            return None
        item = FoodReading(name=match["name"].capitalize(), citation=i)
        for key, label in _VEGETABLE_LABELS.items():
            if match[key] and (not nutrients or key in nutrients):
                item.facts.append(NutrientFact(label=label, amount=match[key]))
        if not item.facts or (nutrients and len(item.facts) != len(nutrients)):
            return None
        reading.items.append(item)
    reading.introduction = "\n\n".join(intro) or None
    return reading if reading.items else None


def table_answer(
    hits, citations, nutrients: frozenset[str], grams: Decimal | None,
    weights: tuple[tuple[str, Decimal], ...] = (), total: bool = False,
) -> tuple[str, NutritionReading] | None:
    # Use only evidence in the active chunk. Never look up a newer value by its code.
    sources = {h.chunk.source_filename: h.chunk.metadata for h in hits}
    parts = []
    reading = NutritionReading()
    focus = nutrients or {"energy", "protein", "fat", "carbohydrate", "fiber", "sodium"}
    by_key = dict(weights)
    missing = set()
    if weights and (len(weights) != len(citations) or
                    {sources[c.source].get("food_key") for c in citations} != by_key.keys()):
        return None
    for i, citation in enumerate(citations, 1):
        meta = sources[citation.source]
        name, values, basis = meta.get("food_name"), meta.get("values"), meta.get("basis")
        if not name or not values or basis not in ("portion", "100g"):
            return None
        weight = by_key.get(meta.get("food_key"), grams or Decimal(100))
        weight_text = format(weight.normalize(), "f").replace(".", ",")
        missing.update(nutrients.difference(values))
        if missing and (len(citations) != 1 or "other" in missing):
            return None
        label = "phần mẫu" if basis == "portion" else "100 g phần ăn được"
        if f"{name} ({label}) có {quantities(values)}." != citation.snippet:
            return None
        if basis == "portion" and (grams is not None or weights):
            return None
        portion = "Mỗi phần mẫu" if basis == "portion" else f"{weight_text} g phần ăn được"
        if not weights and reading.basis and reading.basis != portion:
            return None
        reading.basis = "Theo lượng từng món" if weights else portion
        item = FoodReading(name=f"{name} ({weight_text} g)" if weights else name, citation=i)
        for key, unit in UNITS.items():
            if key not in focus or key not in values:
                continue
            symbol, _, nutrient = unit.partition(" ")
            raw = Decimal(values[key])
            amount = f"{display(raw * weight / 100)} {symbol}"
            calc = None
            if weight != 100:
                calc = f"{display(raw)} {symbol} × {weight_text} ÷ 100 ≈ {amount}"
            item.facts.append(NutrientFact(
                label=nutrient[:1].upper() + nutrient[1:] or "Năng lượng", amount=amount, calculation=calc,
            ))
        if not item.facts:
            return None
        reading.items.append(item)
        amount = quantities(values, focus, weight)
        qualifier = "ước tính " if weight != 100 else ""
        parts.append(f"{name} ({portion.lower()}) {qualifier}có {amount} [{i}].")
    if total and weights:
        nutrient = next(iter(nutrients))
        summed = sum(Decimal(m["values"][nutrient]) * by_key[m["food_key"]] / 100
                     for m in (sources[c.source] for c in citations))
        reading.comparison = f"Tổng ước tính khoảng {display(summed)} {UNITS[nutrient]}."
        parts.append(reading.comparison)
    elif len(citations) == 2 and len(nutrients) == 1:
        nutrient = next(iter(nutrients))
        left, right = [Decimal(m["values"][nutrient]) * by_key.get(m.get("food_key"), weight) / 100
                       for m in (sources[c.source] for c in citations)]
        delta = abs(left - right)
        if delta >= Decimal("0.005"):
            high, low = reading.items if left > right else reversed(reading.items)
            if high.name == low.name:
                reading.comparison = f"Hai phần chênh nhau khoảng {display(delta)} {UNITS[nutrient]}."
            else:
                lower_name = low.name[:1].lower() + low.name[1:]
                reading.comparison = f"{high.name} nhiều hơn {lower_name} khoảng {display(delta)} {UNITS[nutrient]}."
            parts.append(reading.comparison)
    if basis == "portion":
        reading.note = "Lượng thực tế tùy công thức và kích thước phần ăn."
    elif weights:
        reading.note = "Tính từng món theo khối lượng phần ăn được, làm tròn sau khi tính."
    elif weight != 100:
        reading.note = f"Ước tính từ số liệu trên 100 g, nhân với {weight_text} rồi chia cho 100."
    if missing:
        labels = [UNITS[k].partition(" ")[2] or "năng lượng" for k in UNITS if k in missing]
        reading.note = ((reading.note or "") + " Chưa có số liệu về " + ", ".join(labels) +
                        " cho mẫu này. Không thể coi giá trị thiếu là 0.").strip()
    if reading.note:
        parts.append(reading.note)
    return "\n\n".join(parts), reading
