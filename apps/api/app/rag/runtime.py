import json
import re
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from time import perf_counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.models import RagRelease
from app.products.evidence import product_answer
from app.products.scoring import DISCLAIMER
from app.rag.chunking import CHUNK_FORMAT, chunk_document
from app.rag.contracts import IndexedChunk, RetrievalHit, SourceDocument
from app.rag.embeddings import EmbeddingProvider, create_embedding_provider
from app.rag.experiment import RetrievalExperiment
from app.rag.food_lookup import food_lookup
from app.rag.food_tables import BASES, TABLES, UNITS, table_answer, vegetable_reading
from app.rag.pipeline import current_knowledge, source_rejection
from app.rag.retrieval import HybridRetriever
from app.rag.service import (
    classify_route,
    is_independent_definition,
    is_nutrition_question,
    is_unrelated_homonym,
    needs_explanation,
    refers_to_label,
    split_explanation,
)
from app.rag.text import fold_vietnamese, question_key
from app.schemas.products import ProductOut
from app.schemas.rag import ChatResponse, Citation, CitationPassage, NutritionReading


@dataclass(frozen=True)
class RetrievalContext:
    hits: list[RetrievalHit]
    strategy: str
    release_id: str | None
    release_version: str | None
    retrieval_ms: float
    trace: dict


# Explicit topic questions need an eligible document about that topic.
# Do not let a match on "nhãn", "ăn" or "sức khỏe" stand in for it.
_TOPICS = (
    (r"nutri ?score", "nutriscore"),
    (r"di ung|allergens?", "allergens"),
    (r"ca phe|caffeine|cafe|coffee", "coffee"),
    (r"vegan|vegetarian", "vegan"),
    (r"yen mach qua dem|overnight oatmeal", "overnight oatmeal"),
    (r"yogurt|sua chua|yen mach", "breakfast"),
    (r"ca hoi|hai san|do bien|an ca|omega 3|fish", "fish"),
    (r"trung|eggs?", "eggs"),
    (r"han dung|het han|bao quan|expiry", "storage"),
)


def topic_scope(question: str) -> str | None:
    plain = question_key(question)
    for pattern, topic in _TOPICS:
        if re.search(r"\b(?:" + pattern + r")\b", plain):
            return topic
    if re.search(r"\b(natri|sodium)\b", plain) and re.search(r"\b(muoi|salt)\b", plain):
        return "sodium"
    if re.search(r"\b(so sanh nhan|doc (?:bang |nhan )?dinh duong|cung mau so|cung khoi luong|quang cao)\b", plain):
        return "label"
    if re.search(r"\b(duong cao|xem duong tren nhan)\b", plain) and "tre" not in plain.split():
        return "sugar"
    return None


async def retrieve(
    session: AsyncSession,
    question: str,
    limit: int = 5,
    *,
    release_id: str | None = None,
) -> RetrievalContext:
    started = perf_counter()
    settings = get_settings()
    if release_id:
        release = await session.get(RagRelease, release_id)
        if release is None:
            raise ValueError("Knowledge release not found.")
        release_version = release.version
        sources = []
    else:
        release_id, release_version, sources = await current_knowledge(session, food_lookup(question).keys)
    if release_id:
        experiment = RetrievalExperiment(settings, _embedding_provider())
        try:
            result = await experiment.run(session, release_id, question, limit)
        except ValueError:
            return RetrievalContext(
                [], "release_model_mismatch", release_id, release_version,
                round((perf_counter() - started) * 1000, 2), {"error": "embedding_model_mismatch"},
            )
        strategy = f"hybrid_release:{experiment.store.backend_name}"
        hits = result.hits
        trace = result.trace
    else:
        retriever, corpus_version = snapshot_retriever(sources)
        hits = retriever.search(question, limit=max(limit * 3, 10))
        strategy = "hybrid_snapshot"
        trace = {
            "candidate_count": len(retriever.chunks), "returned_count": len(hits), "corpus_version": corpus_version,
        }
    trace["candidate_sources"] = list(dict.fromkeys(h.chunk.source_filename for h in hits))[:10]
    # Feature hashing adds recall but lexical evidence remains the safety gate.
    hits = [hit for hit in hits if hit.lexical_score > 0]
    if hits and not food_lookup(question).keys and (topic := topic_scope(question)):
        hits = [h for h in hits if topic in h.chunk.metadata.get("domains", ())]
        if topic == "sodium":
            hits = [h for h in hits if "hypertension" not in h.chunk.metadata.get("domains", ())]
        if topic == "sugar":
            hits = [h for h in hits if "nhan" in question_key(h.chunk.source_title).split()]
        trace["topic"] = topic
    if hits and not food_lookup(question).keys:
        relative_floor = hits[0].fused_score * 0.72
        hits = [hit for hit in hits if hit.fused_score >= relative_floor]
    return RetrievalContext(
        hits=hits[:limit],
        strategy=strategy,
        release_id=release_id,
        release_version=release_version,
        retrieval_ms=round((perf_counter() - started) * 1000, 2),
        trace={**trace, "ranked_sources": [hit.chunk.source_filename for hit in hits[:limit]]},
    )


