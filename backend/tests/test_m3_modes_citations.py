"""Milestone 3 tests: concise vs detailed depth, citation filtering, and cache separation."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Document, User
from app.services.ingestion.chunker import DocumentChunk
from app.services.rag.chain import stream_rag_chat
from app.services.rag.citations import filter_citations_used
from app.services.retrieval.cache import get_cached_answer, set_cached_answer
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import set_qdrant_client, upsert_document_chunks


def test_filter_citations_used_drops_uncited_sources() -> None:
    all_cites = [
        {"document_id": "d1", "filename": "FINAL_REPORT.pdf", "page": 1, "snippet": "a"},
        {"document_id": "d2", "filename": "FINAL_REPORT.pdf", "page": 12, "snippet": "b"},
        {"document_id": "d3", "filename": "IEEE.pdf", "page": 3, "snippet": "c"},
        {"document_id": "d4", "filename": "Other.pdf", "page": 9, "snippet": "d"},
    ]
    used = filter_citations_used(
        all_cites,
        "The guide is Dr. Vinutha [FINAL_REPORT.pdf, 1] and PR-AUC is 0.4760 [IEEE.pdf, 3].",
    )
    assert len(used) == 2
    assert {(c["filename"], c["page"]) for c in used} == {
        ("FINAL_REPORT.pdf", 1),
        ("IEEE.pdf", 3),
    }
    assert filter_citations_used(all_cites, "I could not find this in the available documents.") == []


@pytest.mark.asyncio
async def test_concise_vs_detailed_retrieval_depth_and_cache(
    db_session: AsyncSession,
    fake_redis,
    seed_test_users: dict[str, User],
) -> None:
    set_qdrant_client(QdrantClient(":memory:"))
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="Mode_Test.pdf",
        mime="application/pdf",
        size=100,
        status="indexed",
        stage="indexed",
        progress_percent=100,
        page_count=10,
        visibility="company",
        department="HR",
        tags=[],
        folder="/",
        storage_key="k-mode",
    )
    db_session.add(doc)
    await db_session.commit()

    chunks = [
        DocumentChunk(
            document_id=str(doc_id),
            filename="Mode_Test.pdf",
            page=i,
            section_title=f"Sec {i}",
            chunk_index=i - 1,
            text=f"FedSecureAI evaluation detail {i} uses FedAvg and LSTM with PR-AUC 0.4760.",
            department="HR",
            visibility="company",
            allowed_roles=[],
            owner_id=str(admin.id),
        )
        for i in range(1, 13)
    ]
    with patch(
        "app.services.retrieval.vector_store.get_active_embedding_provider",
        return_value=provider,
    ):
        await upsert_document_chunks(db_session, doc_id, chunks)

    # Cache keys are separate for concise vs detailed
    q_vec = provider.embed_query("FedSecureAI metrics")
    await set_cached_answer(
        fake_redis,
        admin,
        "FedSecureAI metrics",
        q_vec,
        {"answer": "short", "citations": []},
        detail_mode="concise",
    )
    assert (
        await get_cached_answer(
            fake_redis, admin, "FedSecureAI metrics", q_vec, detail_mode="detailed"
        )
        is None
    )

    conv = Conversation(user_id=admin.id, title="Mode Test")
    db_session.add(conv)
    await db_session.commit()
    await db_session.refresh(conv)

    from app.config import get_settings

    settings = get_settings()
    orig = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    try:
        with (
            patch("app.services.rag.chain.get_active_embedding_provider", return_value=provider),
            patch("app.services.retrieval.hybrid.get_active_embedding_provider", return_value=provider),
        ):
            concise_events = [
                ev
                async for ev in stream_rag_chat(
                    db_session,
                    fake_redis,
                    admin,
                    conv,
                    "What models and PR-AUC are used in Mode_Test?",
                    [],
                    detail_mode="concise",
                )
            ]
            detailed_events = [
                ev
                async for ev in stream_rag_chat(
                    db_session,
                    fake_redis,
                    admin,
                    conv,
                    "What models and PR-AUC are used in Mode_Test?",
                    [],
                    detail_mode="detailed",
                )
            ]
            assert any("event: status" in e for e in concise_events)
            assert any('"detail_mode": "concise"' in e for e in concise_events)
            assert any('"detail_mode": "detailed"' in e for e in detailed_events)
    finally:
        settings.LLM_PROVIDER = orig
