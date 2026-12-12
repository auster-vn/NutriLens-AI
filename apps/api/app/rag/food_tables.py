"""Versioned reference observations. Each row becomes one individually withdrawable source."""

import csv
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.rag.contracts import SourceDocument
from app.rag.text import question_key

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
    "1": "bát cơm|chén cơm|lưng bát cơm|bát cơm trắng|chén cơm trắng",
    "6": "bát cơm|chén cơm|đầy bát cơm|bát cơm trắng|chén cơm trắng",
    "13": "cơm sườn", "31": "canh khổ qua nhồi thịt|canh mướp đắng nhồi thịt",
    "33": "canh rau ngót thịt băm", "44": "cá lóc kho|cá quả kho", "53": "bò kho",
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
             "effective_from": "2026-12-12", "reviewed_at": "2026-12-12", "expires_at": "2027-03-12",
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


def table_answer(hits, citations, nutrients: frozenset[str], grams: Decimal | None) -> str | None:
    # Use only evidence in the active chunk. Never look up a newer value by its code.
    sources = {h.chunk.source_filename: h.chunk.metadata for h in hits}
    parts = []
    for i, citation in enumerate(citations, 1):
        meta = sources[citation.source]
        name, values, basis = meta.get("food_name"), meta.get("values"), meta.get("basis")
        if not name or not values or basis not in ("portion", "100g") or not nutrients.issubset(values):
            return None
        label = "phần mẫu" if basis == "portion" else "100 g phần ăn được"
        if f"{name} ({label}) có {quantities(values)}." != citation.snippet:
            return None
        focus = nutrients or {"energy", "protein", "fat", "carbohydrate", "fiber", "sodium"}
        if basis == "100g" and grams is not None and grams != 100:
            amount = quantities(values, focus, grams)
            parts.append(f"{name} ({display(grams)} g phần ăn được) ước tính có {amount} [{i}].")
        else:
            parts.append(f"{name} ({label}) có {quantities(values, focus)} [{i}].")
    if len(citations) == 2 and len(nutrients) == 1:
        nutrient = next(iter(nutrients))
        left, right = [Decimal(sources[c.source]["values"][nutrient]) for c in citations]
        delta = abs(left - right) * (grams or Decimal(100)) / 100
        if delta >= Decimal("0.005"):
            high, low = (1, 2) if left > right else (2, 1)
            parts.append(f"Mẫu [{high}] nhiều hơn mẫu [{low}] khoảng {display(delta)} {UNITS[nutrient]}.")
    if basis == "portion":
        parts.append("Đây là số liệu theo phần mẫu của Viện Dinh dưỡng. Khẩu phần và công thức thực tế có thể khác.")
    elif grams is not None and grams != 100:
        parts.append(f"Cách tính là nhân giá trị trên 100 g với {display(grams)} rồi chia 100.")
    return " ".join(parts)