_FOOD_NAMES = {s.metadata["food_key"]: s.metadata["food_name"] for s in TABLES if s.metadata["basis"] == "100g"}
_TERMS = {key: unit.partition(" ")[2] or "kcal" for key, unit in UNITS.items()}
_TERMS["sugar"] = "đường"


def follow_up_query(question: str, food_key: str, nutrients: list[str]) -> str | None:
    # A mass-only follow-up can reuse a food ID and nutrient selection. Never accept
    # prior values, source text or purported nutritional values from client state.
    match = re.fullmatch(r"(?:con |the |vay )?(\d+(?:[.,]\d+)?\s*(?:kg|g|gr|gam|grams?))"
                         r"(?: thi sao| thi the nao)?[?.! ]*", fold_vietnamese(question.strip()))
    if not match or food_key not in _FOOD_NAMES or not set(nutrients) <= _TERMS.keys():
        return None
    terms = " và ".join(_TERMS[k] for k in nutrients)
    expanded = f"{match[1]} {_FOOD_NAMES[food_key]} {terms}".strip()
    lookup = food_lookup(expanded)
    if lookup.keys == {food_key} and lookup.nutrients == set(nutrients):
        return expanded
    return None


async def answer_with_retrieval(
    session: AsyncSession, question: str, barcode: str | None = None, *,
    release_id: str | None = None, product: ProductOut | None = None,
) -> ChatResponse:
    route = classify_route(question, barcode)
    if route == "rag" and barcode:
        return await _knowledge_answer(session, question, route, release_id=release_id)
    matching_product = product is not None and (not barcode or product.barcode == barcode)
    if not matching_product and not (barcode or refers_to_label(question)):
        return await _knowledge_answer(session, question, route, release_id=release_id)
    if matching_product:
        reading = NutritionReading()
        label, incomplete = product_answer(question, product, reading)
        evidence = {
            "barcode": product.barcode, "version": product.version_id, "source": product.source,
            "verified_at": product.verified_at, "stale": product.stale,
        }
        label_answer = _direct_answer(route, label, "product_label", abstained=incomplete, evidence=evidence)
        if reading.items or reading.allergens:
            label_answer.nutrition = reading
            if incomplete and (reading.items or (reading.allergens and (
                reading.allergens.present or reading.allergens.possible
            ))):
                label_answer.partial = True
    else:
        label = ("Chưa tìm được nhãn ứng với mã vạch này. Kiểm tra lại dãy số hoặc quét lại bao bì." if barcode
                 else "Bạn hãy quét mã vạch hoặc nhập dãy số trên bao bì để tra đúng sản phẩm.")
        label_answer = _direct_answer(route, label, "missing_label")

    _, explanation = split_explanation(question)
    require_heading = False
    if label_answer.abstained:
        # A standalone definition can be supported without the product.
        # A question about suitability or an unverified amount cannot.
        if not is_independent_definition(explanation):
            if not re.match(r"^(vi sao|tai sao) (can|nen) ", question_key(explanation)):
                return label_answer
            require_heading = True
    elif not needs_explanation(question):
        return label_answer

    answer = await _knowledge_answer(
        session, explanation or question, route, release_id=release_id, require_heading=require_heading,
    )
    if answer.citations:
        answer.explanation = answer.answer
        answer.answer = label + "\n\nThông tin chung: " + answer.answer
    else:
        answer.explanation = "Chưa có nguồn còn hiệu lực cho phần giải thích."
        answer.answer = label + " " + answer.explanation
    answer.nutrition = label_answer.nutrition
    answer.partial = label_answer.abstained != answer.abstained
    answer.abstained = label_answer.abstained and answer.abstained
    answer.product_evidence = label_answer.product_evidence
    return answer


