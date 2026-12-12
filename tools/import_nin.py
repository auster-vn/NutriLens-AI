"""Normalize selected NIN numerical observations from local copies of the two public lookups.

Run from the repository root. See docs/FOOD_TABLES.md for the source URLs.
"""
import argparse
import csv
import json
import math
import unicodedata
from pathlib import Path

FIELDS = {
    "protein": ("protein", "chat-dam"),
    "fat": ("total-lipid-fat", "chat-beo", "lipid"),
    "carbohydrate": ("carbohydrate-by-difference", "chat-bot-duong", "carbohydrate"),
    "fiber": ("fibre-total-dietary", "xo", "chat-xo"),
    "sodium": ("na", "natri"),
    "potassium": ("k", "kali", "potassium"),
    "calcium": ("ca", "canxi", "calcium"),
    "iron": ("fe", "sat", "iron"),
    "zinc": ("zn", "kem", "zinc"),
    "vitamin_c": ("vit-c", "vitamin-c"),
    "cholesterol": ("cholesterol",),
}
TARGET = Path("apps/api/data/food_tables/nin.csv")


def normalize(item, dish):
    columns = ("amount", "unit_name") if dish else ("value", "unit")
    raw = {v["key"]: (v[columns[0]], v[columns[1]]) for v in
           item["nutritional_components" if dish else "nutrition"]}
    energy = item["total_energy" if dish else "energy"]
    if not isinstance(energy, (int, float)) or not 0 < energy <= (2000 if dish else 900):
        return
    if dish and raw.get("nang-luong") != (energy, "Kcal"):
        return
    vals = {}
    for key, aliases in FIELDS.items():
        unit = "g" if key in ("protein", "fat", "carbohydrate", "fiber") else "mg"
        matches = [(x, u) for k, (x, u) in raw.items() if k in aliases]
        if len(matches) != 1:
            continue
        value, label = matches[0]
        if label != unit or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
            continue
        if value > {"iron": 50, "zinc": 50, "vitamin_c": 500, "fiber": 50}.get(key, 200 if unit == "g" else 5000):
            continue
        vals[key] = value
    macros = sum(vals.get(k, 0) for k in ("protein", "fat", "carbohydrate"))
    calc = 4 * macros + 5 * vals.get("fat", 0)
    if not macros or (not dish and macros > 101) or abs(calc - energy) > max(8, energy * 0.16):
        return
    return dict(code=item["code"], name=unicodedata.normalize("NFC", " ".join(item["name_vi"].split())),
                energy=energy, **vals)


def selected(code, dish, name):
    if dish and code.startswith("SFF-"):
        return (len(name) <= 22 and not any(c.isdigit() for c in name)
                and name not in {"Phở Thìn", "Bánh gà Hồng Mai", "Sữa chua chân trâu",
                                 "Bánh mì - xôi chảo", "Nem Thính", "Bún ngâm", "Cơm bụi", "Bánh khoai"})

    if dish:
        return code.startswith("VPF-") and (
            6 <= int(code[4:]) <= 381 or int(code[4:]) in {1, 2, 4, 390, *range(436, 455), 462, *range(464, 477)}
        ) and int(code[4:]) not in {
            7, 9, 20, 21, 108, 148, 198, 199, 201, 202, 308, 314, 328, 329, 366, 370,
        }
    n = int(code)
    # Keep original names for existing herb references. No silent replacement of their fibre definition.
    if n in {4005, 4007, 4009, 4046, 4069, 4071, 4077, 4078, 4079, 4080, 4081,
             4082, 4083, 4085, 4086, 4088, 4090, 4102, 5045, 5047, 10003, 10004,
             15019, 15022, 15025, 15032, 15040, 15059, 15075, 15076}:
        return False
    return (1000 < n < 6000 or 6005 <= n <= 6014 or 7000 < n < 7124 or 8000 < n < 8090
            or 9000 < n <= 9012 or 10000 < n < 10010 or 15000 < n < 15100
            or 1000000 < n < 8100000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("foods", type=Path)
    parser.add_argument("dishes", type=Path, nargs="+")
    args = parser.parse_args()
    records = {}
    for file in [args.foods, *args.dishes]:
        for item in json.loads(file.read_text(encoding="utf8"))["data"]:
            code = item["code"]
            if not selected(code, file != args.foods, item["name_vi"]):
                continue
            if code in records:
                raise ValueError(f"Repeated code {code}")
            records[code] = normalize(item, file != args.foods)
    rows = [item for code, item in sorted(records.items()) if item]
    print(f"{len(rows)} accepted of {len(records)} selected")
    with TARGET.open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["code", "name", "energy", *FIELDS], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
