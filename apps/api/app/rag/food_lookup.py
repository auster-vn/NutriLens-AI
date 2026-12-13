"""Resolve compound food names before individual words are used as evidence."""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from app.rag.food_tables import BASES, NAMES
from app.rag.meal_guides import guide_key
from app.rag.text import fold_vietnamese, question_key

# Keep names available when an individual reference expires or is withdrawn.
# A known ingredient with no eligible source must not fall back to a homonym.
_ALIASES = {
    "diep_ca": ("rau diếp cá", "rau dấp cá", "rau giấp cá", "diếp cá", "dấp cá", "giấp cá", "lá giấp",
                "ngư tinh thảo", "Houttuynia cordata", "fish mint", "fishwort"),
    "ca_chua": ("cà chua",),
    "ca_rot": ("cà rốt",),
    "ca_tim": ("cà tím",),
    "la_lot": ("lá lốt",),
    "rau_diep": ("rau diếp",),
    "kinh_gioi": ("kinh giới",),
    "rau_ma": ("rau má", "Centella asiatica"),
    "rau_ma_rung": ("rau má rừng",),
    "mong_toi": ("mồng tơi", "mùng tơi"),
    "ngo_ri": ("rau mùi", "ngò rí"),
    "ngo_gai": ("rau mùi tàu", "mùi tàu", "ngò gai", "ngò tàu", "Eryngium foetidum"),
    "rau_muong": ("rau muống",),
    "rau_ngo": ("rau ngổ", "ngò om"),
    "rau_ngot": ("rau ngót",),
    "rau_ram": ("rau răm", "Persicaria odorata", "laksa leaf"),
    "xa_lach": ("xà lách",),
    "tia_to": ("tía tô", "tử tô", "Perilla frutescens"),
    "hung_que": ("húng quế", "húng giổi", "é quế", "Ocimum basilicum"),
}
_NAMES = {**NAMES, **{question_key(alias): {key} for key, aliases in _ALIASES.items() for alias in aliases}}
_PATTERN = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")\b")

_NUTRIENTS = {
    "energy": r"calo|kcal|calories?|nang luong|cal",
    "protein": r"dam|proteins?",
    "carbohydrate": r"glucid|carbohydrates?|carbs?|bot duong",
    "fiber": r"xo|celluloza|fiber|fibre",
    "sugar": r"duong|sugars?",
    "vitamin_c": r"vitamin c|ascorbic acid",
    "fat": r"chat beo|lipids?|fat|chat mo",
    "sodium": r"natri|sodium",
    "calcium": r"canxi|calci|calcium",
    "potassium": r"kali|potassium",
    "iron": r"sat|iron",
    "zinc": r"kem|zinc",
    "cholesterol": r"cholesterol",
    "other": r"duong bo sung|duong tu do|duong them|added sugar|"
             r"vitamin (?!c\b)\w+|omega|muoi|magie|magnesium|phot pho|purin|chi so gi|bao hoa|trans fat"
             r"|folate|axit folic|gluten|lactose|duong huyet|iod|i ot|b12|vit d",
}


@dataclass(frozen=True)
class FoodLookup:
    keys: frozenset[str]
    nutrients: frozenset[str]
    view: str | None
    grams: Decimal | None = None

    weights: tuple[tuple[str, Decimal], ...] = ()
    total: bool = False

    def accepts(self, metadata: dict) -> bool:
        key = metadata.get("food_key")
        if not self.keys:
            return key is None
        return (
            key in self.keys
            and (self.view is None or metadata.get("food_view") == self.view)
            and (self.nutrients.issubset(metadata.get("nutrients", ())) or (
                len(self.keys) == 1 and key in BASES and "other" not in self.nutrients
                and bool(self.nutrients.intersection(metadata.get("values", {})))
            ))
        )


def without_food_names(plain: str) -> str:
    return _PATTERN.sub(" ", plain)


def asks_for_ingredient(question: str) -> bool:
    plain = question_key(question)
    return any(re.search(r"\b(chua|contains?|thanh phan co) (?:la |rau )?$", plain[:m.start()])
               for m in _PATTERN.finditer(plain))


