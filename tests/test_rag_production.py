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
