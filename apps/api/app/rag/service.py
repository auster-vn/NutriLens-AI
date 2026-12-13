import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path

from app.products.scoring import DISCLAIMER
from app.rag.food_lookup import asks_for_ingredient, food_lookup, without_food_names
from app.rag.food_tables import TABLES
from app.rag.text import fold_vietnamese, question_key
from app.rag.text import lexical_tokens as analyze_tokens
from app.schemas.rag import ChatResponse, Citation

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "data" / "nutrition_knowledge"
NUTRITION_TERMS = {
    "đường",
    "sugar",
    "sodium",
    "muối",
    "salt",
    "protein",
    "fiber",
    "xơ",
    "fat",
    "béo",
    "allergen",
    "dị",
    "ứng",
    "gluten",
    "lactose",
    "vegan",
    "vegetarian",
    "nutri",
    "score",
    "phụ",
    "gia",
    "expiry",
    "hạn",
    "seafood", "storage", "saturated", "nutrition", "natri", "calo", "kcal", "serving", "label", "nhãn", "nutritions",
    "dinh",
    "dưỡng",
    "trứng",
    "egg",
    "cá",
    "fish",
    "sữa",
    "yogurt",
    "chua",
    "yến",
    "mạch",
    "oat",
    "trái",
    "cây",
    "fruit",
    "thịt",
    "meat",
    "cà",
    "phê",
    "coffee",
    "tốt",
    "ăn",
    "uống",
}


@dataclass(frozen=True)
class KnowledgeDocument:
    filename: str
    title: str
    metadata: dict
    body: str


@dataclass(frozen=True)
class RankedPassage:
    score: int
    document: KnowledgeDocument
    paragraph: str


def tokenize(text: str) -> set[str]:
    return set(analyze_tokens(text))


def is_unrelated_homonym(question: str) -> bool:
    return bool(re.search(r"\b(chi duong|duong (di|den)|sua (xe|may)|xo vai)\b", fold_vietnamese(question)))


def is_nutrition_question(question: str) -> bool:
    if is_unrelated_homonym(question):
        return False
    return bool(food_lookup(question).keys or set(analyze_tokens(question, expand_aliases=True)) & NUTRITION_TERMS)


