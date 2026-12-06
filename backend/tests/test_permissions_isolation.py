"""Milestone 1 permission & isolation tests across API, Qdrant, and semantic cache."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, User
from app.services.ingestion.chunker import DocumentChunk
from app.services.retrieval.cache import (
    get_cached_answer,
    invalidate_semantic_cache,
    set_cached_answer,
)
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.vector_store import set_qdrant_client, upsert_document_chunks


@pytest.mark.asyncio
async def test_private_document_isolation_across_api_qdrant_and_cache(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis,
    seed_test_users: dict[str, User],
) -> None:
    set_qdrant_client(QdrantClient(":memory:"))
    provider = HashFallbackEmbeddingProvider(dimension=384)
    manager = seed_test_users["manager"]  # User A (Finance)
    employee = seed_test_users["employee"]  # User B (HR)

    # Register a brand-new User C (HR)
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@company.com",
            "name": "New User",
            "password": "NewUser123!",
            "department": "HR",
        },
    )
    assert reg.status_code == 201
    user_c_tok = reg.json()["tokens"]["access_token"]

    mgr_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "manager@company.com", "password": "Manager123!"},
        )
    ).json()["tokens"]["access_token"]
    adm_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@company.com", "password": "Admin123!"},
        )
    ).json()["tokens"]["access_token"]

    # Upload defaults to private when visibility is omitted
    with (
        patch("app.api.documents.storage.upload_bytes", return_value="k-priv"),
        patch("app.api.documents.storage.download_bytes", return_value=b"Secret Alpha Token 9981"),
        patch("app.api.documents._ensure_worker_ready"),
        patch("app.api.documents._enqueue_ingestion"),
    ):
        up = await client.post(
            "/api/v1/documents/upload",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            files=[("files", ("secret_mgr.txt", b"Secret Alpha Token 9981", "text/plain"))],
        )
        assert up.status_code == 201
        doc_data = up.json()[0]
        assert doc_data["visibility"] == "private"
        doc_id = uuid.UUID(doc_data["id"])

        # Index a chunk for this private document
        with patch(
            "app.services.retrieval.vector_store.get_active_embedding_provider",
            return_value=provider,
        ):
            await upsert_document_chunks(
                db_session,
                doc_id,
                [
                    DocumentChunk(
                        document_id=str(doc_id),
                        filename="secret_mgr.txt",
                        page=1,
                        section_title="Secret",
                        chunk_index=0,
                        text="Secret Alpha Token 9981",
                        department="Finance",
                        visibility="private",
                        allowed_roles=[],
                        owner_id=str(manager.id),
                    )
                ],
            )

        # User C cannot list, open, preview, or download User A's private document
        c_list = await client.get(
            "/api/v1/documents", headers={"Authorization": f"Bearer {user_c_tok}"}
        )
        assert c_list.status_code == 200
        assert all(d["id"] != str(doc_id) for d in c_list.json()["items"])

        for ep in [
            f"/api/v1/documents/{doc_id}",
            f"/api/v1/documents/{doc_id}/pages",
            f"/api/v1/documents/{doc_id}/download",
        ]:
            r = await client.get(ep, headers={"Authorization": f"Bearer {user_c_tok}"})
            assert r.status_code == 403

        # Admin sees all documents including owner_email
        a_list = await client.get(
            "/api/v1/documents", headers={"Authorization": f"Bearer {adm_tok}"}
        )
        assert a_list.status_code == 200
        match = [d for d in a_list.json()["items"] if d["id"] == str(doc_id)]
        assert len(match) == 1
        assert match[0]["owner_email"] == "manager@company.com"

        # User B (employee) cannot retrieve from Qdrant or hit User A's semantic cache
        with patch(
            "app.services.retrieval.hybrid.get_active_embedding_provider",
            return_value=provider,
        ):
            b_chunks = await hybrid_retrieve(db_session, employee, "Secret Alpha Token 9981")
            assert b_chunks == []

        q_vec = provider.embed_query("Secret Alpha Token 9981")
        await set_cached_answer(
            fake_redis,
            manager,
            "Secret Alpha Token 9981",
            q_vec,
            {"answer": "9981", "citations": []},
        )
        assert await get_cached_answer(fake_redis, employee, "Secret Alpha Token 9981", q_vec) is None

        # Manager shares the document as company -> takes effect immediately in cache + Qdrant
        patch_res = await client.patch(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={"visibility": "company"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["visibility"] == "company"
        # Old cache invalidated immediately
        assert await get_cached_answer(fake_redis, manager, "Secret Alpha Token 9981", q_vec) is None

        with patch(
            "app.services.retrieval.hybrid.get_active_embedding_provider",
            return_value=provider,
        ):
            b_chunks_after = await hybrid_retrieve(db_session, employee, "Secret Alpha Token 9981")
            assert len(b_chunks_after) == 1
            assert b_chunks_after[0].document_id == str(doc_id)

        # Verify cache invalidation helper directly
        await set_cached_answer(
            fake_redis, employee, "Secret Alpha Token 9981", q_vec, {"answer": "ok", "citations": []}
        )
        await invalidate_semantic_cache(fake_redis)
        assert await get_cached_answer(fake_redis, employee, "Secret Alpha Token 9981", q_vec) is None

    # Silence unused Document import check if needed
    assert Document.__tablename__ == "documents"
