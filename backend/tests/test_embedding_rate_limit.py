"""Unit and integration tests for rate-limited, resumable large-PDF embeddings."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock

import fitz
import pytest
from qdrant_client import QdrantClient
from sqlalchemy import select

from app.config import get_settings
from app.db.models import Document, User
from app.services.ingestion.chunker import DocumentChunk
from app.services.ingestion.parsers import parse_pdf
from app.services.ingestion.pipeline import ingest_document
from app.services.job_store import LocalJobStore, set_job_store
from app.services.queue_backend import QueueBackend, set_queue_backend
from app.services.retrieval.embed_limiter import (
    EmbeddingRateLimiter,
    RateLimitBudgetTimeoutError,
    extract_retry_delay_seconds,
    sanitize_provider_error,
)
from app.services.retrieval.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)
from app.services.retrieval.vector_store import (
    ensure_collection,
    get_qdrant_client,
    set_qdrant_client,
    upsert_document_chunks,
)


def _make_fake_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(54, 54, 558, 750), text, fontsize=10)
    return doc.tobytes()


def test_extract_retry_delay_and_sanitize_error() -> None:
    exc = RuntimeError(
        "429 RESOURCE_EXHAUSTED {'error': {'code': 429, 'details': [{'retryDelay': '35s'}], "
        "'message': 'Please retry in 35.52s.'}}"
    )
    assert extract_retry_delay_seconds(exc) == pytest.approx(35.0)

    clean = sanitize_provider_error(exc)
    assert clean is not None
    assert "{" not in clean
    assert "RESOURCE_EXHAUSTED" not in clean
    assert "Retry" in clean or "rate limit" in clean.lower()


def test_embedding_rate_limiter_enforces_budget_and_resets_next_minute() -> None:
    EmbeddingRateLimiter.reset_memory_buckets()
    limiter = EmbeddingRateLimiter(tpm_budget=100, query_reserve=20, use_dynamodb=False)

    now = [60.0]
    sleeps: list[float] = []

    def _sleep(sec: float) -> None:
        sleeps.append(sec)
        now[0] += sec

    # Ingestion budget = 100 - 20 = 80
    assert limiter.acquire(50, is_query=False, time_fn=lambda: now[0], sleep_fn=_sleep) == 0.0
    # Query uses remaining total budget (50 + 15 <= 100) even when ingestion cap is nearly full
    assert limiter.acquire(15, is_query=True, time_fn=lambda: now[0], sleep_fn=_sleep) == 0.0
    # Next ingestion call (50 + 50 = 100 > 80) blocks until next minute boundary (120.0+)
    waited = limiter.acquire(
        50,
        is_query=False,
        time_fn=lambda: now[0],
        sleep_fn=_sleep,
        jitter_fn=lambda: 0.5,
    )
    assert waited >= 59.0
    assert len(sleeps) == 1
    assert now[0] >= 120.0


def test_embedding_rate_limiter_raises_before_deadline() -> None:
    EmbeddingRateLimiter.reset_memory_buckets()
    limiter = EmbeddingRateLimiter(tpm_budget=50, query_reserve=10, use_dynamodb=False)
    limiter.acquire(40, is_query=False, time_fn=lambda: 100.0)
    with pytest.raises(RateLimitBudgetTimeoutError):
        limiter.acquire(
            20,
            is_query=False,
            deadline_monotonic=105.0,
            time_fn=lambda: 100.0,
            monotonic_fn=lambda: 100.0,
        )


def test_embedding_rate_limiter_dynamodb_conditional_add() -> None:
    mock_ddb = MagicMock()
    limiter = EmbeddingRateLimiter(
        tpm_budget=24000,
        query_reserve=3000,
        table_name="rl-tbl",
        dynamodb_client=mock_ddb,
        use_dynamodb=True,
    )
    limiter.acquire(500, is_query=False, time_fn=lambda: 1800.0)
    mock_ddb.update_item.assert_called_once()
    kwargs = mock_ddb.update_item.call_args.kwargs
    assert kwargs["TableName"] == "rl-tbl"
    assert "ADD #c :tokens" in kwargs["UpdateExpression"]
    assert ":max_before" in kwargs["ExpressionAttributeValues"]


def test_gemini_provider_honors_429_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    EmbeddingRateLimiter.reset_memory_buckets()
    limiter = EmbeddingRateLimiter(tpm_budget=100000, query_reserve=1000, use_dynamodb=False)
    prov = GeminiEmbeddingProvider(api_key="test-key", dimension=4, batch_size=2, limiter=limiter)

    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))

    calls = [0]

    def _fake_api(batch: list[str]) -> list[list[float]]:
        calls[0] += 1
        if calls[0] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED {'retryDelay': '12s'}")
        return [[1.0, 0.0, 0.0, 0.0] for _ in batch]

    monkeypatch.setattr(prov, "_call_batch_api", _fake_api)
    out = prov.embed_documents(["alpha", "beta"])
    assert len(out) == 2
    assert calls[0] == 2
    assert sleeps and sleeps[0] >= 12.0


def test_parsers_strip_repeated_headers_and_blank_pages() -> None:
    pages_txt = [
        "CONFIDENTIAL INTERNAL REPORT\nSection 1 content with enough text to keep.\nPage Footer 1",
        "CONFIDENTIAL INTERNAL REPORT\nSection 2 content with enough text to keep.\nPage Footer 1",
        "CONFIDENTIAL INTERNAL REPORT\n   \nPage Footer 1",  # empty body -> dropped
        "CONFIDENTIAL INTERNAL REPORT\nSection 4 final content with metrics 0.4760.\nPage Footer 1",
    ]
    parsed = parse_pdf(_make_fake_pdf_bytes(pages_txt))
    assert [p.page_number for p in parsed] == [1, 2, 4]
    assert all("CONFIDENTIAL INTERNAL REPORT" not in p.text for p in parsed)


@pytest.mark.asyncio
async def test_qdrant_resume_skips_existing_points_and_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    qdrant = QdrantClient(":memory:")
    set_qdrant_client(qdrant)

    embed_calls: list[list[str]] = []

    class _CountingProvider(EmbeddingProvider):
        dimension = 8

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            embed_calls.append(list(texts))
            return [[0.5] * 8 for _ in texts]

    async def _fake_provider(_db: Any = None) -> EmbeddingProvider:
        return _CountingProvider()

    monkeypatch.setattr("app.services.retrieval.vector_store.get_active_embedding_provider", _fake_provider)

    doc_id = uuid.uuid4()
    chunks = [
        DocumentChunk(
            document_id=str(doc_id),
            filename="report.pdf",
            page=i + 1,
            section_title="Body",
            chunk_index=i,
            text=f"Unique section content number {i} for test",
            department="Eng",
            visibility="private",
            allowed_roles=[],
            owner_id="owner-1",
        )
        for i in range(4)
    ]

    try:
        ensure_collection(8)
        # First upsert only first 2 chunks (simulating partial progress before timeout)
        await upsert_document_chunks(
            None, doc_id, chunks[:2], doc_hash="hash-1", batch_size=2, clear_existing=False
        )
        assert len(embed_calls) == 1
        assert len(embed_calls[0]) == 2

        # Resuming all 4 chunks skips existing 2 and embeds only chunks[2:]
        embed_calls.clear()
        await upsert_document_chunks(
            None, doc_id, chunks, doc_hash="hash-1", batch_size=2, clear_existing=False
        )
        assert len(embed_calls) == 1
        assert len(embed_calls[0]) == 2
        assert "number 2" in embed_calls[0][0]

        # Calling a third time does 0 embedding calls and preserves exact count 4
        embed_calls.clear()
        await upsert_document_chunks(
            None, doc_id, chunks, doc_hash="hash-1", batch_size=2, clear_existing=False
        )
        assert embed_calls == []
        total = qdrant.count(collection_name=get_settings().QDRANT_COLLECTION).count
        assert total == 4
    finally:
        set_qdrant_client(None)


@pytest.mark.asyncio
async def test_large_60_page_pdf_completes_through_continuations(
    db_session: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Synthetic 60-page (~40k tokens) PDF under 30k TPM cap finishes via continuations without failure."""
    EmbeddingRateLimiter.reset_memory_buckets()
    qdrant = QdrantClient(":memory:")
    set_qdrant_client(qdrant)
    job_store = LocalJobStore()
    set_job_store(job_store)

    class _FakeContinuationQueue(QueueBackend):
        def __init__(self) -> None:
            self.messages: list[tuple[dict[str, Any], int]] = []

        def enqueue_ingest(self, payload: dict[str, Any], *, delay_seconds: int = 0) -> str | None:
            self.messages.append((dict(payload), int(delay_seconds)))
            return f"msg-{len(self.messages)}"

        def enqueue_report(self, payload: dict[str, Any]) -> str | None:
            return None

    fake_queue = _FakeContinuationQueue()
    set_queue_backend(fake_queue)

    # Mock embedding provider enforcing a hard 30,000 tokens per minute limit across minute windows
    clock = [600.0]
    minute_usage: dict[int, int] = {}

    class _Mock30kTPMProvider(EmbeddingProvider):
        dimension = 16

        def embed_documents(
            self,
            texts: list[str],
            *,
            deadline_monotonic: float | None = None,
            on_rate_wait: Any | None = None,
        ) -> list[list[float]]:
            est = max(1, int(sum(len(t) for t in texts) / 3.5))
            bucket = int(clock[0] // 60)
            used = minute_usage.get(bucket, 0)
            if used + est > 30000:
                if deadline_monotonic is not None and clock[0] + 60.0 > deadline_monotonic:
                    if on_rate_wait is not None:
                        on_rate_wait(60.0)
                    raise RateLimitBudgetTimeoutError(60.0, "429 RESOURCE_EXHAUSTED retryDelay: 60s")
                clock[0] += 60.0
                bucket = int(clock[0] // 60)
            minute_usage[bucket] = minute_usage.get(bucket, 0) + est
            return [[0.25] * 16 for _ in texts]

    async def _fake_active_emb(_db: Any = None) -> EmbeddingProvider:
        return _Mock30kTPMProvider()

    # Build ~40,000+ token synthetic 60-page PDF (~2,500 chars per page = ~150k chars / 3.5)
    filler_lines = [
        f"Line {ln} architectural telemetry verification protocol benchmark dataset module."
        for ln in range(1, 32)
    ]
    filler_block = "\n".join(filler_lines)
    pages_txt = [f"Section {i} Report\nUnique page {i} narrative.\n{filler_block}" for i in range(1, 61)]
    pdf_bytes = _make_fake_pdf_bytes(pages_txt)

    owner = User(
        email=f"large-{uuid.uuid4().hex[:8]}@example.com",
        name="Tester",
        hashed_password="hash",
        role="employee",
        department="Engineering",
        is_active=True,
    )
    db_session.add(owner)
    await db_session.flush()

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=owner.id,
        filename="synthetic_60_page.pdf",
        mime="application/pdf",
        size=len(pdf_bytes),
        storage_key=f"uploads/{owner.id}/{doc_id}/synthetic_60_page.pdf",
        status="queued",
        stage="queued",
        progress_percent=0,
        visibility="private",
        department="Engineering",
    )
    db_session.add(doc)
    await db_session.commit()

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.services import storage

    test_factory = async_sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr("app.services.ingestion.pipeline.get_session_factory", lambda: test_factory)
    monkeypatch.setattr(storage, "download_bytes", lambda _key: pdf_bytes)
    monkeypatch.setattr("app.services.retrieval.vector_store.get_active_embedding_provider", _fake_active_emb)
    monkeypatch.setenv("CONTEXTUAL_RETRIEVAL", "false")
    monkeypatch.setenv("GEMINI_EMBED_BATCH_SIZE", "20")
    get_settings.cache_clear()

    try:
        # Run with short deadline (=clock[0] + 10s so 2nd minute overflows -> triggers continuation)
        outcome = await ingest_document(
            str(doc_id),
            continuation=0,
            deadline_monotonic=clock[0] + 10.0,
        )
        # Assert continuation was triggered on overflow, then completes on resume
        assert outcome == "continued"
        assert len(fake_queue.messages) == 1
        cont_payload, delay = fake_queue.messages[0]
        assert delay == 60
        assert cont_payload["continuation"] == 1

        db_session.expire_all()
        await db_session.refresh(doc)
        assert doc.status == "processing"
        assert doc.error is None

        # Advance clock past DelaySeconds and finish remaining batches cleanly
        clock[0] += 65.0
        outcome2 = await ingest_document(
            str(doc_id),
            continuation=cont_payload["continuation"],
            deadline_monotonic=clock[0] + 300.0,
        )
        assert outcome2 == "indexed"

        db_session.expire_all()
        db_row = (await db_session.execute(select(Document).where(Document.id == doc_id))).scalar_one()
        assert db_row.status == "indexed"
        assert db_row.error is None
        assert db_row.page_count == 60
        assert get_qdrant_client().count(collection_name=get_settings().QDRANT_COLLECTION).count >= 60
    finally:
        monkeypatch.delenv("CONTEXTUAL_RETRIEVAL", raising=False)
        monkeypatch.delenv("GEMINI_EMBED_BATCH_SIZE", raising=False)
        get_settings.cache_clear()
        set_queue_backend(None)
        set_job_store(None)
        set_qdrant_client(None)
