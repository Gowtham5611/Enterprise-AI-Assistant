"""Unit tests for answer quality upgrades: query classifier, placeholders, cards, data extraction, fallbacks."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.services.agents.data_analysis import (
    run_data_analysis_agent,
    validate_extracted_metrics,
)
from app.services.ingestion.cards import verify_card_against_pages
from app.services.ingestion.chunker import detect_placeholder_chunk
from app.services.ingestion.parsers import ParsedPage, _sort_blocks_reading_order
from app.services.llm.provider import MockLLMProvider, get_llm_provider
from app.services.retrieval.hybrid import reciprocal_rank_fusion
from app.services.retrieval.query_rewrite import classify_query
from app.services.retrieval.vector_store import RetrievedChunk


def test_query_classifier_categories() -> None:
    assert classify_query("Who is the guide for FedSecureAI?") == "factoid_metadata"
    assert classify_query("List all models used in FedSecureAI") == "list_summary"
    assert classify_query("What is the F1 score and threshold?") == "numeric_metric"
    assert classify_query("Compare the IEEE and Taylor & Francis papers") == "comparison"


def test_placeholder_detection_and_downweighting() -> None:
    assert detect_placeholder_chunk("Submitted under guidance of [Guide Name], USN 1BM*******")
    assert detect_placeholder_chunk("Student Name 1 and Student Name 2")
    assert not detect_placeholder_chunk("Guided by Dr. Vinutha H, Dept. of AI & ML, 1BM23AI071")

    ph_chunk = RetrievedChunk(
        chunk_id="1",
        document_id="d1",
        filename="FINAL_REPORT.pdf",
        page=3,
        section_title="Declaration",
        chunk_index=1,
        text="Guide: [Guide Name], Student Name 1",
        score=0.9,
        department="Engineering",
        visibility="org",
        is_placeholder=True,
    )
    real_chunk = RetrievedChunk(
        chunk_id="2",
        document_id="d1",
        filename="FINAL_REPORT.pdf",
        page=2,
        section_title="Certificate",
        chunk_index=2,
        text="Guided by Dr. Vinutha H",
        score=0.8,
        department="Engineering",
        visibility="org",
        chunk_type="card",
        is_placeholder=False,
    )
    fused = reciprocal_rank_fusion([[ph_chunk, real_chunk]], query_type="factoid_metadata")
    assert fused[0].chunk_id == "2"


def test_document_card_span_verification() -> None:
    pages = [
        ParsedPage(
            page_number=1,
            text="FedSecureAI: A Distributed ML Framework. Faculty Guide: Dr. Vinutha H.",
        )
    ]
    raw_card = {
        "title": {"value": "FedSecureAI", "page": 1, "quote": "FedSecureAI: A Distributed ML Framework"},
        "guide_supervisor": {"value": "Dr. Vinutha H", "page": 1, "quote": "Faculty Guide: Dr. Vinutha H"},
        "authors": {"value": "Hallucinated Person", "page": 1, "quote": "not in the text at all"},
        "institution": {"value": "[College Name]", "page": 1, "quote": "[College Name]"},
    }
    verified = verify_card_against_pages(raw_card, pages)
    assert verified["title"]["value"] == "FedSecureAI"
    assert verified["guide_supervisor"]["value"] == "Dr. Vinutha H"
    assert verified["authors"]["value"] == "not stated"
    assert verified["institution"]["value"] == "not stated"


@pytest.mark.asyncio
async def test_data_analysis_rejects_years_and_missing_revenue() -> None:
    snippets = [
        "[FINAL_REPORT.pdf, p.1] Compiled November 17, 2026. FedSecureAI AML Detection.",
        "[FINAL_REPORT.pdf, p.6] Threshold theta* = 0.3378 achieved 99.33% precision.",
    ]
    bad = validate_extracted_metrics(
        [
            {"metric": "revenue", "entity": "FedSecureAI", "period": "2026", "value": 2026, "unit": "USD", "page": 1, "quote": "Compiled November 17, 2026"},
            {"metric": "revenue", "entity": "FedSecureAI", "period": "2025", "value": 999, "unit": "USD", "page": 1, "quote": "ungrounded quote"},
        ],
        snippets,
        task="Compute revenue growth",
    )
    assert bad == []

    res = await run_data_analysis_agent("Compute 2026 revenue growth", snippets, MockLLMProvider())
    assert res["skipped"] is True
    assert res["reason"] == "No revenue figures found in the selected documents."
    assert res["result"] is None


def test_allow_local_fallbacks_false_blocks_mock_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_FALLBACKS", "false")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="LLM not available"):
            get_llm_provider()
    finally:
        monkeypatch.setenv("ALLOW_LOCAL_FALLBACKS", "true")
        get_settings.cache_clear()


def test_two_column_block_sorting() -> None:
    blocks = [
        (320, 100, 580, 200, "Right col 1", 0, 0),
        (30, 100, 280, 200, "Left col 1", 1, 0),
        (30, 220, 280, 320, "Left col 2", 2, 0),
        (320, 220, 580, 320, "Right col 2", 3, 0),
        (30, 20, 580, 80, "Full Title", 4, 0),
    ]
    ordered = _sort_blocks_reading_order(blocks, page_width=612.0)
    assert ordered == ["Full Title", "Left col 1", "Left col 2", "Right col 1", "Right col 2"]
