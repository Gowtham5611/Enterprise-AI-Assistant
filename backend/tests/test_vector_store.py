"""Tests for M3: embeddings, Qdrant dense+sparse vector store, and permission filtering."""

import uuid
from unittest.mock import patch

import pytest
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.services.ingestion.chunker import DocumentChunk
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider, encode_sparse_bm25
from app.services.retrieval.vector_store import (
    delete_document_vectors,
    search_dense,
    search_sparse,
    set_qdrant_client,
    upsert_document_chunks,
)


@pytest.mark.asyncio
async def test_qdrant_upsert_permission_search_and_delete(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    provider = HashFallbackEmbeddingProvider(dimension=384)

    admin = seed_test_users["admin"]
    manager = seed_test_users["manager"]  # Finance
    employee = seed_test_users["employee"]  # HR

    hr_doc_id = uuid.uuid4()
    fin_doc_id = uuid.uuid4()

    hr_chunks = [
        DocumentChunk(
            document_id=str(hr_doc_id),
            filename="HR_Policy.pdf",
            page=2,
            section_title="Leave Policy",
            chunk_index=0,
            text="Employees receive 24 paid leaves per calendar year.",
            department="HR",
            visibility="company",
            allowed_roles=[],
            owner_id=str(admin.id),
        )
    ]
    fin_chunks = [
        DocumentChunk(
            document_id=str(fin_doc_id),
            filename="Salary_Report.xlsx",
            page=1,
            section_title="Salaries",
            chunk_index=0,
            text="Executive salary total is 1200000 USD.",
            department="Finance",
            visibility="department",
            allowed_roles=[],
            owner_id=str(manager.id),
        )
    ]

    with patch(
        "app.services.retrieval.vector_store.get_active_embedding_provider",
        return_value=provider,
    ):
        assert await upsert_document_chunks(db_session, hr_doc_id, hr_chunks) == 1
        assert await upsert_document_chunks(db_session, fin_doc_id, fin_chunks) == 1

    # Employee asks about salary -> must NOT retrieve Finance chunk
    q_vec = provider.embed_query("Executive salary total USD")
    emp_dense = search_dense(employee, q_vec, limit=10)
    assert all(hit.document_id != str(fin_doc_id) for hit in emp_dense)

    # Manager (Finance) CAN retrieve Finance chunk
    mgr_dense = search_dense(manager, q_vec, limit=10)
    assert any(hit.document_id == str(fin_doc_id) for hit in mgr_dense)

    # Sparse BM25 search also enforces permissions
    sp_idx, sp_val = encode_sparse_bm25(["paid leaves"])[0]
    emp_sparse = search_sparse(employee, sp_idx, sp_val, limit=10)
    assert any(hit.document_id == str(hr_doc_id) for hit in emp_sparse)

    # Delete removes vectors
    await delete_document_vectors(hr_doc_id)
    emp_after = search_dense(employee, provider.embed_query("24 paid leaves"), limit=10)
    assert all(hit.document_id != str(hr_doc_id) for hit in emp_after)

    set_qdrant_client(None)
