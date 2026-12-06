"""Tests for M3 Contextual Retrieval, M4 Multimodal RAG, M5 GraphRAG, and M6 Text-to-SQL."""

from __future__ import annotations

import io
import uuid

import fitz
import pytest
from PIL import Image

from app.db.models import User
from app.services.graph.knowledge_graph import (
    GRAPH_PATH,
    filter_verified_relations,
    get_permission_filtered_graph,
    save_graph,
)
from app.services.ingestion.chunker import DocumentChunk
from app.services.ingestion.contextual import contextualize_chunks
from app.services.ingestion.multimodal import extract_pdf_figure_chunks
from app.services.ingestion.parsers import ParsedPage
from app.services.llm.provider import MockLLMProvider
from app.services.sql.text_to_sql import (
    execute_readonly_sql,
    list_accessible_datasets,
    register_tabular_dataset,
    validate_select_sql,
)


@pytest.mark.asyncio
async def test_contextual_retrieval_preserves_display_text() -> None:
    chunks = [
        DocumentChunk(
            document_id="doc-1",
            filename="Report.pdf",
            page=2,
            section_title="Methodology",
            chunk_index=0,
            text="[Report.pdf | p.2 | Methodology]\nFedAvg aggregates client weights.",
            department="Engineering",
            visibility="company",
            allowed_roles=[],
            owner_id="u1",
        )
    ]
    out = await contextualize_chunks(chunks, doc_title="FedSecureAI Report", llm=MockLLMProvider())
    assert out[0].text == "[Report.pdf | p.2 | Methodology]\nFedAvg aggregates client weights."
    assert out[0].search_text is not None
    assert "FedSecureAI Report" in out[0].search_text


@pytest.mark.asyncio
async def test_multimodal_pdf_figure_extraction() -> None:
    img = Image.new("RGB", (200, 150), color=(20, 120, 220))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 50), "Figure 1: PR-AUC Comparison Chart")
    page.insert_image(fitz.Rect(72, 70, 300, 250), stream=img_buf.getvalue())
    pdf_bytes = doc.tobytes()

    figs = await extract_pdf_figure_chunks(
        pdf_bytes,
        document_id="test-fig-doc",
        filename="Chart.pdf",
        department="Engineering",
        visibility="company",
        allowed_roles=[],
        owner_id="u1",
        start_chunk_index=5,
        max_figures=4,
    )
    assert len(figs) == 1
    assert figs[0].chunk_type == "figure"
    assert figs[0].page == 1
    assert figs[0].image_path == "/api/v1/documents/test-fig-doc/figures/p1_fig1.png"
    assert figs[0].bbox is not None and len(figs[0].bbox) == 4


def test_graph_evidence_and_permission_filtering(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.graph.knowledge_graph.GRAPH_PATH", tmp_path / "graph.json")
    pages = [ParsedPage(page_number=1, text="FedSecureAI uses LSTM and FedAvg on IBM HI-Small.")]
    nodes, edges = filter_verified_relations(
        [{"name": "FedSecureAI", "type": "Project"}, {"name": "LSTM", "type": "Model"}],
        [
            {
                "source": "FedSecureAI",
                "target": "LSTM",
                "relation": "uses",
                "page": 1,
                "quote": "FedSecureAI uses LSTM",
            },
            {
                "source": "FedSecureAI",
                "target": "FakeModel",
                "relation": "uses",
                "page": 1,
                "quote": "this quote does not exist anywhere",
            },
        ],
        pages,
        document_id="doc-allowed",
        filename="Paper.pdf",
    )
    assert len(edges) == 1
    assert edges[0]["target"] == "lstm"

    save_graph(
        {
            "nodes": nodes + [{"id": "secret", "label": "Secret", "type": "Project", "document_ids": ["doc-secret"]}],
            "edges": edges
            + [
                {
                    "source": "secret",
                    "target": "lstm",
                    "relation": "uses",
                    "document_id": "doc-secret",
                    "filename": "Secret.pdf",
                    "page": 1,
                    "quote": "Secret uses LSTM",
                }
            ],
        }
    )
    filtered = get_permission_filtered_graph({"doc-allowed"})
    assert all(e["document_id"] == "doc-allowed" for e in filtered["edges"])
    assert all(n["id"] != "secret" for n in filtered["nodes"])
    _ = GRAPH_PATH


def test_sql_validator_blocks_injection_and_writes(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.sql.text_to_sql.DATASETS_DB_PATH", tmp_path / "datasets.db")
    monkeypatch.setattr("app.services.sql.text_to_sql.REGISTRY_PATH", tmp_path / "registry.json")

    csv_bytes = b"employee,department,salary,paid_leaves\nAlice,HR,90000,24\nBob,Finance,120000,20\n"
    meta = register_tabular_dataset(
        csv_bytes,
        dataset_id="ds1",
        filename="employees_leaves.csv",
        owner_id="owner-1",
        department="HR",
        visibility="department",
    )
    tbl = meta["table_name"]

    for bad_sql in [
        f"DROP TABLE {tbl}",
        f"DELETE FROM {tbl}",
        f"INSERT INTO {tbl} VALUES ('x','y',1,1)",
        f"SELECT * FROM {tbl}; DROP TABLE {tbl}",
        f"SELECT * FROM {tbl} -- comment",
        "SELECT * FROM unauthorized_table",
        "PRAGMA table_info(ds_1)",
    ]:
        with pytest.raises(ValueError):
            validate_select_sql(bad_sql, {tbl})

    res = execute_readonly_sql(f"SELECT department, AVG(salary) AS avg_sal FROM {tbl} GROUP BY department", {tbl})
    assert len(res["rows"]) == 2
    assert "LIMIT 100" in res["sql"]

    hr_user = User(id=uuid.uuid4(), email="hr@c.com", hashed_password="x", role="employee", department="HR")
    eng_user = User(id=uuid.uuid4(), email="eng@c.com", hashed_password="x", role="employee", department="Engineering")
    assert len(list_accessible_datasets(hr_user)) == 1
    assert len(list_accessible_datasets(eng_user)) == 0
