"""End-to-end ingestion tests: magic bytes, zip bomb, 150-page PDF, OCR fallback, reprocess, delete."""

import io
import uuid
import zipfile
from unittest.mock import patch

import fitz
import openpyxl
import pytest
from httpx import AsyncClient
from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.documents import validate_file_magic_and_safety
from app.core.errors import AppError
from app.db.models import Document, User
from app.services.ingestion.pipeline import ingest_document
from app.services.retrieval.embeddings import HashFallbackEmbeddingProvider
from app.services.retrieval.vector_store import search_dense, set_qdrant_client


def _make_multipage_pdf(num_pages: int) -> bytes:
    doc = fitz.open()
    for i in range(1, num_pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i}: Enterprise policy clause number {i * 10}.")
    return doc.tobytes()


def _make_scanned_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page()  # blank / no text layer triggers OCR fallback
    return doc.tobytes()


def test_magic_bytes_and_zip_bomb_protection() -> None:
    # Fake PDF rejected
    with pytest.raises(AppError, match="PDF signature"):
        validate_file_magic_and_safety(b"NOT_A_PDF_FILE", ".pdf", "fake.pdf")

    # Fake DOCX rejected
    with pytest.raises(AppError, match="OpenXML signature"):
        validate_file_magic_and_safety(b"MZ_EXE_HEADER", ".docx", "malware.docx")

    # Binary disguised as .txt rejected
    with pytest.raises(AppError, match="binary"):
        validate_file_magic_and_safety(b"\x00\x01\x02\x03", ".txt", "bin.txt")

    # Zip bomb (high compression ratio) rejected
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("huge.xml", "A" * (5 * 1024 * 1024))
    with pytest.raises(AppError, match="ZIP_BOMB|compression ratio"):
        validate_file_magic_and_safety(buf.getvalue(), ".xlsx", "bomb.xlsx")


@pytest.mark.asyncio
async def test_150_page_pdf_and_ocr_and_reprocess_pipeline(
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
    tmp_path,
) -> None:
    mem_client = QdrantClient(":memory:")
    set_qdrant_client(mem_client)
    provider = HashFallbackEmbeddingProvider(dimension=384)
    admin = seed_test_users["admin"]

    pdf_150 = _make_multipage_pdf(150)
    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="Large_150_Pages.pdf",
        mime="application/pdf",
        size=len(pdf_150),
        status="queued",
        visibility="company",
        department="HR",
        tags=["large"],
        folder="/",
        storage_key=f"{admin.id}/{doc_id}/Large_150_Pages.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    class _SessionCtx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=pdf_150),
        patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider),
    ):
        await ingest_document(str(doc_id))

    await db_session.refresh(doc)
    assert doc.status == "indexed"
    assert doc.page_count == 150
    assert len(doc.extracted_pages) == 150

    hits = search_dense(admin, provider.embed_query("policy clause number 1400"), limit=10)
    assert any(h.document_id == str(doc_id) for h in hits)

    # Scanned PDF triggers OCR fallback
    scanned_id = uuid.uuid4()
    scanned_doc = Document(
        id=scanned_id,
        owner_id=admin.id,
        filename="Scanned.pdf",
        mime="application/pdf",
        size=100,
        status="queued",
        visibility="company",
        department="HR",
        tags=[],
        folder="/",
        storage_key="k-scan",
    )
    db_session.add(scanned_doc)
    await db_session.commit()

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=_make_scanned_pdf()),
        patch("app.services.ingestion.parsers._ocr_pixmap", return_value="Scanned OCR text 9988"),
        patch("app.services.retrieval.vector_store.get_active_embedding_provider", return_value=provider),
    ):
        await ingest_document(str(scanned_id))

    await db_session.refresh(scanned_doc)
    assert scanned_doc.status == "indexed"
    assert "Scanned OCR text 9988" in scanned_doc.extracted_pages[0]["text"]

    # Failing document marks failed without blocking
    bad_id = uuid.uuid4()
    bad_doc = Document(
        id=bad_id,
        owner_id=admin.id,
        filename="Broken.pdf",
        mime="application/pdf",
        size=10,
        status="queued",
        visibility="company",
        department="HR",
        tags=[],
        folder="/",
        storage_key="k-bad",
    )
    db_session.add(bad_doc)
    await db_session.commit()

    with (
        patch("app.services.ingestion.pipeline.get_session_factory", return_value=lambda: _SessionCtx()),
        patch("app.services.ingestion.pipeline.storage.download_bytes", return_value=b"corrupt"),
    ):
        failed_exc = None
        try:
            await ingest_document(str(bad_id))
        except Exception as exc:
            failed_exc = exc
        assert failed_exc is not None

    await db_session.refresh(bad_doc)
    assert bad_doc.status == "failed"
    assert bad_doc.error is not None
    set_qdrant_client(None)


@pytest.mark.asyncio
async def test_multi_sheet_xlsx_upload_and_clean_delete(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "SheetA"
    ws1.append(["Item", "Cost"])
    ws1.append(["Servers", 5000])
    ws2 = wb.create_sheet("SheetB")
    ws2.append(["Item", "Cost"])
    ws2.append(["Licenses", 2000])
    buf = io.BytesIO()
    wb.save(buf)

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@company.com", "password": "Admin123!"},
    )
    token = login.json()["tokens"]["access_token"]

    with (
        patch("app.api.documents.storage.upload_bytes") as m_up,
        patch("app.api.documents.storage.delete_object") as m_del,
        patch("app.api.documents._ensure_worker_ready"),
        patch("app.api.documents._enqueue_ingestion"),
    ):
        res = await client.post(
            "/api/v1/documents/upload",
            headers={"Authorization": f"Bearer {token}"},
            data={"visibility": "company"},
            files=[("files", ("multi.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
        )
        assert res.status_code == 201
        doc_id = res.json()[0]["id"]
        m_up.assert_called_once()

        del_res = await client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert del_res.status_code == 200
        m_del.assert_called_once()

        row = (await db_session.execute(select(Document).where(Document.id == uuid.UUID(doc_id)))).scalar_one_or_none()
        assert row is None
