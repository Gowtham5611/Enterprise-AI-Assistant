"""Tests for Phase 4: chat attachments, visual citations, CSV table export, answer modes & verification."""

from __future__ import annotations

import io
import json
import uuid
from unittest.mock import patch

import fitz  # PyMuPDF
import pytest
from httpx import AsyncClient
from PIL import Image
from qdrant_client import QdrantClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Document, User
from app.services import storage
from app.services.ingestion.vision import (
    VisionExtractionResult,
    VisionProvider,
    clear_vision_cache,
    set_vision_provider,
)
from app.services.retrieval.embed_limiter import set_vision_rate_limiter
from app.services.retrieval.vector_store import set_qdrant_client


def _png_bytes(width: int = 120, height: int = 80, color: str = "navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _pdf_bytes(text: str = "Quarterly EBITDA was 14.2M USD.") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 120), text, fontsize=14)
    raw = doc.tobytes()
    doc.close()
    return raw


def _parse_sse(raw: str) -> dict[str, list[dict]]:
    events: dict[str, list[dict]] = {}
    current_event = "message"
    for line in raw.splitlines():
        if line.startswith("event: "):
            current_event = line[len("event: ") :].strip()
        elif line.startswith("data: "):
            try:
                data = json.loads(line[len("data: ") :])
            except Exception:
                data = {"raw": line[len("data: ") :]}
            events.setdefault(current_event, []).append(data)
    return events


@pytest.mark.asyncio
async def test_chat_attachments_upload_ask_and_promote(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    get_settings.cache_clear()
    qdrant = QdrantClient(":memory:")
    set_qdrant_client(qdrant)
    clear_vision_cache()

    class AttachmentMockVision(VisionProvider):
        model_name = "mock-att-vision"

        def analyze_image(
            self,
            image_bytes: bytes,
            *,
            mime_type: str = "image/webp",
            context_hint: str = "",
            deadline_monotonic: float | None = None,
            on_rate_wait=None,
        ) -> VisionExtractionResult:
            return VisionExtractionResult(
                ocr_text="Rack temperature alarm threshold is 78 C.",
                description="Server rack thermal chart peaking at 78 C",
                confidence=0.92,
            )

    set_vision_provider(AttachmentMockVision())

    try:
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": seed_test_users["admin"].email, "password": "Admin123!"},
        )
        hdr = {"Authorization": f"Bearer {login_res.json()['tokens']['access_token']}"}

        # 1. Oversized upload-url request (>5 MB) is rejected
        bad_req = await client.post(
            "/api/v1/chat/attachments/upload-url",
            headers=hdr,
            json={
                "filename": "too_big.png",
                "content_type": "image/png",
                "size_bytes": 6 * 1024 * 1024,
            },
        )
        assert bad_req.status_code == 413

        # 2. Multipart upload succeeds and returns storage_key under uploads/chat/<user_id>/
        up = await client.post(
            "/api/v1/chat/attachments/upload",
            headers=hdr,
            files={"file": ("thermal.png", _png_bytes(), "image/png")},
        )
        assert up.status_code == 201
        att = up.json()
        assert att["storage_key"].startswith(f"uploads/chat/{seed_test_users['admin'].id}/")

        # 3. Chat referencing >3 attachments is rejected by schema validation (422)
        four_atts = [
            {"storage_key": att["storage_key"], "filename": f"a{i}.png"} for i in range(4)
        ]
        too_many = await client.post(
            "/api/v1/chat",
            headers=hdr,
            json={"question": "Compare all images", "attachments": four_atts},
        )
        assert too_many.status_code == 422

        # 4. Ask with attachment -> vision extracts details & answer cites attachment
        chat_res = await client.post(
            "/api/v1/chat",
            headers=hdr,
            json={
                "question": "What is the rack temperature alarm threshold in the attached image?",
                "attachments": [
                    {
                        "storage_key": att["storage_key"],
                        "filename": att["filename"],
                        "mime_type": att["mime_type"],
                    }
                ],
                "answer_mode": "ground_only",
            },
        )
        assert chat_res.status_code == 200
        events = _parse_sse(chat_res.text)
        cites = events.get("citations", [{}])[0].get("citations", [])
        assert any(c.get("source_type") == "attachment" and c.get("filename") == "thermal.png" for c in cites)
        done_payload = events["done"][0]
        assert done_payload["verification_status"] in {"verified", "partially_verified", "unverified"}

        # 5. Promote attachment to KB document
        with (
            patch("app.api.documents._ensure_worker_ready"),
            patch("app.api.documents._enqueue_ingestion"),
        ):
            promo = await client.post(
                "/api/v1/chat/attachments/promote",
                headers=hdr,
                json={"storage_key": att["storage_key"], "filename": "thermal.png"},
            )
            assert promo.status_code == 201
            assert promo.json()["folder"] == "/chat-attachments"
    finally:
        set_vision_provider(None)
        set_vision_rate_limiter(None)
        set_qdrant_client(None)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_visual_citation_preview_rbac_and_csv_table_export(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_test_users: dict[str, User],
) -> None:
    admin = seed_test_users["admin"]
    employee = seed_test_users["employee"]

    doc_id = uuid.uuid4()
    pdf_data = _pdf_bytes("Executive Q3 Revenue Table")
    key = f"uploads/{admin.id}/{doc_id}/report.pdf"
    storage.upload_bytes(key, pdf_data, "application/pdf")

    doc = Document(
        id=doc_id,
        owner_id=admin.id,
        filename="report.pdf",
        mime="application/pdf",
        size=len(pdf_data),
        status="indexed",
        visibility="private",
        department="Executive",
        tags=[],
        folder="/",
        storage_key=key,
        page_count=1,
        extracted_pages=[
            {
                "page": 1,
                "text": "Quarter | Revenue\n--- | ---\nQ3 | 12.4M",
                "tables": [
                    {
                        "title": "Revenue Summary",
                        "headers": ["Quarter", "Revenue"],
                        "rows": [["Q3", "12.4M"], ["Q4", "15.1M"]],
                    }
                ],
            }
        ],
    )
    db_session.add(doc)
    await db_session.commit()

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "Admin123!"},
    )
    admin_hdr = {"Authorization": f"Bearer {admin_login.json()['tokens']['access_token']}"}

    emp_login = await client.post(
        "/api/v1/auth/login",
        json={"email": employee.email, "password": "Employee123!"},
    )
    emp_hdr = {"Authorization": f"Bearer {emp_login.json()['tokens']['access_token']}"}

    # Owner gets page preview URL + renders WebP image
    prev = await client.get(f"/api/v1/documents/{doc_id}/pages/1/preview", headers=admin_hdr)
    assert prev.status_code == 200
    prev_data = prev.json()
    assert prev_data["page_width"] > 0 and prev_data["page_height"] > 0
    img_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/image", headers=admin_hdr)
    assert img_res.status_code == 200
    assert img_res.headers["content-type"].startswith("image/webp")

    # Unauthorized employee cannot fetch page preview, image, or table CSV export
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/pages/1/preview", headers=emp_hdr)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/pages/1/image", headers=emp_hdr)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/tables/export", headers=emp_hdr)
    ).status_code == 403

    # Owner CSV table export includes AI-extracted notice + structured rows
    csv_res = await client.get(f"/api/v1/documents/{doc_id}/tables/export", headers=admin_hdr)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_text = csv_res.text
    assert "AI-extracted, please verify" in csv_text
    assert "Revenue Summary" in csv_text
    assert "15.1M" in csv_text


