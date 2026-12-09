"""Resolve compound food names before individual words are used as evidence."""

import re
from dataclasses import dataclass

from app.rag.text import question_key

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
_NAMES = {question_key(alias): key for key, aliases in _ALIASES.items() for alias in aliases}
_PATTERN = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")\b")

_NUTRIENTS = {
    "energy": r"calo|kcal|calories?|nang luong",
    "protein": r"dam|proteins?",
    "carbohydrate": r"glucid|carbohydrates?|carbs?|bot duong",
    "fiber": r"xo|celluloza|fiber|fibre",
    "sugar": r"duong|sugars?",
    "vitamin_c": r"vitamin c|ascorbic acid",
    "other": r"vitamin (?!c\b)\w+|chat beo|lipid|natri|sodium|canxi|calci|sat|kem|kali|omega|cholesterol",
}


@dataclass(frozen=True)
class FoodLookup:
    keys: frozenset[str]
    nutrients: frozenset[str]
    view: str | None

    def accepts(self, metadata: dict) -> bool:
        key = metadata.get("food_key")
        if not self.keys:
            return key is None
        return (
            key in self.keys
            and (self.view is None or metadata.get("food_view") == self.view)
            and self.nutrients.issubset(metadata.get("nutrients", ()))
        )


def without_food_names(plain: str) -> str:
    return _PATTERN.sub(" ", plain)


def asks_for_ingredient(question: str) -> bool:
    plain = question_key(question)
    return any(re.search(r"\b(chua|contains?|thanh phan co) (?:la |rau )?$", plain[:m.start()])
               for m in _PATTERN.finditer(plain))


def food_lookup(question: str) -> FoodLookup:
    plain = question_key(question)
    keys = frozenset(_NAMES[match[0]] for match in _PATTERN.finditer(plain))
    if not keys:
        return FoodLookup(keys, frozenset(), None)
    rest = without_food_names(plain)
    # Distinguish the word dưỡng in “dinh dưỡng” from đường (sugar).
    terms = re.sub(r"\b(dinh duong|bot duong)\b", lambda m: "carb" if m[0] == "bot duong" else "", rest)
    nutrients = frozenset(k for k, pattern in _NUTRIENTS.items() if re.search(r"\b(?:" + pattern + r")\b", terms))
    view = None
    if nutrients or re.search(r"\b(dinh duong|100\s*g|thanh phan)\b", rest):
        view = "composition"
    # These cards describe the named food. They cannot establish treatment,
    # a prepared drink's composition, or a comparison with unindexed seafood.
    remainder = rest.replace("gia tri", "").replace("tat ca", "").replace("ca hai", "")
    medical = re.search(r"\bchữa\b", question.casefold()) or re.search(
        r"\b(tri|chua benh|chua duoc|lieu dung|lieu luong|tieu duong|benh|thuoc|"
        r"thai ky|mang thai|di ung|giam can|giam duong huyet)\b", remainder
    )
    prepared = re.search(r"\b(nuoc ep|sinh to|kho|luoc|xao|vien nen|phoi|say)\b", rest)
    if view == "composition":
        prepared = prepared or re.search(r"\b(nuoc|canh|nau|vien|bot|sot|ca|fish|hai san)\b", remainder)
    if medical or prepared:
        view = "unavailable"
    return FoodLookup(keys, nutrients, view)