def _direct_answer(
    route: str, message: str, strategy: str, *, abstained: bool = True, evidence: dict | None = None,
) -> ChatResponse:
    return ChatResponse(
        route=route, answer=message, citations=[], abstained=abstained, disclaimer=DISCLAIMER,
        product_evidence=evidence, retrieval_strategy=strategy, retrieval_ms=0.0,
        retrieval_trace={"ranked_sources": [], "candidate_count": 0},
    )


async def _knowledge_answer(
    session: AsyncSession, question: str, route: str, *, release_id: str | None, require_heading: bool = False,
) -> ChatResponse:
    if re.fullmatch(r"(?:con |the |vay )?\d+(?:[.,]\d+)?\s*(?:kg|g|gr|gam|grams?)(?: thi sao| thi the nao)?[?.! ]*",
                    fold_vietnamese(question.strip())):
        return _direct_answer(route, "Bạn muốn tính lượng này cho món nào?", "clarify_food")
    if is_unrelated_homonym(question):
        return _direct_answer(route, "Mình chưa có đủ nguồn đáng tin trong kho kiến thức để trả lời chắc chắn.",
                              "outside_knowledge")
    context = await retrieve(session, question, limit=6, release_id=release_id)
    hits = context.hits
    key = question_key(question)
    exact = [hit for hit in hits if key and any(question_key(h) == key for h in hit.chunk.heading_path)]
    lookup = food_lookup(question)
    if lookup.keys and not lookup.keys.issubset({hit.chunk.metadata.get("food_key") for hit in hits}):
        hits = []
    elif require_heading or (exact and not lookup.keys):
        hits = exact
    elif not is_nutrition_question(question):
        # The editorial domains of a currently eligible source can introduce a
        # new topic without broadening the router to generic words from its body.
        plain = f" {key} "
        hits = [hit for hit in hits if any(
            f" {question_key(domain)} " in plain for domain in hit.chunk.metadata.get("domains", [])
            if isinstance(domain, str) and domain.strip()
        )]
    if not hits:
        message = "Mình chưa có đủ nguồn đáng tin trong kho kiến thức để trả lời chắc chắn."
        if lookup.keys:
            message = ("Mình chưa có số liệu cho đúng thực phẩm và dạng chế biến bạn hỏi."
                       if lookup.nutrients else "Mình chưa có dữ liệu phù hợp để kết luận về món hoặc thực phẩm này.")
        context.trace["reason"] = (
            "ambiguous_food" if lookup.view == "ambiguous" else
            "unsupported_input" if lookup.view == "unavailable" else
            "missing_food_evidence" if lookup.keys else "missing_topic_evidence"
        )
        if "unknown_dish" in lookup.keys:
            message = "Mình chưa có mẫu đáng tin cho món này. Bạn có thể hỏi riêng từng thành phần theo gam."
        if lookup.keys.intersection(BASES):
            if re.search(r"\b(chua benh|dieu tri|benh|thuoc|di ung|lieu dung)\b", key):
                message = ("Bảng thành phần chỉ cho biết lượng chất dinh dưỡng trong món ăn. "
                           "Hãy hỏi bác sĩ hoặc chuyên gia dinh dưỡng về trường hợp của bạn.")
            elif lookup.view == "ambiguous":
                message = "Bạn muốn hỏi thịt bò khô hay món bò kho? Hãy ghi rõ tên có dấu và lượng ăn."
            elif "sugar" in lookup.nutrients and lookup.view == "composition":
                message = ("Chưa có số liệu đường tổng số cho món này. Lượng carbohydrate bao gồm nhiều thành "
                           "phần nên không thể dùng thay cho lượng đường. Nếu có bao bì, hãy xem dòng Đường tổng số.")
            elif re.search(r"\b(mot|1) (qua|trai|cu|mieng)\b", key):
                message = ("Mỗi quả, củ hoặc miếng có thể nặng khác nhau. "
                           "Bạn hãy cân phần ăn được rồi hỏi lại với số gam và tên thực phẩm.")
            elif lookup.grams and all(BASES.get(k) == "portion" for k in lookup.keys):
                message = ("Bảng chỉ ghi theo phần mẫu và không cho biết phần đó nặng bao nhiêu gam. "
                           "Bạn có thể hỏi lại tên món để xem số liệu của một phần.")
            elif lookup.view == "unavailable":
                message = ("Chưa có số liệu khớp với cách chế biến hoặc lượng bạn hỏi. "
                           "Hãy ghi riêng từng món và cách nấu, kèm khối lượng phần ăn được nếu biết.")
            else:
                message = ("Chưa có số liệu cho chỉ tiêu bạn hỏi ở món này. "
                           "Bạn có thể nhập tên món để xem những chỉ tiêu đã có.")
        return ChatResponse(
            route=route,
            answer=message,
            citations=[],
            abstained=True,
            disclaimer=DISCLAIMER,
            retrieval_strategy=context.strategy,
            release_version=context.release_version,
            retrieval_ms=context.retrieval_ms,
            retrieval_trace=context.trace,
        )
    citations = _answer_citations(_select_answer_context(hits), question)
    if not citations:
        return ChatResponse(
            route=route, answer="Mình chưa tìm được đoạn tài liệu đủ rõ để trả lời câu này.",
            citations=[], abstained=True, disclaimer=DISCLAIMER, retrieval_strategy=context.strategy,
            release_version=context.release_version, retrieval_ms=context.retrieval_ms, retrieval_trace=context.trace,
        )
    answer = "\n\n".join(
        f"{' '.join(p.snippet for p in entry.passages)} [{i}]" for i, entry in enumerate(citations, 1)
    )
    reading = None
    follow_up = None
    partial = False
    if lookup.keys.intersection(BASES):
        result = table_answer(hits, citations, lookup.nutrients, lookup.grams, lookup.weights, lookup.total)
        if not result or {h.chunk.metadata.get("food_key") for h in hits
                          if h.chunk.source_filename in {c.source for c in citations}} != lookup.keys:
            return _direct_answer(route, "Chưa đối chiếu được số liệu với nguồn của món này.", "unverified_food")
        answer, reading = result
        if len(citations) == 1:
            meta = hits[0].chunk.metadata
            partial = bool(lookup.nutrients.difference(meta["values"]))
            if meta.get("basis") == "100g" and meta.get("food_key") in _FOOD_NAMES:
                follow_up = {"food_key": meta["food_key"], "nutrients": sorted(lookup.nutrients)}
    elif lookup.keys and lookup.view in (None, "composition"):
        reading = vegetable_reading(hits, citations, lookup.nutrients)
    return ChatResponse(
        route=route,
        answer=answer,
        nutrition=reading,
        follow_up=follow_up,
        partial=partial,
        citations=citations,
        abstained=False,
        disclaimer=DISCLAIMER,
        retrieval_strategy=context.strategy,
        release_version=context.release_version,
        retrieval_ms=context.retrieval_ms,
        retrieval_trace=context.trace,
    )


