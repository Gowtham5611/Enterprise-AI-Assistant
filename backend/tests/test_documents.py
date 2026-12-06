"""Tests for M2: parsers, chunker, document permissions, and document API endpoints."""

import io
import uuid
from unittest.mock import MagicMock, patch

import fitz
import openpyxl
import pytest
from docx import Document as DocxDocument
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, DocumentAccess, User
from app.services.ingestion.chunker import chunk_pages
from app.services.ingestion.parsers import ParsedPage, parse_document
from app.services.permissions import can_access_document


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    return doc.tobytes()


def _make_docx_bytes() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Project Overview", level=1)
    doc.add_paragraph("This project delivers enterprise search.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Accuracy"
    table.cell(1, 1).text = "95%"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Salaries"
    ws.append(["Employee", "Salary"])
    ws.append(["Alice", 120000])
    ws.append(["Bob", 95000])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_csv_bytes() -> bytes:
    return b"Quarter,Revenue\nQ1,100\nQ2,150\n"


def test_parsers_all_formats() -> None:
    pdf_pages = parse_document(_make_pdf_bytes("24 paid leaves per year"), "HR.pdf", "application/pdf")
    assert len(pdf_pages) == 1
    assert "24 paid leaves" in pdf_pages[0].text

    docx_pages = parse_document(_make_docx_bytes(), "Report.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert any("Project Overview" in (p.section_title or "") for p in docx_pages)
    assert any("Metric: Accuracy | Value: 95%" in p.text for p in docx_pages)

    xlsx_pages = parse_document(_make_xlsx_bytes(), "Salary.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert len(xlsx_pages) == 1
    assert "Employee: Alice | Salary: 120000" in xlsx_pages[0].text

    csv_pages = parse_document(_make_csv_bytes(), "rev.csv", "text/csv")
    assert "Quarter: Q1 | Revenue: 100" in csv_pages[0].text

    md_pages = parse_document(b"# Policy\nEmployees get 24 paid leaves.", "notes.md", "text/markdown")
    assert md_pages[0].section_title == "Policy"


def test_chunker_never_splits_table_row_midway() -> None:
    rows = [f"Row {i}: Employee_{i} | Department: Finance | Salary: {50000 + i}" for i in range(120)]
    pages = [ParsedPage(page_number=1, text="\n".join(rows), section_title="Salaries")]
    chunks = chunk_pages(
        pages,
        document_id="doc-1",
        filename="Salary.xlsx",
        department="Finance",
        visibility="department",
        allowed_roles=[],
        owner_id="user-1",
        target_tokens=150,
        overlap_tokens=30,
    )
    assert len(chunks) > 1
    for c in chunks:
        for line in c.text.splitlines():
            if line.startswith("[Salary.xlsx |"):
                continue
            assert line.startswith("Row ")
            assert "Salary:" in line


@pytest.mark.asyncio
async def test_permission_enforcement(db_session: AsyncSession, seed_test_users: dict[str, User]) -> None:
    admin = seed_test_users["admin"]
    manager = seed_test_users["manager"]  # Finance
    employee = seed_test_users["employee"]  # HR

    private_doc = Document(
        id=uuid.uuid4(),
        owner_id=manager.id,
        filename="mgr_private.txt",
        mime="text/plain",
        size=10,
        status="indexed",
        visibility="private",
        department="Finance",
        tags=[],
        folder="/",
        storage_key="k1",
    )
    dept_doc = Document(
        id=uuid.uuid4(),
        owner_id=manager.id,
        filename="Salary_Report.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size=10,
        status="indexed",
        visibility="department",
        department="Finance",
        tags=[],
        folder="/",
        storage_key="k2",
    )
    company_doc = Document(
        id=uuid.uuid4(),
        owner_id=admin.id,
        filename="HR_Policy.pdf",
        mime="application/pdf",
        size=10,
        status="indexed",
        visibility="company",
        department="HR",
        tags=[],
        folder="/",
        storage_key="k3",
    )
    custom_doc = Document(
        id=uuid.uuid4(),
        owner_id=admin.id,
        filename="Exec_Plan.pdf",
        mime="application/pdf",
        size=10,
        status="indexed",
        visibility="custom_roles",
        department="HR",
        tags=[],
        folder="/",
        storage_key="k4",
        access_entries=[DocumentAccess(role="manager")],
    )

    assert can_access_document(employee, private_doc) is False
    assert can_access_document(employee, dept_doc) is False
    assert can_access_document(manager, dept_doc) is True
    assert can_access_document(employee, company_doc) is True
    assert can_access_document(employee, custom_doc) is False
    assert can_access_document(manager, custom_doc) is True
    assert can_access_document(admin, private_doc) is True


@pytest.mark.asyncio
async def test_document_upload_list_preview_delete_api(
    client: AsyncClient,
    seed_test_users: dict[str, User],
) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "manager@company.com", "password": "Manager123!"},
    )
    mgr_token = login.json()["tokens"]["access_token"]

    emp_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@company.com", "password": "Employee123!"},
    )
    emp_token = emp_login.json()["tokens"]["access_token"]

    with (
        patch("app.api.documents.storage.upload_bytes") as mock_upload,
        patch("app.api.documents.storage.delete_object") as mock_del,
        patch("app.api.documents._ensure_worker_ready"),
        patch("app.api.documents._enqueue_ingestion") as mock_delay,
    ):
        mock_upload.return_value = "key"
        mock_delay.return_value = MagicMock()

        res = await client.post(
            "/api/v1/documents/upload",
            headers={"Authorization": f"Bearer {mgr_token}"},
            data={"visibility": "department", "folder": "/finance", "tags": "salary,2026"},
            files=[("files", ("../Salary_Report.xlsx", _make_xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
        )
        assert res.status_code == 201
        uploaded = res.json()[0]
        assert uploaded["filename"] == "Salary_Report.xlsx"
        assert uploaded["status"] == "queued"
        doc_id = uploaded["id"]

        # Manager sees it
        mgr_list = await client.get(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {mgr_token}"},
        )
        assert mgr_list.status_code == 200
        assert mgr_list.json()["total"] == 1

        # HR employee cannot see Finance department document
        emp_list = await client.get(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {emp_token}"},
        )
        assert emp_list.status_code == 200
        assert emp_list.json()["total"] == 0

        emp_get = await client.get(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": f"Bearer {emp_token}"},
        )
        assert emp_get.status_code == 403

        # Manager can delete
        del_res = await client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": f"Bearer {mgr_token}"},
        )
        assert del_res.status_code == 200
        mock_del.assert_called_once()
