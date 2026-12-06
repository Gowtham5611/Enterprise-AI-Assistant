"""Tests for M6: sandbox safety, LangGraph agent routing, research API, and DOCX/PDF export."""

import uuid
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User
from app.services.agents.sandbox import execute_in_sandbox
from app.services.agents.supervisor import choose_next_node, should_use_agent_mode
from app.services.ingestion.chunker import DocumentChunk
from app.services.reports.exporter import export_report_docx, export_report_pdf
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import set_qdrant_client, upsert_document_chunks


def test_sandbox_allows_safe_math_and_blocks_unsafe_code() -> None:
    ok = execute_in_sandbox("import math\nresult = {'growth': round((150 - 100) / 100 * 100, 2)}")
    assert ok.success is True
    assert ok.result == {"growth": 50.0}

    blocked_import = execute_in_sandbox("import os\nresult = os.listdir('.')")
    assert blocked_import.success is False
    assert "not allowed" in (blocked_import.error or "")

    blocked_open = execute_in_sandbox("f = open('/etc/passwd')\nresult = f.read()")
    assert blocked_open.success is False
    assert "forbidden" in (blocked_open.error or "")

    timeout_res = execute_in_sandbox("while True:\n    pass", timeout_seconds=1)
    assert timeout_res.success is False
    assert "timed out" in (timeout_res.error or "")


def test_supervisor_routing_and_exporters() -> None:
    assert should_use_agent_mode("Analyze the annual report and summarize revenue growth") is True
    assert should_use_agent_mode("How many paid leaves?") is False

    assert choose_next_node(task="Analyze revenue growth", completed_steps=[], iteration=1, max_iterations=8) == "research"
    assert choose_next_node(task="Analyze revenue growth", completed_steps=["research"], iteration=2, max_iterations=8) == "doc_analysis"
    assert choose_next_node(task="Analyze revenue growth", completed_steps=["research", "doc_analysis"], iteration=3, max_iterations=8) == "data_analysis"
    assert choose_next_node(task="Analyze revenue growth", completed_steps=["research", "doc_analysis", "data_analysis"], iteration=4, max_iterations=8) == "report"
    assert choose_next_node(task="Analyze revenue growth", completed_steps=["research", "doc_analysis", "data_analysis", "report"], iteration=5, max_iterations=8) == "END"

    docx_bytes = export_report_docx("Annual Report", "# Summary\n- Revenue grew 50%")
    assert docx_bytes[:2] == b"PK"

    pdf_bytes = export_report_pdf("Annual Report", "# Summary\nRevenue grew 50%")
    assert pdf_bytes[:4] == b"%PDF"


@pytest.mark.asyncio
async def test_agent_run_and_report_download(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]
    doc_id = uuid.uuid4()

    chunks = [
        DocumentChunk(
            document_id=str(doc_id),
            filename="Annual_Report.pdf",
            page=1,
            section_title="Revenue",
            chunk_index=0,
            text="Year 2023 revenue: 1000000. Year 2024 revenue: 1250000.",
            department="Finance",
            visibility="company",
            allowed_roles=[],
            owner_id=str(admin.id),
        )
    ]

    with patch(
        "app.services.retrieval.vector_store.get_active_embedding_provider",
        return_value=provider,
    ):
        await upsert_document_chunks(db_session, doc_id, chunks)

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!"},
    )
    token = login.json()["tokens"]["access_token"]

    settings = get_settings()
    orig = settings.LLM_PROVIDER
    settings.LLM_PROVIDER = "mock"
    try:
        with patch(
            "app.services.retrieval.hybrid.get_active_embedding_provider",
            return_value=provider,
        ):
            res = await client.post(
                "/api/v1/agents/run",
                headers={"Authorization": f"Bearer {token}"},
                json={"task": "Analyze the annual report and compute revenue growth", "stream": False},
            )
            assert res.status_code == 200
            run = res.json()
            assert run["status"] == "completed"
            assert run["result"]["computed"]["growth_pct"] == 25.0
            assert "growth_pct" in run["result"]["code"]
            run_id = run["id"]

            # Download DOCX and PDF
            docx_res = await client.get(
                f"/api/v1/reports/{run_id}/download?format=docx",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert docx_res.status_code == 200
            assert docx_res.content[:2] == b"PK"

            pdf_res = await client.get(
                f"/api/v1/reports/{run_id}/download?format=pdf",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert pdf_res.status_code == 200
            assert pdf_res.content[:4] == b"%PDF"
    finally:
        settings.LLM_PROVIDER = orig
        set_qdrant_client(None)