@pytest.mark.asyncio
async def test_answer_modes_persistence_and_general_knowledge_labelling(
    client: AsyncClient,
    seed_test_users: dict[str, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    get_settings.cache_clear()
    qdrant = QdrantClient(":memory:")
    set_qdrant_client(qdrant)

    try:
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": seed_test_users["admin"].email, "password": "Admin123!"},
        )
        hdr = {"Authorization": f"Bearer {login_res.json()['tokens']['access_token']}"}

        # With empty index: general_knowledge answers with explicit notice and zero invented citations
        chat_res = await client.post(
            "/api/v1/chat",
            headers=hdr,
            json={
                "question": "What is TLS 1.3 forward secrecy?",
                "answer_mode": "general_knowledge",
            },
        )
        assert chat_res.status_code == 200
        events = _parse_sse(chat_res.text)
        full_tokens = "".join(t.get("token", "") for t in events.get("token", []))
        assert "General knowledge, not from your documents" in full_tokens
        assert events.get("citations", [{}])[0].get("citations") == []
        done = events["done"][0]
        assert done["answer_mode"] == "general_knowledge"
        assert done["verification_status"] == "unverified"
        conv_id = done["conversation_id"]

        # Conversation preserves answer_mode and message stores verification_status
        detail = await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=hdr)
        assert detail.status_code == 200
        detail_json = detail.json()
        assert detail_json["answer_mode"] == "general_knowledge"
        assistant_msgs = [m for m in detail_json["messages"] if m["role"] == "assistant"]
        assert assistant_msgs[-1]["verification_status"] == "unverified"
    finally:
        set_qdrant_client(None)
        get_settings.cache_clear()