_MASS = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*(kg|g|gr|gam|grams?)\b")
_PORTION = re.compile(r"\b(to|bat|chen|dia|suat|phan an|khau phan|ly|coc)\b")
# Do not serve values for a raw ingredient inside an unknown recipe or drink.
_UNSUPPORTED = re.compile(
    r"\b(ap chao|air fryer|hun khoi|xong khoi|chien khong dau|muoi chua|dong hop|sashimi|wagyu|"
    r"gia bao nhieu|tinh tien|mua|dao|ep|sinh to|kho|luoc|xao|say|chien|ran|nuong|hap|rang|ham|rim|om|tron|quay|nau|"
    r"canh|chao|sot|thit|hai san|nuoc|bot|sua|banh|mi|pho|bun|com|keo|che|bo|ga|tom|ca|"
    r"chay|lat|vien|chua benh|them|khong co|bo bot|bot di|it dau|khong dau|khong duong|chin|tai|"
    r"tuoi|song|dac biet|nuoc leo|khong da|da ga|khong mo|khong thit|xoi mo|ram|kho to|"
    r"pate|xuc xich|cha ca|xa xiu|thap cam|dac san|mat ong|rim|nuong|kho ga|ngam|ot|sua dac|"
    r"ung thu|than|huyet ap|tieu hoa|viem|dau da day|chong chi dinh|beo phi|me bau|cho be|"
    r"cach lam|cong thuc|co tot|an duoc|nen an|an kieng|dieu tri|tac dung|co loi|an toan|"
    r"tre em|em be|ba bau|cho con bu|dau than|tang huyet ap|gout|gut|tang can|tieu chay)\b"
)


def _plain(question: str) -> str:
    plain = question_key(re.sub(r"\b(cảm|cấm|cầm|tạo|ơi|buổi|chuỗi|ôi|ói|tảo)\b", " ", question.casefold()))
    # 'Buổi sáng', 'cảm', 'tạo' and 'ơi' are not fruit names.
    plain = re.sub(
        r"\bbuoi (?=sang|trua|chieu|toi|an)\b|\b(cam on|cam giac|ban oi)\b"
        r"|\btao (?=ra|nen|mau|ngot|mui|huong|vi|bot|dac|dong|hinh|khoi)\b",
        " ", plain,
    )
    return " ".join(plain.split())


def _options(name: str, question: str) -> set[str]:
    if name in ("bo kho", "thit bo kho"):
        if re.search(r"\bbò khô\b", question.casefold()):
            return {"nin_vpf_000447", "nin_7075"}
        if re.search(r"\bbò kho\b", question.casefold()):
            return {"nin_vpf_000053"}
    return _NAMES[name]


def _meal_weights(question, matches, nutrients):
    # Only sum explicit mass-first clauses. No distributing a single quantity
    # over an unspecified list or guessing the order of the foods.
    if len(nutrients) != 1 or "other" in nutrients or len(matches) not in (2, 3):
        return ()
    text = fold_vietnamese(question)
    parts = re.split(r"\s+va\s+|\s*\+\s*", text)
    if len(parts) != len(matches):
        return ()
    weights = {}
    for part, match in zip(parts, matches, strict=True):
        amounts = list(_MASS.finditer(part))
        if len(amounts) != 1 or question_key(part[amounts[0].end():]) != match[0]:
            return ()
        keys = [k for k in _options(match[0], question) if BASES.get(k) == "100g"]
        if len(keys) != 1 or keys[0] in weights:
            return ()
        number, unit = amounts[0].groups()
        if len(number) > 8:
            return ()
        weight = Decimal(number.replace(",", ".")) * (1000 if unit == "kg" else 1)
        if not 0 < weight <= 5000:
            return ()
        weights[keys[0]] = weight
    return tuple(weights.items())


