"""Tests for M7: MCP tools (permission-aware + logging) and training pipeline scripts."""

import json
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Document, McpToolLog, User
from app.services.ingestion.chunker import DocumentChunk
from app.services.mcp.client import call_mcp_tool, load_mcp_servers
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import set_qdrant_client, upsert_document_chunks
from training.evaluate import evaluate_golden_dataset
from training.finetune_embeddings import finetune_embeddings
from training.finetune_reranker import finetune_reranker
from training.generate_synthetic_qa import generate_from_chunks
from training.mine_hard_negatives import mine_hard_negatives
from training.promote import should_promote


@pytest.mark.asyncio
async def test_mcp_tools_permission_and_audit_logging(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    servers = load_mcp_servers()
    assert any(s["name"] == "enterprise-rag" for s in servers)

    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    provider = HashFallbackEmbeddingProvider(dimension=384)
    manager = seed_test_users["manager"]
    employee = seed_test_users["employee"]

    fin_doc = Document(
        id=uuid.uuid4(),
        owner_id=manager.id,
        filename="Salary_Report.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size=100,
        status="indexed",
        visibility="department",
        department="Finance",
        tags=[],
        folder="/",
        storage_key="k-fin",
        extracted_pages=[{"page": 1, "text": "Executive salary 200000"}],
    )
    db_session.add(fin_doc)
    await db_session.commit()

    chunks = [
        DocumentChunk(
            document_id=str(fin_doc.id),
            filename="Salary_Report.xlsx",
            page=1,
            section_title="Salaries",
            chunk_index=0,
            text="Executive salary 200000 USD.",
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
        await upsert_document_chunks(db_session, fin_doc.id, chunks)

    # Employee cannot get Finance document via MCP
    denied = await call_mcp_tool(
        db_session,
        employee,
        "enterprise-rag",
        "get_document",
        {"document_id": str(fin_doc.id)},
    )
    assert denied["status"] == "error"

    # Calculation tool works via MCP
    calc = await call_mcp_tool(
        db_session,
        employee,
        "enterprise-rag",
        "run_calculation",
        {"code": "result = 24 * 2"},
    )
    assert calc["status"] == "success"
    assert calc["output"]["result"] == 48

    # Both calls logged in mcp_tool_logs
    logs = (await db_session.execute(select(McpToolLog))).scalars().all()
    assert len(logs) == 2

    set_qdrant_client(None)


@pytest.mark.asyncio
async def test_training_pipeline_end_to_end_tiny_dataset(tmp_path: Path) -> None:
    settings = get_settings()
    orig = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    try:
        chunks = [
            {
                "document_id": f"doc-{i}",
                "filename": f"Doc_{i}.pdf",
                "page": 1,
                "text": f"Enterprise policy {i}: Employees receive {20 + i} paid leaves per year in department {i}.",
            }
            for i in range(7)
        ]
        counts = await generate_from_chunks(chunks, output_dir=tmp_path)
        assert counts["train"] >= 1
        assert counts["golden"] >= 1

        mined = mine_hard_negatives(tmp_path / "train.jsonl", tmp_path / "train_mined.jsonl")
        assert mined == counts["train"]

        emb_metrics = finetune_embeddings(
            tmp_path / "train_mined.jsonl",
            tmp_path / "val.jsonl",
            tmp_path / "emb_out",
        )
        assert "recall@5" in emb_metrics

        rerank_metrics = finetune_reranker(
            tmp_path / "train_mined.jsonl",
            tmp_path / "rerank_out",
        )
        assert rerank_metrics["pairs"] >= 1

        report = evaluate_golden_dataset(
            tmp_path / "golden.jsonl",
            tmp_path / "emb_out" / "metrics.json",
        )
        assert report["passed"] is True

        # Promotion gate test
        fake_better = {
            "baseline": {"faithfulness": 0.85, "retrieval_recall_at_5": 0.80, "retrieval_ndcg_at_10": 0.77},
            "candidate": {"faithfulness": 0.85, "retrieval_recall_at_5": 0.85, "retrieval_ndcg_at_10": 0.82},
        }
        assert should_promote(fake_better, min_delta=0.02, max_faith_reg=0.02) is True
        fake_regressed = {
            "baseline": {"faithfulness": 0.85, "retrieval_recall_at_5": 0.80, "retrieval_ndcg_at_10": 0.77},
            "candidate": {"faithfulness": 0.70, "retrieval_recall_at_5": 0.90, "retrieval_ndcg_at_10": 0.90},
        }
        assert should_promote(fake_regressed, min_delta=0.02, max_faith_reg=0.02) is False
        _ = json.dumps(report)
    finally:
        settings.LLM_PROVIDER = orig
