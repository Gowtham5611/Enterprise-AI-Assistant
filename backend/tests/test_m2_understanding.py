"""Milestone 2 tests: page records, verbatim KV extraction, glossary, fuzzy matching, coverage."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import fitz
import pytest
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, User
from app.services.ingestion.kv_extractor import (
    build_and_save_glossary,
    build_page_kv_table_chunks,
    expand_query_with_glossary,
    extract_identifiers,
    extract_kv_records,
    fuzzy_token_score,
)
from app.services.ingestion.parsers import ParsedPage
from app.services.ingestion.pipeline import ingest_document
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import set_qdrant_client


@pytest.mark.asyncio
async def test_identifier_kv_glossary_and_fuzzy_matching() -> None:
    pages = [
        ParsedPage(
            page_number=1,
            text=(
                "FedSecureAI: Federated Anti-Money Laundering\n"
                "University Seat Number (USN): 1BM23AI067\n"
                "Eshan Gowda D K (1BM23AI067) - eshan@bmsce.ac.in\n"
                "Guide: Dr. Vinutha H\n"
            ),
            tables=["Metric | Value\nPR-AUC | 0.4760"],
        )
    ]

    # Identifiers preserved intact
    assert "1bm23ai067" in extract_identifiers("give the usn 1bm23ai067")
    assert "eshan@bmsce.ac.in" in extract_identifiers("email eshan@bmsce.ac.in")

    # Document-derived glossary expands USN <-> University Seat Number
    glossary = build_and_save_glossary(pages)
    assert "usn" in glossary
    expanded = expand_query_with_glossary("what is the usn of Eshan")
    assert "university seat number" in expanded.lower()

    # Fuzzy name matching finds Eshan Gowda despite typo
    assert fuzzy_token_score("eshan gowA 1bm23ai067", pages[0].text) > 0.4

    # KV extraction verifies verbatim quotes and builds page/table/kv chunks
    records = await extract_kv_records(pages, llm=None)
    assert any("1bm23ai067" in r["value"].lower() for r in records)

    extra, counts = await build_page_kv_table_chunks(
        pages,
        document_id="doc-1",
        filename="Paper.pdf",
        department="Engineering",
        visibility="private",
        allowed_roles=[],
        owner_id="user-1",
        start_chunk_index=0,
        llm=None,
    )
    types = {c.chunk_type for c in extra}
    assert {"page", "table", "kv"} <= types
    assert counts["pages"] == 1
    assert counts["tables"] == 1
    assert counts["kv_records"] >= 1


@pytest.mark.asyncio
async def test_ingestion_populates_coverage_report(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    set_qdrant_client(QdrantClient(":memory:"))
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]

    pdf = fitz.open()
    p1 = pdf.new_page()
    p1.insert_text((50, 80), "Eshan Gowda D K (1BM23AI067)\nGuide: Dr. Vinutha H")
    pdf_bytes = pdf.tobytes()

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="Coverage_Test.pdf",
        mime="application/pdf",
        size=len(pdf_bytes),
        status="queued",
        stage="queued",
        progress_percent=0,
        visibility="private",
        department="Engineering",
        tags=[],
        folder="/",
        storage_key=f"{admin.id}/{doc_id}/Coverage_Test.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    class _Ctx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _Ctx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=pdf_bytes),
        patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider),
    ):
        await ingest_document(str(doc_id))

    await db_session.refresh(doc)
    assert doc.status == "indexed"
    assert doc.coverage_report is not None
    assert doc.coverage_report["pages"] == 1
    assert doc.coverage_report["chunks"] >= 2
    assert doc.coverage_report["kv_records"] >= 1
