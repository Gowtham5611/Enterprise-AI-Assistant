"""Tests for per-conversation and per-request document_ids scoping in RAG chat."""

import json
import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import create_access_token
from app.db.models import Document, User
from app.services.ingestion.chunker import DocumentChunk
from app.services.retrieval.cache import get_cached_answer, set_cached_answer
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import (
    set_qdrant_client,
    upsert_document_chunks,
)


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(str(user.id), user.role, user.department)
    return {"Authorization": f"Bearer {token}"}


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_ev = ""
    for line in text.splitlines():
        if line.startswith("event: "):
            cur_ev = line[len("event: ") :].strip()
        elif line.startswith("data: "):
            events.append((cur_ev, json.loads(line[len("data: ") :])))
    return events


@pytest.mark.asyncio
async def test_chat_document_scope_filters_retrieval_citations_and_cache(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis,
    seed_test_users: dict[str, User],
) -> None:
    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    emb = HashFallbackEmbeddingProvider(dimension=384)
    settings = get_settings()
    orig_provider = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"

    admin = seed_test_users["admin"]
    employee = seed_test_users["employee"]

    doc_alpha = Document(
        id=uuid.uuid4(),
        owner_id=employee.id,
        filename="alpha_policy.pdf",
        mime="application/pdf",
        size=512,
        status="indexed",
        visibility="company",
        department="Engineering",
        page_count=2,
        storage_key="uploads/alpha.pdf",
    )
    doc_beta = Document(
        id=uuid.uuid4(),
        owner_id=employee.id,
        filename="beta_handbook.pdf",
        mime="application/pdf",
        size=512,
        status="indexed",
        visibility="company",
        department="Engineering",
        page_count=2,
        storage_key="uploads/beta.pdf",
    )
    doc_private_admin = Document(
        id=uuid.uuid4(),
        owner_id=admin.id,
        filename="executive_secret.pdf",
        mime="application/pdf",
        size=512,
        status="indexed",
        visibility="private",
        department="HR",
        page_count=1,
        storage_key="uploads/secret.pdf",
    )
    db_session.add_all([doc_alpha, doc_beta, doc_private_admin])
    await db_session.commit()

    try:
        with patch(
            "app.services.retrieval.vector_store.get_active_embedding_provider",
            return_value=emb,
        ):
            await upsert_document_chunks(
                db_session,
                doc_alpha.id,
                [
                    DocumentChunk(
                        document_id=str(doc_alpha.id),
                        filename="alpha_policy.pdf",
                        page=1,
                        section_title="Leave",
                        chunk_index=0,
                        text="Alpha policy stipulates 18 annual leave days per year for full-time staff.",
                        department="Engineering",
                        visibility="company",
                        allowed_roles=[],
                        owner_id=str(employee.id),
                    )
                ],
            )
            await upsert_document_chunks(
                db_session,
                doc_beta.id,
                [
                    DocumentChunk(
                        document_id=str(doc_beta.id),
                        filename="beta_handbook.pdf",
                        page=1,
                        section_title="Stipend",
                        chunk_index=0,
                        text="Beta handbook stipulates an equipment allowance of 900 units yearly.",
                        department="Engineering",
                        visibility="company",
                        allowed_roles=[],
                        owner_id=str(employee.id),
                    )
                ],
            )
            await upsert_document_chunks(
                db_session,
                doc_private_admin.id,
                [
                    DocumentChunk(
                        document_id=str(doc_private_admin.id),
                        filename="executive_secret.pdf",
                        page=1,
                        section_title="Compensation",
                        chunk_index=0,
                        text="Executive secret compensation plan code-named Phoenix-99.",
                        department="HR",
                        visibility="private",
                        allowed_roles=[],
                        owner_id=str(admin.id),
                    )
                ],
            )

        # 1. Scoped to doc_alpha ONLY -> citations must come only from alpha_policy.pdf
        with (
            patch("app.services.rag.chain.get_active_embedding_provider", return_value=emb),
            patch("app.services.retrieval.hybrid.get_active_embedding_provider", return_value=emb),
        ):
            resp = await client.post(
                "/api/v1/chat",
                headers=_auth_header(employee),
                json={
                    "question": "How many annual leave days are stipulated?",
                    "document_ids": [str(doc_alpha.id)],
                },
            )
        assert resp.status_code == 200
        events = _parse_sse(resp.text)
        cite_events = [d for ev, d in events if ev == "citations"]
        assert cite_events
        cited_files = {c["filename"] for c in cite_events[0]["citations"]}
        assert "alpha_policy.pdf" in cited_files
        assert "beta_handbook.pdf" not in cited_files
        assert "executive_secret.pdf" not in cited_files

        done_ev = [d for ev, d in events if ev == "done"][-1]
        assert done_ev["searched_docs_count"] == 1
        assert done_ev["document_ids"] == [str(doc_alpha.id)]
        conv_id = done_ev["conversation_id"]

        # Conversation persists document_ids scope
        conv_resp = await client.get(
            f"/api/v1/chat/conversations/{conv_id}",
            headers=_auth_header(employee),
        )
        assert conv_resp.status_code == 200
        assert conv_resp.json()["document_ids"] == [str(doc_alpha.id)]

        # 2. Employee requesting ONLY admin's private document -> 403 Forbidden
        forb = await client.post(
            "/api/v1/chat",
            headers=_auth_header(employee),
            json={
                "question": "Tell me about Phoenix-99",
                "document_ids": [str(doc_private_admin.id)],
            },
        )
        assert forb.status_code == 403

        # 3. Requesting mix of permitted + unauthorized drops unauthorized silently cleanly
        with (
            patch("app.services.rag.chain.get_active_embedding_provider", return_value=emb),
            patch("app.services.retrieval.hybrid.get_active_embedding_provider", return_value=emb),
        ):
            mixed = await client.post(
                "/api/v1/chat",
                headers=_auth_header(employee),
                json={
                    "question": "Summarize Phoenix-99 and annual leave",
                    "document_ids": [str(doc_alpha.id), str(doc_private_admin.id)],
                },
            )
        assert mixed.status_code == 200
        mixed_done = [d for ev, d in _parse_sse(mixed.text) if ev == "done"][-1]
        assert mixed_done["document_ids"] == [str(doc_alpha.id)]

        # 4. Semantic cache isolates scopes
        q_vec = emb.embed_query("check scope isolation")
        await set_cached_answer(
            fake_redis,
            employee,
            "check scope isolation",
            q_vec,
            {"answer": "Alpha-only cached answer", "citations": []},
            detail_mode="concise",
            document_ids=[str(doc_alpha.id)],
        )
        hit_alpha = await get_cached_answer(
            fake_redis,
            employee,
            "check scope isolation",
            q_vec,
            detail_mode="concise",
            document_ids=[str(doc_alpha.id)],
        )
        miss_beta = await get_cached_answer(
            fake_redis,
            employee,
            "check scope isolation",
            q_vec,
            detail_mode="concise",
            document_ids=[str(doc_beta.id)],
        )
        miss_all = await get_cached_answer(
            fake_redis,
            employee,
            "check scope isolation",
            q_vec,
            detail_mode="concise",
            document_ids=None,
        )
        assert hit_alpha is not None and hit_alpha["answer"] == "Alpha-only cached answer"
        assert miss_beta is None
        assert miss_all is None

        # 5. Omitted document_ids preserves default all-accessible-documents behavior
        with (
            patch("app.services.rag.chain.get_active_embedding_provider", return_value=emb),
            patch("app.services.retrieval.hybrid.get_active_embedding_provider", return_value=emb),
        ):
            all_resp = await client.post(
                "/api/v1/chat",
                headers=_auth_header(employee),
                json={"question": "What equipment allowance is in beta handbook?"},
            )
        assert all_resp.status_code == 200
        all_done = [d for ev, d in _parse_sse(all_resp.text) if ev == "done"][-1]
        assert all_done["document_ids"] == []
        assert all_done["searched_docs_count"] == 2
    finally:
        settings.LLM_PROVIDER = orig_provider
