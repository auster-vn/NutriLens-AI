import re
import unicodedata

TOKEN_PATTERN = re.compile(r"[\wÀ-ỹ]+", re.UNICODE)
RANK_STOP_WORDS = {
    "trên",
    "tren",
    "nghĩa",
    "nghia",
    "trong",
    "sản",
    "san",
    "phẩm",
    "pham",
    "what",
    "does",
    "mean",
    "tôi",
    "toi",
    "này",
    "nay",
    "dùng",
    "dung",
    "được",
    "duoc",
    "không",
    "khong",
    "một",
    "mot",
    "nếu",
    "neu",
    "nên",
    "nen",
    "cần",
    "can",
}
TOKEN_ALIASES = {
    "đường": {"sugar", "sugars"},
    "duong": {"sugar", "sugars"},
    "muối": {"salt", "sodium"},
    "muoi": {"salt", "sodium"},
    "xơ": {"fiber"},
    "xo": {"fiber"},
    "cá": {"fish"},
    "ca": {"fish"},
    "béo": {"fat"},
    "beo": {"fat"},
    "dị": {"allergen", "allergy"},
    "ứng": {"allergen", "allergy"},
    "ung": {"allergen", "allergy"},
    "sữa": {"milk", "dairy"},
    "sua": {"milk", "dairy"},
    "hạn": {"expiry"},
    "han": {"expiry"},
}

PHRASE_ALIASES = {
    "bao quan": "storage",
    "chat xo": "fiber",
    "chat dam": "protein",
    "di ung": "allergen",
    "khau phan": "serving",
    "yen mach": "oats",
    "ca phe": "coffee",
}

LEXICAL_STOP_WORDS = {
    "như", "thế", "nào", "mấy", "bao", "nhiêu", "cho", "mình", "nhung",
    "nhãn", "nhan", "có", "cua", "của", "nhieu", "the", "nao", "nhu",
}

LEXICAL_ALIASES = {
    "nhan dinh duong": "label",
    "bang nhan": "label",
    "mau so": "serving",
    "sua chua": "yogurt",
    "ngu coc nguyen hat": "fiber",
    "phu gia": "additives",
    "duong bo sung": "addedsugars",
    "duong them": "addedsugars",
    "duong duoc them": "addedsugars",
    "added sugar": "addedsugars",
    "added sugars": "addedsugars",
    "bao hoa": "saturated",
    "do bien": "seafood",
    "hai san": "seafood",
    "trung luoc": "egg",
    "trung chien": "egg",
    "trung ga": "egg",
    "cung khoi luong": "label",
    "bang dinh duong": "label",
    "dam": "protein",
    "natri": "sodium",
}


def fold_vietnamese(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def question_key(text: str) -> str:
    return " ".join(TOKEN_PATTERN.findall(fold_vietnamese(text)))


def tokenize(text: str, *, remove_stop_words: bool = False, expand_aliases: bool = False) -> list[str]:
    tokens = [
        token.lower()
        for token in TOKEN_PATTERN.findall(text)
        if len(token) >= 3 or token.lower() in TOKEN_ALIASES
    ]
    if remove_stop_words:
        tokens = [token for token in tokens if token not in RANK_STOP_WORDS]
    if expand_aliases:
        expanded = list(tokens)
        for token in tokens:
            expanded.extend(sorted(TOKEN_ALIASES.get(token, set())))
        plain = " " + " ".join(TOKEN_PATTERN.findall(fold_vietnamese(text))) + " "
        expanded.extend(alias for phrase, alias in PHRASE_ALIASES.items() if f" {phrase} " in plain)
        tokens = expanded
    return tokens


def lexical_tokens(text: str, *, remove_stop_words: bool = False, expand_aliases: bool = False) -> list[str]:
    """Lexical changes must not change vectors stored under an existing model ID."""
    tokens = tokenize(text, remove_stop_words=remove_stop_words)
    if remove_stop_words:
        tokens = [t for t in tokens if t not in LEXICAL_STOP_WORDS]
    if not expand_aliases:
        return tokens
    words = TOKEN_PATTERN.findall(text.lower())
    plain = [fold_vietnamese(word) for word in words]
    expanded = list(tokens)
    for i, word in enumerate(words):
        # Unsigned "dinh duong" means nutrition. Only standalone duong denotes
        # sugar. Similarly ca in ca phe denotes coffee rather than fish.
        if plain[i] == "duong" and i > 0 and plain[i - 1] == "dinh":
            continue
        if plain[i] == "ca" and (
            (i + 1 < len(plain) and plain[i + 1] in {"phe", "chua", "rot", "tim"})
            or (i > 0 and plain[i - 1] in {"diep", "dap", "giap"})
        ):
            continue
        expanded.extend(sorted(TOKEN_ALIASES.get(word, ())))
    phrase_text = " " + " ".join(plain) + " "
    for phrases in (PHRASE_ALIASES, LEXICAL_ALIASES):
        expanded.extend(alias for phrase, alias in phrases.items() if f" {phrase} " in phrase_text)
    return expanded