def snapshot_retriever(sources: list[SourceDocument]) -> tuple[HybridRetriever, str]:
    # Filter on every request, before accessing the immutable index. A withdrawn
    # or expired source must disappear even when a previous request warmed it.
    material = json.dumps(
        [(s.filename, s.title, s.body, s.metadata) for s in sorted(sources, key=lambda x: x.filename)
         if source_rejection(s) is None], ensure_ascii=False, sort_keys=True,
    )
    settings = get_settings()
    return _snapshot_index(
        material, _embedding_provider(), settings.rag_chunk_size_tokens, settings.rag_chunk_overlap_tokens,
        settings.rag_rrf_k, settings.rag_lexical_weight, settings.rag_semantic_weight,
    )


@lru_cache(maxsize=16)
def _snapshot_index(
    material: str, embedder: EmbeddingProvider, size: int, overlap: int,
    rrf_k: int, lexical_weight: float, semantic_weight: float,
) -> tuple[HybridRetriever, str]:
    drafts = [
        draft
        for filename, title, body, metadata in json.loads(material)
        for draft in chunk_document(SourceDocument(filename, title, body, metadata), size, overlap)
    ]
    embeddings = embedder.embed([draft.content for draft in drafts]) if drafts else []
    schema = json.dumps([CHUNK_FORMAT, size, overlap, embedder.model_name]).encode()
    version = sha256(schema + b"\n" + material.encode()).hexdigest()[:20]
    chunks = [
        IndexedChunk(
            id=f"snapshot:{version}:{draft.source_filename}:{draft.chunk_index}",
            source_filename=draft.source_filename, source_title=draft.source_title, source_url=draft.source_url,
            content=draft.content, heading_path=draft.heading_path, metadata=draft.metadata,
            embedding=tuple(vector), embedding_model=embedder.model_name,
        )
        for draft, vector in zip(drafts, embeddings, strict=True)
    ]
    return HybridRetriever(chunks, embedder, rrf_k=rrf_k, lexical_weight=lexical_weight,
                           semantic_weight=semantic_weight), version


