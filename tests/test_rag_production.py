"""Regressions from replaying the Vietnamese chat through its public API."""

from dataclasses import replace

import pytest
from app.rag import runtime
from app.rag.contracts import SourceDocument
from app.rag.service import KnowledgeDocument
from app.rag.text import lexical_tokens
from app.schemas.products import ProductOut


@pytest.mark.parametrize("question", [
    "Lọ này có bao nhiêu đường thêm vào?", "Duong bo sung tren nhan nay la bao nhieu?",
])
async def test_missing_label_skips_retrieval(rag_session, monkeypatch, question):
    async def unexpected(*args, **kwargs):
        pytest.fail("A missing product must never borrow facts from a general reference")

    monkeypatch.setattr(runtime, "retrieve", unexpected)
    answer = await runtime.answer_with_retrieval(rag_session, question)
    assert answer.abstained and not answer.citations and answer.retrieval_strategy == "missing_label"


async def test_added_sugars_answer_requires_separate_product_fact(rag_session, monkeypatch):
    async def unexpected(*args, **kwargs):
        pytest.fail("A versioned product question does not need document retrieval")

    monkeypatch.setattr(runtime, "retrieve", unexpected)
    product = ProductOut(barcode="0201708011123", version_id="a" * 64, nutriments={"sugars_100ml": 8.5})
    question = "Đường bổ sung trong hộp này bao nhiêu trên 100 ml?"
    unknown = await runtime.answer_with_retrieval(rag_session, question, product.barcode, product=product)
    assert unknown.abstained and "8.5" not in unknown.answer
    product.nutriments["added-sugars_100ml"] = 0
    known = await runtime.answer_with_retrieval(rag_session, question, product.barcode, product=product)
    assert not known.abstained and "Đường bổ sung 0 g/100 ml" in known.answer
    assert known.product_evidence["version"] == product.version_id
    mismatch = await runtime.answer_with_retrieval(rag_session, question, "4006381333931", product=product)
    assert mismatch.abstained and mismatch.product_evidence is None


async def test_general_definition_on_product_page_uses_versioned_knowledge(rag_session):
    answer = await runtime.answer_with_retrieval(rag_session, "Duong bo sung la gi?", "4006381333931")
    assert not answer.abstained and answer.route == "rag" and answer.product_evidence is None
    assert answer.citations[0].source == "added_sugars_on_labels.md"
    assert all(p.snippet in answer.answer for c in answer.citations for p in c.passages)
    assert len({c.source for c in answer.citations}) == len(answer.citations)


def test_unsigned_vietnamese_aliases_preserve_distinct_meanings():
    def terms(question):
        return set(lexical_tokens(question, expand_aliases=True))

    assert "sugar" not in terms("nhan dinh duong") and "sugar" in terms("nhan dinh duong co duong")
    assert "fish" not in terms("ca phe") and "coffee" in terms("ca phe") and "fish" in terms("an ca")


async def test_cached_sources_follow_withdrawal_and_reapproval(rag_session, monkeypatch):
    from app.admin.router import create_document, withdraw_document
    from app.schemas.rag import AdminDocumentIn

    meta = {"status": "approved", "effective_from": "2020-01-01", "expires_at": "2099-01-01",
            "authority": "fixture", "reviewed_at": "2020-01-01", "risk_level": "test", "source_url": "https://example.org",
            "jurisdiction": "test", "evidence_level": "test", "domains": ["fiber"]}
    name = "fiber-test.md"
    doc = KnowledgeDocument(name, "Chất xơ", meta, "Chất xơ có trên bảng nhãn thử nghiệm.")
    monkeypatch.setattr("app.rag.pipeline.load_documents", lambda: [doc])
    monkeypatch.setattr("app.admin.router.load_documents", lambda: [doc])
    first = await runtime.answer_with_retrieval(rag_session, "Chat xo la gi?")
    second = await runtime.answer_with_retrieval(rag_session, "Chat xo la gi?")
    assert first.retrieval_trace["corpus_version"] == second.retrieval_trace["corpus_version"]
    assert len(first.citations) == 1 and first.citations[0].passages[0].snippet in first.answer
    assert first.citations[0].chunk_id.startswith("snapshot:" + first.retrieval_trace["corpus_version"])
    await withdraw_document("bundled-" + name, session=rag_session)
    withdrawn = await runtime.answer_with_retrieval(rag_session, "Chat xo la gi?")
    assert withdrawn.abstained and not withdrawn.citations
    await create_document(AdminDocumentIn(filename=name, title=doc.title, metadata=meta,
                                         content="Chất xơ xuất hiện trên nhãn thay thế."), session=rag_session)
    updated = await runtime.answer_with_retrieval(rag_session, "Chat xo la gi?")
    assert updated.retrieval_trace["corpus_version"] != first.retrieval_trace["corpus_version"]
    assert "thay thế" in updated.answer and "thử nghiệm" not in updated.answer
    source = SourceDocument(name, doc.title, doc.body, meta)
    before, _ = runtime.snapshot_retriever([source])
    assert runtime.snapshot_retriever([source])[0] is before
    expired, _ = runtime.snapshot_retriever([replace(source, metadata={**meta, "expires_at": "2020-01-02"})])
    assert expired.chunks == []


