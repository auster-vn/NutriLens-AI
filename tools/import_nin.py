"""Normalize selected NIN numerical observations from local copies of the two public lookups.

Run from the repository root. See docs/FOOD_TABLES.md for the source URLs.
"""
import argparse
import csv
import hashlib
import io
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


# Technical review for one exact 100 g edible-portion dataset, not a
# blanket rule for subsequent imports. 4139 needs clarification of the sample.
SUGAR_SOURCE = "bf080dde60f7c5c1ee00d266e12f0d5928a3f7abb2601ee4f0019d9b3f367235"
SUGAR_CODES = frozenset("""
10002 10007 1007 1007014 1008 1027014 1032 3015 3020 3020011 3041011 3042011 3043011 3044011 3046011
4007002 4010 4010002 4011 4011002 4014 4015 4015002 4016 4016002 4018 4019 4019002 4021 4021002 4027
4031 4036 4036002 4039 4045 4052 4053 4061 4063 4067 4068 4075 4096 4096002 4098 4098002 4099 4099002
4100 4100002 4103 4130 4133 4134 4134002 4135 4135002 5002 5006 5017 5023 5024 5031 5032 5037 5040
5042 5051 5055 5056 5060 9001 9002 9003 9004 9007
""".split())


def sugar_status(fields, row, digest):
    if len(fields) != 1 or fields[0].get("unit") != "g" or fields[0].get("name_en") != "Sugars, total":
        return "check_schema"
    value = fields[0].get("value")
    if value is None:
        return "missing"
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        return "invalid"
    if value == 0:
        return "verify_zero"
    if "carbohydrate" not in row:
        return "missing_reference"
    if value > row["carbohydrate"]:
        return "above_carbohydrate"
    if digest != SUGAR_SOURCE or row["code"] not in SUGAR_CODES:
        return "pending_review"
    row["sugar"] = value
    return "technical_check"


def build(foods, dishes):
    records = {}
    seen = set()
    report = {"schema": 2, "inputs": [], "sugar": {}, "verify_zeros": [], "rejected": [], "excluded": 0}
    for dish, files in [(False, [foods]), (True, dishes)]:
        total = None
        count = 0
        for page, file in enumerate(files, 1):
            raw = file.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            batch = json.loads(raw)
            if total is None:
                total = batch["total"]
            if (batch["current_page"] != page or batch["total"] != total or not batch["data"]
                    or batch.get("last_page", len(files)) != len(files)):
                raise ValueError("Inconsistent NIN pagination")
            count += len(batch["data"])
            report["inputs"].append(dict(page=page, sha256=digest, count=len(batch["data"]), total=total))
            for item in batch["data"]:
                code = item["code"]
                if code in seen:
                    raise ValueError(f"Repeated code {code}")
                seen.add(code)
                if not selected(code, dish, item["name_vi"]):
                    report["excluded"] += 1
                    continue
                row = normalize(item, dish)
                if not row:
                    report["rejected"].append(code)
                    continue
                fields = item["nutritional_components" if dish else "nutrition"]
                for field in fields:
                    if field["amount" if dish else "value"] == 0 and any(
                        field["key"] in aliases for aliases in FIELDS.values()
                    ):
                        report["verify_zeros"].append([code, field["key"]])
                sugars = [f for f in fields if f["key"] == "sugars-total"]
                if sugars and not dish:
                    report["sugar"][code] = sugar_status(sugars, row, digest)
                records[code] = row
        if count != total:
            raise ValueError("Incomplete NIN batch")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["code", "name", "energy", *FIELDS, "sugar"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(row for code, row in sorted(records.items()))
    content = buf.getvalue().encode()
    report["accepted"] = len(records)
    report["csv_sha256"] = hashlib.sha256(content).hexdigest()
    return content, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("foods", type=Path)
    parser.add_argument("dishes", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, default=Path("nin.candidate.csv"))
    args = parser.parse_args()
    content, report = build(args.foods, args.dishes)
    if args.output.resolve() == TARGET.resolve():
        raise ValueError("Compare the candidate and review its manifest before replacing the bundled table")
    args.output.write_bytes(content)
    args.output.with_suffix(".manifest.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(report["accepted"], "accepted,", len(report["rejected"]), "rejected,", report["csv_sha256"])


if __name__ == "__main__":
    main()
