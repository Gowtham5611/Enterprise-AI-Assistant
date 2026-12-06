"""Ingestion reliability tests: bounded PDF indexing, worker recovery, failure state, no orphan queued."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import fitz
import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, User
from app.services.ingestion.pipeline import ingest_document
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import set_qdrant_client
from app.workers.local_worker import (
    enqueue_local_ingestion,
    is_local_worker_alive,
    local_active_doc_id,
    local_queue_length,
    recover_stuck_documents,
    start_local_worker,
    stop_local_worker,
)


def _make_multipage_pdf(pages: int = 30) -> bytes:
    doc = fitz.open()
    for i in range(1, pages + 1):
        p = doc.new_page()
        p.insert_text((50, 80), f"Section {i}\nEnterprise FedSecureAI test content on page {i}. " * 6)
    return doc.tobytes()


@pytest.mark.asyncio
async def test_multipage_pdf_reaches_indexed_in_bounded_time(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    set_qdrant_client(QdrantClient(":memory:"))
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]
    pdf_bytes = _make_multipage_pdf(30)
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="MultiPage_Test.pdf",
        mime="application/pdf",
        size=len(pdf_bytes),
        status="queued",
        stage="queued",
        progress_percent=0,
        visibility="company",
        department="Engineering",
        tags=[],
        folder="/",
        storage_key=f"{admin.id}/{doc_id}/MultiPage_Test.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    class _SessionCtx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    t0 = time.perf_counter()
    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.workers.local_worker.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=pdf_bytes),
        patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider),
    ):
        await start_local_worker()
        try:
            assert is_local_worker_alive()
            enqueue_local_ingestion(str(doc_id))
            for _ in range(150):
                await asyncio.sleep(0.1)
                if local_queue_length() == 0 and local_active_doc_id() is None:
                    break
            await db_session.refresh(doc)
            elapsed = time.perf_counter() - t0
            assert doc.status == "indexed"
            assert doc.stage == "indexed"
            assert doc.progress_percent == 100
            assert doc.page_count == 30
            assert elapsed < 30.0
        finally:
            await stop_local_worker()


@pytest.mark.asyncio
async def test_killed_worker_stuck_job_recovered_on_restart(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    set_qdrant_client(QdrantClient(":memory:"))
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]
    pdf_bytes = _make_multipage_pdf(5)
    doc_id = uuid.uuid4()
    stale_time = datetime.now(UTC) - timedelta(minutes=15)
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="Stuck_Report.pdf",
        mime="application/pdf",
        size=len(pdf_bytes),
        status="parsing",
        stage="parsing page 2/5",
        progress_percent=15,
        visibility="company",
        department="Engineering",
        tags=[],
        folder="/",
        storage_key=f"{admin.id}/{doc_id}/Stuck_Report.pdf",
        created_at=stale_time,
        updated_at=stale_time,
    )
    db_session.add(doc)
    await db_session.commit()

    class _SessionCtx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.workers.local_worker.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=pdf_bytes),
        patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider),
    ):
        await start_local_worker()
        try:
            recovered = await recover_stuck_documents(max_age_minutes=10, include_recent=False)
            assert recovered >= 0
            for _ in range(150):
                await asyncio.sleep(0.1)
                if local_queue_length() == 0 and local_active_doc_id() is None:
                    break
            await db_session.refresh(doc)
            assert doc.status == "indexed"
            assert doc.page_count == 5
        finally:
            await stop_local_worker()


@pytest.mark.asyncio
async def test_failing_parser_sets_failed_with_error(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    admin = seed_test_users["admin"]
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="Corrupt.pdf",
        mime="application/pdf",
        size=128,
        status="queued",
        stage="queued",
        progress_percent=0,
        visibility="private",
        department="HR",
        tags=[],
        folder="/",
        storage_key=f"{admin.id}/{doc_id}/Corrupt.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    class _SessionCtx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=b"%PDF-corrupt"),
        patch("app.services.ingestion.pipeline.parse_document", side_effect=RuntimeError("corrupt pdf stream")),
    ):
        with pytest.raises(RuntimeError, match="corrupt pdf stream"):
            await ingest_document(str(doc_id))

    await db_session.refresh(doc)
    assert doc.status == "failed"
    assert doc.stage == "failed"
    assert doc.error and "corrupt pdf stream" in doc.error


@pytest.mark.asyncio
async def test_queued_cannot_persist_without_active_worker(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    await stop_local_worker()
    assert not is_local_worker_alive()

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "Admin123!"},
    )
    token = login.json()["tokens"]["access_token"]

    res = await client.post(
        "/api/v1/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"visibility": "company"},
        files=[("files", ("no_worker.txt", b"hello world", "text/plain"))],
    )
    assert res.status_code == 503
    queued_rows = (
        await db_session.execute(select(Document).where(Document.status == "queued"))
    ).scalars().all()
    assert queued_rows == []