@pytest.mark.parametrize("indexed", [False, True])
async def test_evidence_paths_for_compound_questions_and_new_domains(rag_session, indexed):
    from app.rag.pipeline import _activate_release, ingest_knowledge_release

    if indexed:
        release = await ingest_knowledge_release(rag_session)
        await _activate_release(rag_session, release.id)

    async def ask(question, product=None):
        barcode = product.barcode if product else None
        return await runtime.answer_with_retrieval(rag_session, question, barcode, product=product)

    for question, expected_source in [
        ("Hộp này có bao nhiêu đường và đường bổ sung là gì?", "added_sugars_on_labels.md"),
        ("Hop nay co bao nhieu duong va vi sao can han che duong bo sung?", "sugar_guidance.md"),
    ]:
        answer = await ask(question)
        assert answer.partial and not answer.abstained and answer.product_evidence is None
        label, knowledge = answer.answer.split("\n\nThông tin chung: ")
        assert "mã vạch" in label and not any(ch.isdigit() for ch in label)
        assert answer.citations[0].source == expected_source
        assert all(p.snippet in knowledge for c in answer.citations for p in c.passages)

    question = "Hộp này có bao nhiêu đường và đường bổ sung này là gì?"
    missing = await ask(question)
    assert missing.abstained and not missing.partial and not missing.citations
    missing = await ask("Hộp này có bao nhiêu đường và vì sao cần dùng nó?")
    assert missing.abstained and not missing.partial and not missing.citations

    product = ProductOut(barcode="4006381333931", source="package_ocr_reviewed", version_id="a" * 64)
    question = "Hộp này có bao nhiêu đường và vì sao cần hạn chế đường bổ sung?"
    partial = await ask(question, product)
    assert partial.partial and "Thiếu dữ liệu đường" in partial.answer and "WHO" in partial.answer
    assert partial.product_evidence["version"] == product.version_id
    product.nutriments = {"sugars_100ml": 4}
    complete = await ask(question, product)
    assert not complete.partial and not complete.abstained and complete.citations
    assert "4 g/100 ml" in complete.answer and "WHO" in complete.answer

    domain = await ask("Caffeine và giấc ngủ liên quan thế nào?")
    assert not domain.abstained and domain.citations[0].source == "coffee_and_caffeine.md"
    assert "giấc ngủ" in domain.answer
    selected = await ask("Caffeine và giấc ngủ liên quan thế nào?", product)
    assert selected.route == "rag" and selected.product_evidence is None and selected.citations
    assert (await ask("Một hợp chất XZ-991 có màu gì?")).abstained
    recipe = await ask("Yến mạch qua đêm theo công thức Purdue?")
    assert recipe.citations[0].source == "overnight_oatmeal_purdue.md"
    assert "8 g đạm" in recipe.answer and "3 g chất xơ" in recipe.answer and "mỗi khẩu phần" in recipe.answer