def food_lookup(question: str) -> FoodLookup:
    question = unicodedata.normalize("NFC", question)
    plain = _plain(question)
    matches = list(_PATTERN.finditer(plain))
    if not matches and re.search(
        r"\b\d+(?:[.,]\d+)?\s*(?:kg|g|gr|gam|grams?)\s+\w+", fold_vietnamese(question)
    ) and not re.search(
        r"\b(nhan|san pham|barcode|hop|chai|nay|khau phan|tren|moi|ngay)\b", plain
    ):
        return FoodLookup(frozenset({"unknown_dish"}), frozenset(), "unavailable")
    if not matches and (guide := guide_key(plain)):
        return FoodLookup(frozenset({guide}), frozenset(), "guide")
    if not matches and not re.search(r"\b(nhan|san pham|barcode|hop|chai|nay)\b", plain) and re.search(
        r"\b(com tam|goi cuon|ca phe sua da|tra sua|(?:bun|pho|banh mi|chao|xoi|hu tieu|com) \w+)\b", plain
    ):
        return FoodLookup(frozenset({"unknown_dish"}), frozenset(), "unavailable")
    if not matches:
        return FoodLookup(frozenset(), frozenset(), None)
    # Preparation advice and broad omega-3 questions require explanatory sources.
    # Keep amounts, specific nutrient requests and product labels on their own routes.
    general = not re.search(
        r"\b(bao nhieu|mg|gam|\d+g?|lieu|calo|kcal|dam|protein|natri|dinh duong|chat beo|"
        r"barcode|nhan|san pham|goi|hop|benh|di ung|thuoc|chua benh)\b", plain.replace("omega 3", "")
    )
    named = {m[0] for m in matches}
    if general and (
        (named == {"ca hoi"} and re.search(r"\bomega 3\b", plain))
        or (all(name.startswith("trung ") for name in named)
            and re.search(r"\b(khac|so sanh|nen an|cach che bien|tot hon|tot khong)\b", plain))
    ):
        return FoodLookup(frozenset(), frozenset(), None)
    amounts = _MASS.findall(fold_vietnamese(question))
    grams = None
    if amounts:
        number, unit = amounts[0]
        grams = Decimal(number.replace(",", ".")) * (1000 if unit == "kg" else 1) if len(number) <= 8 else Decimal(0)
    rest = without_food_names(plain)
    portion = bool(_PORTION.search(rest))
    resolved = set()
    for match in matches:
        options = _options(match[0], question)
        desired = "100g" if amounts else "portion"
        resolved.update({k for k in options if BASES.get(k) == desired} or options)
    keys = frozenset(resolved)
    # Distinguish the word dưỡng in “dinh dưỡng” from đường (sugar).
    terms = re.sub(r"\b(dinh duong|bot duong)\b", lambda m: "carb" if m[0] == "bot duong" else "", rest)
    nutrients = frozenset(k for k, pattern in _NUTRIENTS.items() if re.search(r"\b(?:" + pattern + r")\b", terms))
    view = None
    if nutrients or re.search(r"\b(dinh duong|100\s*g|thanh phan)\b", rest):
        view = "composition"
    # A composition record provides no evidence for treatment or an unindexed recipe.
    remainder = rest.replace("gia tri", "").replace("tat ca", "").replace("ca hai", "")
    medical = re.search(r"\bchữa\b", question.casefold()) or re.search(
        r"\b(tri|chua benh|chua duoc|lieu dung|lieu luong|tieu duong|benh|thuoc|"
        r"thai ky|mang thai|di ung|giam can|giam duong huyet)\b", remainder
    )
    if not keys.isdisjoint(BASES):
        bases = {BASES.get(k) for k in keys}
        # Quantities apply to a single identified food or a shared reference mass.
        leftover = _MASS.sub(" ", fold_vietnamese(question))
        remaining = without_food_names(question_key(leftover))
        total = bool(re.search(r"\btong\b", plain))
        combine = total or bool(re.search(r"\bso sanh\b", plain))
        weights = _meal_weights(question, matches, nutrients) if combine and len(amounts) > 1 else ()
        if weights:
            grams = None
        invalid_quantity = (
            (len(amounts) > 1 and not weights)
            or (total and len(matches) > 1 and not weights)
            or (grams is not None and (not 0 < grams <= 5000 or bases != {"100g"}))
            or re.search(r"\b\d+\w+|\b\d+\s*(?:mg|mcg|ug|oz|lb|lbs|l|dl|cl|kg|g|gr|gam|grams?)\b", remaining)
            or re.search(r"\btao (tau|my|do|xanh|nhat|uc)\b|\bbo dau phong\b", plain)
            or re.search(r"\d[.,]\d{3}\s*(?:k?g|gr|gam|grams?)\b", fold_vietnamese(question))
            or re.search(r"\b(ml|lit|nua|vai|hai|ba|bon|nam|lang|can|ta|kg|muong|thia)\b|\b\d+\s*ml\b", remaining)
            or re.search(r"\b(?!1\b)\d+\b", remaining)
            or re.search(r"[-−/]\s*\d|\d\s*[-–/]\s*\d|\d[.,]\d{3}\s*[gG]", question)
            or (len(matches) > 1 and grams is not None and not re.search(r"\b(so sanh|moi loai)\b", plain))
            or (bases == {"100g"} and grams is None
                and (portion or re.search(r"\b(mot|1) (qua|trai|cu|cai|mieng|o|don|bap)\b", remaining)))
        )
        unsupported = _UNSUPPORTED.search(
            remainder.replace("bot duong", "").replace("ham luong", "")
        )
        if ("thit bo kho" in named or "bo kho" in named) and not re.search(r"\bbò kh[oô]\b", question.casefold()):
            return FoodLookup(keys, nutrients, "ambiguous")
        if medical or invalid_quantity or unsupported or len(keys) > 3 or len(bases) > 1:
            view = "unavailable"
        else:
            view = "composition"
        return FoodLookup(keys, nutrients, view, grams, weights, total)
    prepared = re.search(r"\b(nuoc ep|sinh to|kho|luoc|xao|vien nen|phoi|say|ap chao|hun khoi)\b", rest)
    if view == "composition":
        prepared = prepared or re.search(r"\b(nuoc|canh|nau|vien|bot|sot|ca|fish|hai san)\b", remainder)
    if re.search(r"\b\d+\s*(?:mg|ml|mcg|oz|lb|l|ug)\b|\b\d+[a-z]+\b", _MASS.sub("", fold_vietnamese(question))):
        prepared = True
    if medical or prepared or (amounts and (len(amounts) != 1 or grams != 100)):
        view = "unavailable"
    return FoodLookup(keys, nutrients, view)