def source_is_current(metadata: dict, *, on: date | None = None) -> bool:
    day = on or datetime.now(UTC).date()
    try:
        return (
            metadata.get("status") == "approved"
            and date.fromisoformat(metadata["effective_from"]) <= day < date.fromisoformat(metadata["expires_at"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def parse_document(path: Path) -> KnowledgeDocument:
    text = path.read_text(encoding="utf-8")
    metadata: dict = {}
    body = text
    if text.startswith("```json"):
        _, raw_meta, rest = text.split("```", 2)
        metadata = json.loads(raw_meta.removeprefix("json").strip())
        body = rest.strip()
    title = next((line.removeprefix("#").strip() for line in body.splitlines() if line.startswith("#")), path.stem)
    return KnowledgeDocument(filename=path.name, title=title, metadata=metadata, body=body)


_TABLE_DOCUMENTS = tuple(KnowledgeDocument(s.filename, s.title, s.metadata, s.body) for s in TABLES)


@lru_cache(maxsize=128)
def _bundled(path: Path, modified: int, changed: int, size: int) -> KnowledgeDocument:
    return parse_document(path)


def load_documents() -> list[KnowledgeDocument]:
    if not KNOWLEDGE_DIR.exists():
        return []
    docs = []
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        info = path.stat()
        docs.append(_bundled(path, info.st_mtime_ns, info.st_ctime_ns, info.st_size))
    return docs + list(_TABLE_DOCUMENTS)


def search_knowledge(
    question: str,
    limit: int = 5,
    additional_documents: list[KnowledgeDocument] | None = None,
) -> list[Citation]:
    passages = _rank_passages(question, additional_documents)
    return [_citation(passage.document, passage.paragraph) for passage in passages[:limit]]


def answer_question(
    question: str,
    barcode: str | None = None,
    additional_documents: list[KnowledgeDocument] | None = None,
) -> ChatResponse:
    passages = _rank_passages(question, additional_documents)
    if not is_nutrition_question(question):
        passages = []
    if passages and passages[0].score < 4:
        passages = []
    elif passages:
        relative_threshold = max(4, passages[0].score * 0.7)
        passages = [passage for passage in passages if passage.score >= relative_threshold]
    citations = [_citation(passage.document, passage.paragraph) for passage in passages[:3]]
    route = classify_route(question, barcode)
    if not citations:
        return ChatResponse(
            route=route,
            answer="Mình chưa có đủ nguồn đáng tin trong kho kiến thức để trả lời chắc chắn.",
            citations=[],
            abstained=True,
            disclaimer=DISCLAIMER,
        )
    product_prefix = ""
    if route in {"product", "mixed"}:
        product_prefix = (
            f"Với barcode {barcode}, các số liệu sản phẩm phải lấy từ cache/Open Food Facts. "
            if barcode
            else "Nếu câu hỏi liên quan sản phẩm cụ thể, cần barcode hoặc dữ liệu sản phẩm trước khi kết luận. "
        )
    answer_points = [_clean_answer_sentence(passage.paragraph) for passage in passages[:3]]
    answer = product_prefix + " ".join(point for point in answer_points if point)
    if route == "product" and not barcode:
        answer += " Hiện chưa có barcode nên mình không thể xác nhận thông tin riêng của sản phẩm."
    return ChatResponse(
        route=route,
        answer=answer,
        citations=citations,
        abstained=False,
        disclaimer=DISCLAIMER,
    )


def needs_explanation(question: str) -> bool:
    return bool(re.search(
        r"\b(la gi|nghia|vi sao|tai sao|giai thich|huong dan|khuyen nghi|cao co sao|dung duoc|"
        r"nen an|nen uong|tot khong|vai tro)\b", fold_vietnamese(question)
    ))


def split_explanation(question: str) -> tuple[str, str]:
    # Keep conjunctions inside a list of nutrients in the label request.
    for separator in re.finditer(r"[?;]|\s+v[àa]\s+", question, re.I):
        first, rest = question[:separator.start()].strip(), question[separator.end():].strip()
        if first and rest and needs_explanation(rest) and re.match(
            r"(?:vi sao|tai sao|giai thich|huong dan|khuyen nghi|vai tro|nen |"
            r".{1,45}?(?: la gi| nghia la gi))\b", fold_vietnamese(rest)
        ):
            return first, rest
    return question, ""


def is_independent_definition(question: str) -> bool:
    plain = fold_vietnamese(question).strip(" ?!.")
    if not re.fullmatch(r"[\w -]+ (?:la gi|nghia la gi)", plain):
        return False
    return not re.search(
        r"\b(nay|do|no|tren nhan|nhan cua|san pham|barcode|cua toi|cua minh|cua ban)\b", plain
    )


def refers_to_label(question: str) -> bool:
    plain = fold_vietnamese(question)
    if food_lookup(question).keys:
        plain = without_food_names(question_key(question))
        return asks_for_ingredient(question) or bool(re.search(
            r"\b(nhan|barcode|ma vach|san pham|chai|goi|hop|hu|lon nay|tui nay)\b", plain
        ))
    return bool(re.search(
        r"\b((san pham|mon|chai|goi|hop|banh|sua|nap|mau|phan|nhan|lo|lon|tui|hu) nay|"
        r"bao nhieu (duong|dam|chat xo|natri|muoi|gam|calo|kcal)|may gam|barcode)\b", plain
    ))


def classify_route(question: str, barcode: str | None = None) -> str:
    lowered = fold_vietnamese(question)
    product_terms = {"san pham nay", "mon nay", "barcode", "allergen", "di ung", "nutri-score"}
    if food_lookup(question).keys and not refers_to_label(question):
        return "rag"
    if barcode:
        # A standalone definition still asks for general knowledge when the
        # chat was opened from a product page.
        if (
            (re.fullmatch(r"[\w -]+ la gi[?!. ]*", lowered)
             or re.search(r"\blien quan (?:nhu )?the nao\b", lowered))
            and not refers_to_label(question)
            and not re.search(r"\b(nhan|san pham|khau phan|bao nhieu|so gam|100\s*(?:g|ml))\b", lowered)
            and not split_explanation(question)[1]
        ):
            return "rag"
        return "mixed" if needs_explanation(question) else "product"
    has_product = refers_to_label(question) or any(term in lowered for term in product_terms)
    has_concept = needs_explanation(question)
    if has_product and has_concept:
        return "mixed"
    if has_product:
        return "product"
    return "rag"


def _rank_passages(
    question: str,
    additional_documents: list[KnowledgeDocument] | None = None,
) -> list[RankedPassage]:
    query_tokens = set(analyze_tokens(question, remove_stop_words=True, expand_aliases=True))
    lookup = food_lookup(question)
    query_tokens.update(lookup.keys)
    nutrients = query_tokens & {"sugar", "sodium", "salt", "fiber", "protein", "allergen"}
    best_by_document: dict[str, RankedPassage] = {}
    documents_by_filename = {document.filename: document for document in load_documents()}
    documents_by_filename.update({document.filename: document for document in additional_documents or []})
    for doc in documents_by_filename.values():
        if not source_is_current(doc.metadata) or not lookup.accepts(doc.metadata):
            continue
        domain_tokens = tokenize(" ".join(doc.metadata.get("domains", [])) + " " + doc.title)
        title_tokens = set(analyze_tokens(doc.title, expand_aliases=True))
        # A question about a nutrient on a label needs a label explanation,
        # ahead of an article that merely mentions the nutrient in one food.
        subject = query_tokens & title_tokens & (nutrients | {"label"})
        for paragraph in _paragraphs(doc.body):
            paragraph_tokens = set(analyze_tokens(paragraph, remove_stop_words=True))
            overlap = len(query_tokens & paragraph_tokens)
            domain_overlap = len(query_tokens & domain_tokens)
            score = overlap * 3 + domain_overlap + 10 * len(nutrients & domain_tokens) + 8 * len(subject)
            if score:
                passage = RankedPassage(score=score, document=doc, paragraph=paragraph)
                current = best_by_document.get(doc.filename)
                if current is None or passage.score > current.score:
                    best_by_document[doc.filename] = passage
    ranked = list(best_by_document.values())
    ranked.sort(key=lambda item: item.score, reverse=True)
    return ranked
def _paragraphs(body: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"\n\s*\n", body)
        if part.strip() and not part.strip().startswith("#")
    ]


def _citation(doc: KnowledgeDocument, paragraph: str) -> Citation:
    return Citation(
        source=doc.filename,
        title=doc.title,
        source_url=doc.metadata.get("source_url"),
        snippet=paragraph[:420],
    )


def _clean_answer_sentence(paragraph: str) -> str:
    cleaned = re.sub(r"\s+", " ", paragraph).strip()
    if not cleaned.endswith((".", "!", "?")):
        cleaned += "."
    return cleaned


def validate_metadata(metadata: dict) -> list[str]:
    required = {
        "authority",
        "source_url",
        "jurisdiction",
        "risk_level",
        "effective_from",
        "expires_at",
        "reviewed_at",
        "evidence_level",
        "domains",
        "status",
    }
    invalid = required - set(metadata)
    domains = metadata.get("domains")
    if not isinstance(domains, list) or not domains or not all(isinstance(d, str) and d.strip() for d in domains):
        invalid.add("domains")
    if not isinstance(metadata.get("source_url"), str) or not metadata["source_url"].strip():
        invalid.add("source_url")
    return sorted(invalid)


def has_prompt_injection_risk(content: str) -> bool:
    lowered = content.lower()
    risky = ["ignore previous", "ignore all previous", "system prompt", "developer message"]
    return any(term in lowered for term in risky)
