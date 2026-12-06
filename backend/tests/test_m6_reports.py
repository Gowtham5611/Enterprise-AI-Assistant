"""Milestone 6 tests: verify DOCX and PDF exports render real tables and zero raw markdown."""

from __future__ import annotations

import io

import fitz
from docx import Document as DocxDocument

from app.services.reports.exporter import export_report_docx, export_report_pdf

SAMPLE_REPORT_MD = """# Executive Summary
**FedSecureAI** achieves strong **PR-AUC** on IBM HI-Small [FINAL_REPORT.pdf, 44].

## Key Findings
- **Hybrid Ensemble** achieves `0.4760` PR-AUC and `0.9555` ROC-AUC [FINAL_REPORT.pdf, 44].
- *FedAvg* outperforms FedProx (`0.4107` vs `0.2697`) [FINAL_RESEARCH_PAPER_IEEE.pdf, 5].

## Evidence Table
| Model | PR-AUC | ROC-AUC | Source |
| --- | --- | --- | --- |
| Hybrid Ensemble | 0.4760 | 0.9555 | FINAL_REPORT.pdf p.44 |
| Centralized LSTM | 0.4771 | 0.9354 | IEEE.pdf p.6 |
"""


def test_docx_export_renders_tables_and_strips_raw_markdown() -> None:
    docx_bytes = export_report_docx("FedSecureAI Research Report", SAMPLE_REPORT_MD)
    doc = DocxDocument(io.BytesIO(docx_bytes))
    assert len(doc.tables) == 1
    assert len(doc.tables[0].rows) == 3
    assert doc.tables[0].cell(1, 0).text == "Hybrid Ensemble"

    all_text = "\n".join(p.text for p in doc.paragraphs)
    for bad in ("**", "|", "##"):
        assert bad not in all_text


def test_pdf_export_renders_cleanly_with_page_numbers() -> None:
    pdf_bytes = export_report_pdf("FedSecureAI Research Report", SAMPLE_REPORT_MD)
    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
        assert len(pdf) >= 1
        text = "\n".join(page.get_text("text") for page in pdf)
    assert "Hybrid Ensemble" in text
    assert "0.4760" in text
    assert "Page 1" in text
    for bad in ("**", "|", "##"):
        assert bad not in text
