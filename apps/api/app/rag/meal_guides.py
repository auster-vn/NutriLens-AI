"""Route general dietary questions to focused, separately versioned passages."""

import re

_TOPICS = {
    "plate": r"(bua (an|com)|dia thuc an|khau phan|bua trua|bua toi) (can doi|can bang|lanh manh|du chat)"
             r"|an gi (cho |de )?du chat|chia dia thuc an|phoi hop mon an|bua (trua|toi) nen an gi",
    "breakfast": r"(bua )?sang (nen an gi|an gi|can doi|du chat|lanh manh)|goi y bua sang",
    "b12": r"(an chay|thuan chay|vegan).*b12|b12.*(chay|vegan)|nguon vitamin b12",
    "iron": r"hap thu sat|sat thuc vat|sat va vitamin c|vitamin c va sat",
    "calcium": r"(canxi|can xi) (ngoai sua|khong can sua)|khong (uong|dung) sua.*canxi",
    "produce": r"(bao nhieu (gam |g )?(rau|chat xo)|luong rau qua).*ngay"
               r"|(ngay|nguoi lon|truong thanh).*bao nhieu (gam |g )?(rau|chat xo)",
    "salt": r"giam (an man|muoi|natri)|an nhat|bot man|(bao nhieu|gioi han) (gam |g |mg )?(muoi|natri).*ngay"
            r"|ngay.*bao nhieu (gam |g |mg )?(muoi|natri)",
    "sugars": r"duong tu do|nuoc ep (trai cay|hoa qua) (co |khong them )?duong",
    "fat": r"chat beo (tot|lanh manh|khong bao hoa)|chon dau an|giam (chat beo|dau mo)",
    "protein": r"(nguon )?(dam|protein) thuc vat|an chay.*(du dam|du protein|lay dam)",
}
_SOURCES = {
    "iron": "sat", "calcium": "can ?xi", "vitd": "vitamin d", "fiber": "(chat )?xo",
    "protein": "(chat )?dam|protein", "b12": "vitamin b12",
}


def guide_key(plain: str) -> str | None:
    if re.search(r"\b(benh|thuoc|lieu|chua benh|tieu duong|suy than|cao huyet ap|di ung|tre|be|"
                 r"mang thai|bau|tuoi|cho con bu|san pham|nhan|barcode|tang can|giam can|\d+)\b", plain):
        return None
    for key, pattern in _TOPICS.items():
        if re.search(r"\b(?:" + pattern + r")\b", plain):
            return "guide_" + key
    for key, nutrient in _SOURCES.items():
        if re.search(r"\b(?:giau|nhieu|nguon|bo sung|cung cap) (?:" + nutrient + r")\b"
                     r"|\b(?:" + nutrient + r") (?:co (?:nhieu )?(?:trong|o)|tu dau)\b", plain):
            return "guide_" + key
    return None