def test_sentence_spans_exclude_cross_heading_overlap_and_truncated_sentences():
    from app.rag.chunking import chunk_document

    long_sentence = " ".join(["Câu"] + ["dài"] * 32) + "."
    source = SourceDocument("f.md", "Test", "# Phần A\n\nNhận xét cũ.\n\n## Phần B\n\n"
                            + long_sentence + " 12 g là ví dụ. “Câu tiếp theo.”", {})
    chunks = chunk_document(source, max_tokens=16, overlap_tokens=4)
    snippets = []
    for chunk in chunks:
        words = chunk.content.split()
        for start, end in chunk.metadata["sentence_word_spans"]:
            assert 0 <= start < end <= len(words)
            snippet = " ".join(words[start:end])
            if chunk.heading_path[-1] == "Phần B":
                assert snippet != "Nhận xét cũ."
            snippets.append(snippet)
    assert set(snippets) == {"Nhận xét cũ.", "12 g là ví dụ.", "“Câu tiếp theo.”"}


async def test_retrieval_latency_counts_only_requests_that_reached_retrieval(rag_session):
    from app.rag.evaluation import _percentile, evaluate_cases

    evaluation = await evaluate_cases(rag_session, [
        {"question": "Chỉ đường đến ga?", "should_abstain": True},
        {"question": "Caffeine và giấc ngủ liên quan thế nào?", "should_abstain": False},
    ], dataset_name="latency-regression", dataset_hash="fixture")
    assert evaluation.metrics_json["retrieval_sample_count"] == 1
    assert evaluation.metrics_json["retrieval_latency_p95_ms"] == evaluation.case_results[1]["retrieval_ms"]
    assert _percentile(list(range(1, 13)), 0.95) == 12


async def test_snapshot_and_draft_apply_same_source_admission(rag_session, monkeypatch):
    from app.rag.pipeline import ingest_knowledge_release
    from app.rag.service import load_documents

    valid = next(doc for doc in load_documents() if doc.filename == "coffee_and_caffeine.md")
    withheld = replace(valid, filename="missing-source.md", metadata={**valid.metadata, "source_url": ""})
    monkeypatch.setattr("app.rag.pipeline.load_documents", lambda: [valid, withheld])
    for release_id in (None, (await ingest_knowledge_release(rag_session)).id):
        result = await runtime.retrieve(rag_session, "caffeine", release_id=release_id)
        assert {hit.chunk.source_filename for hit in result.hits} == {valid.filename}


async def test_label_reading_preserves_units_qualifiers_and_missing_fields(rag_session):
    product = ProductOut(barcode="4006381333931", version_id="a" * 64, label_fields={
        "sugars_100g": {"basis": "serving", "raw_value": "<1 g", "serving_size": 30, "serving_unit": "g"},
    })
    question = "Đường và natri mỗi khẩu phần?"
    result = await runtime.answer_with_retrieval(rag_session, question, product.barcode, product=product)
    assert result.partial and "natri" in result.nutrition.note
    fact, = result.nutrition.items[0].facts
    assert (fact.label, fact.amount, fact.basis) == ("Đường", "<1 g", "mỗi khẩu phần 30 g")
    assert not result.citations and result.explanation is None
    product.nutriments = {"sugars_100ml": 4}
    product.label_fields = {}
    mixed = await runtime.answer_with_retrieval(
        rag_session, "Hộp này có bao nhiêu đường và vì sao cần hạn chế đường bổ sung?",
        product.barcode, product=product,
    )
    assert mixed.nutrition.items[0].facts[0].basis == "100 ml"
    assert "WHO" in mixed.explanation and "4 g" not in mixed.explanation
    assert "4 g/100 ml" in mixed.answer and mixed.product_evidence["version"] == product.version_id
    product.allergens = ["milk"]
    product.traces = ["peanut"]
    safety = await runtime.answer_with_retrieval(
        rag_session, "Sản phẩm này có chất gây dị ứng nào?", product.barcode, product=product,
    )
    assert safety.nutrition.allergens.present == ["milk"]
    assert safety.nutrition.allergens.possible == ["peanut"]
    assert not safety.nutrition.items