def _embedding_provider():
    settings = get_settings()
    return create_embedding_provider(
        provider=settings.rag_embedding_provider,
        dimensions=settings.rag_embedding_dimensions,
        sentence_transformer_model=settings.rag_sentence_transformer_model,
    )


def _citation(hit: RetrievalHit, snippet: str) -> Citation:
    return Citation(
        source=hit.chunk.source_filename,
        title=hit.chunk.source_title,
        source_url=hit.chunk.source_url,
        snippet=snippet,
        chunk_id=hit.chunk.id,
        heading_path=list(hit.chunk.heading_path),
        lexical_score=round(hit.lexical_score, 6),
        semantic_score=round(hit.semantic_score, 6),
        fused_score=round(hit.fused_score, 8),
    )


def _select_answer_context(hits: list[RetrievalHit], primary_limit: int = 3, max_chunks: int = 4) -> list[RetrievalHit]:
    selected = hits[:primary_limit]
    seen = {hit.chunk.id for hit in selected}
    primary_sources = {hit.chunk.source_filename for hit in selected}
    for hit in hits[primary_limit:]:
        if len(selected) >= max_chunks:
            break
        if hit.chunk.id in seen:
            continue
        if hit.chunk.source_filename in primary_sources:
            selected.append(hit)
            seen.add(hit.chunk.id)
    return selected


def _content_phrases(text: str) -> set[tuple[str, str]]:
    words = question_key(text).split()
    stop = {"la", "gi", "va", "co", "cua", "cho", "duoc", "nhu", "the", "nao", "khong", "nay", "toi",
            "tren", "trong", "bao", "nhieu", "quan", "lien", "voi", "can", "sao", "den", "mot"}
    return {(a, b) for a, b in zip(words, words[1:], strict=False) if a not in stop and b not in stop}


def _answer_citations(hits: list[RetrievalHit], question: str) -> list[Citation]:
    # Preserve complementary passages, including any qualification in the same
    # sentence. Each fragment retains its exact supporting chunk.
    citations: dict[str, Citation] = {}
    query_phrases = _content_phrases(question)
    seen: set[str] = set()
    paragraphs = []
    for hit in hits:
        spans = hit.chunk.metadata.get("sentence_word_spans")
        if spans is None:
            # Previously published releases do not have source offsets.
            sentences = re.split(r"(?<=[.!?])\s+", hit.chunk.content.strip())
            included = [s for s in sentences if s[:1].isupper() and s.endswith((".", "!", "?"))][:3]
        else:
            words = hit.chunk.content.split()
            included = [" ".join(words[start:end]) for start, end in spans]
        # Bring a requested subtopic to the front. Keep its entire paragraph
        # together so a qualification in the next sentence stays visible.
        specific = query_phrases - _content_phrases(hit.chunk.source_title)
        matches = len(specific & _content_phrases(" ".join(included)))
        paragraphs.append((hit, included, matches))
    # Keep retrieval order between sources; reorder evidence only within a source.
    source_order = {source: i for i, source in enumerate(dict.fromkeys(h.chunk.source_filename for h in hits))}
    paragraphs.sort(key=lambda item: (source_order[item[0].chunk.source_filename], -item[2]))
    for hit, included, _ in paragraphs:
        source = hit.chunk.source_filename
        for sentence in included:
            normalized = " ".join(sentence.casefold().split())
            if normalized in seen:
                continue
            seen.add(normalized)
            if source not in citations:
                citations[source] = _citation(hit, sentence)
            citation = citations[source]
            citation.passages.append(CitationPassage(chunk_id=hit.chunk.id, snippet=sentence))
    for citation in citations.values():
        citation.snippet = " … ".join(p.snippet for p in citation.passages)
    return list(citations.values())
