"""Tests for N5: security headers, password policy, lockout, token rotation/reuse, SSE cancel, citations."""

import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import create_access_token, decode_token
from app.db.models import AppSetting, Conversation, User
from app.services import storage
from app.services.ingestion.chunker import DocumentChunk
from app.services.llm.provider import MockLLMProvider
from app.services.rag.chain import stream_rag_chat
from app.services.rag.citations import build_citations, deduplicate_chunks
from app.services.retrieval.cache import get_cached_answer, set_cached_answer
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.query_rewrite import expand_queries, rewrite_query
from app.services.retrieval.vector_store import (
    RetrievedChunk,
    set_qdrant_client,
    upsert_document_chunks,
)


@pytest.mark.asyncio
async def test_security_headers_and_password_policy(client: AsyncClient) -> None:
    res = await client.get("/health")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    weak = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@company.com",
            "name": "Weak Pass",
            "password": "weakpassword",
            "department": "HR",
        },
    )
    assert weak.status_code == 400
    assert weak.json()["error"]["code"] == "WEAK_PASSWORD"


@pytest.mark.asyncio
async def test_login_lockout_and_refresh_reuse_detection(
    client: AsyncClient,
    seed_test_users: dict[str, User],
) -> None:
    # 5 failed logins trigger lockout
    for _ in range(5):
        bad = await client.post(
            "/api/v1/auth/login",
            json={"email": "employee@company.com", "password": "WrongPassword1"},
        )
        assert bad.status_code == 401

    locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!"},
    )
    assert locked.status_code == 429

    # Refresh token reuse detection
    mgr_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "manager@company.com", "password": "Manager123!"},
    )
    r1 = mgr_login.json()["tokens"]["refresh_token"]

    rot = await client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert rot.status_code == 200
    r2 = rot.json()["refresh_token"]

    # Replaying r1 revokes r2 as well!
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert replay.status_code == 401

    after_revoked = await client.post("/api/v1/auth/refresh", json={"refresh_token": r2})
    assert after_revoked.status_code == 401


def test_jwt_secret_rotation() -> None:
    settings = get_settings()
    orig_cur = settings.JWT_SECRET_KEY
    orig_prev = settings.JWT_PREVIOUS_SECRET_KEY
    try:
        settings.JWT_SECRET_KEY = "old-secret-key-for-rotation-testing-32chars"
        old_token = create_access_token("u1", "employee", "HR")

        # Rotate key
        settings.JWT_PREVIOUS_SECRET_KEY = settings.JWT_SECRET_KEY
        settings.JWT_SECRET_KEY = "new-secret-key-for-rotation-testing-32chars"
        decoded = decode_token(old_token, expected_type="access")
        assert decoded["sub"] == "u1"
    finally:
        settings.JWT_SECRET_KEY = orig_cur
        settings.JWT_PREVIOUS_SECRET_KEY = orig_prev


def test_citation_dedup_and_highlight_offsets() -> None:
    c1 = RetrievedChunk("1", "d1", "HR.pdf", 2, None, 0, "Employees get 24 paid leaves per year. Sick leave is 7 days.", 0.9, "HR", "company")
    c2 = RetrievedChunk("2", "d1", "HR.pdf", 2, None, 1, "Employees get 24 paid leaves per year. Sick leave is 7 days.", 0.85, "HR", "company")
    deduped = deduplicate_chunks([c1, c2])
    assert len(deduped) == 1

    cites = build_citations(deduped, query="How many paid leaves?")
    assert len(cites) == 1
    c = cites[0]
    assert c["highlight_end"] > c["highlight_start"]
    highlighted = c["snippet"][c["highlight_start"] : c["highlight_end"]]
    assert "24 paid leaves" in highlighted


@pytest.mark.asyncio
async def test_sse_cancellation_and_monthly_token_limit(
    db_session: AsyncSession,
    fake_redis,
    seed_test_users: dict[str, User],
) -> None:
    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    provider = HashFallbackEmbeddingProvider(dimension=384)
    employee = seed_test_users["employee"]
    doc_id = uuid.uuid4()

    chunks = [
        DocumentChunk(
            document_id=str(doc_id),
            filename="HR_Policy.pdf",
            page=2,
            section_title="Leave",
            chunk_index=0,
            text="Employees receive 24 paid leaves per year.",
            department="HR",
            visibility="company",
            allowed_roles=[],
            owner_id=str(employee.id),
        )
    ]
    with patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider):
        await upsert_document_chunks(db_session, doc_id, chunks)

    conv = Conversation(user_id=employee.id, title="Test")
    db_session.add(conv)
    await db_session.commit()
    await db_session.refresh(conv)

    settings = get_settings()
    orig = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    try:
        # Simulate client disconnect after 1 token
        calls = 0

        async def _disconnect_soon() -> bool:
            nonlocal calls
            calls += 1
            return calls > 1

        with (
            patch("app.services.rag.chain.get_active_embedding_provider", return_value=provider),
            patch("app.services.retrieval.hybrid.get_active_embedding_provider", return_value=provider),
        ):
            events = []
            async for ev in stream_rag_chat(
                db_session,
                fake_redis,
                employee,
                conv,
                "How many paid leaves?",
                [],
                is_disconnected=_disconnect_soon,
            ):
                events.append(ev)
            assert not any("event: done" in e for e in events)

        # Monthly token limit enforcement
        db_session.add(AppSetting(key="monthly_token_limit", value={"limit": 0}))
        await db_session.commit()

        events2 = []
        async for ev in stream_rag_chat(
            db_session,
            fake_redis,
            employee,
            conv,
            "Another question",
            [],
        ):
            events2.append(ev)
        assert any("Monthly token limit" in e for e in events2)
    finally:
        settings.LLM_PROVIDER = orig
        set_qdrant_client(None)


@pytest.mark.asyncio
async def test_local_storage_cache_and_query_rewrite(fake_redis, seed_test_users: dict[str, User]) -> None:
    settings = get_settings()
    orig_ep = settings.MINIO_ENDPOINT
    orig_fb = settings.ALLOW_LOCAL_FALLBACKS
    settings.MINIO_ENDPOINT = "local"
    settings.ALLOW_LOCAL_FALLBACKS = True
    try:
        key = "test/sample.txt"
        storage.upload_bytes(key, b"hello world", "text/plain")
        assert storage.download_bytes(key) == b"hello world"
        storage.delete_object(key)
    finally:
        settings.MINIO_ENDPOINT = orig_ep
        settings.ALLOW_LOCAL_FALLBACKS = orig_fb

    emp = seed_test_users["employee"]
    vec = [1.0, 0.0, 0.0]
    await set_cached_answer(fake_redis, emp, "What is leave?", vec, {"answer": "24", "citations": []})
    hit = await get_cached_answer(fake_redis, emp, "Tell me about leave", [0.99, 0.01, 0.0])
    assert hit is not None and hit["answer"] == "24"

    llm = MockLLMProvider()
    rewritten = await rewrite_query("How many?", [{"role": "user", "content": "Paid leaves"}], llm)
    assert "How many" in rewritten
    expanded = await expand_queries("Paid leaves", llm)
    assert len(expanded) >= 2
