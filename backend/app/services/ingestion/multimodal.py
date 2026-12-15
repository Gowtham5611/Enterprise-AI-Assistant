"""Multimodal extraction across image files, scanned PDF pages, figures/charts, DOCX, and PPTX."""

from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.services import storage
from app.services.ingestion.chunker import DocumentChunk
from app.services.ingestion.images import (
    ALLOWED_IMAGE_EXTENSIONS,
    compute_dhash,
    hamming_distance,
    sanitize_and_render_image,
)
from app.services.ingestion.qr import decode_barcodes_from_image_bytes, qr_codes_to_chunks
from app.services.ingestion.vision import (
    analyze_image_cached,
    classify_vision_source_type,
    vision_result_to_text,
)

logger = get_logger(__name__)

FIGURES_ROOT = Path(__file__).resolve().parents[3] / ".local_storage" / "figures"
_CAPTION_RE = re.compile(r"\b(?:fig(?:ure)?\.?|chart|table|diagram)\s*\d+", re.IGNORECASE)
MIN_EMBEDDED_DIM_PX = 150


@dataclass
class VisualCandidate:
    """Queued visual region or scanned page awaiting vision analysis."""

    item_id: str
    page: int
    kind: str  # "image_doc" | "ocr" | "figure"
    image_key: str
    image_bytes: bytes
    bbox: list[float] | None
    area: float
    near_caption: bool
    caption_hint: str = ""
    dhash: str = ""


@dataclass
class MultimodalOutcome:
    """Combined chunks, page preview metadata, QR stats, and overflow un-analyzed items."""

    chunks: list[DocumentChunk] = field(default_factory=list)
    page_previews: dict[int, dict[str, Any]] = field(default_factory=dict)
    extracted_tables: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    ocr_text_by_page: dict[int, str] = field(default_factory=dict)
    qr_count: int = 0
    vision_items_total: int = 0
    vision_items_analyzed: int = 0
    remaining_items: list[dict[str, Any]] = field(default_factory=list)


def _store_derived_bytes(key: str, data: bytes, content_type: str = "image/webp") -> None:
    """Upload derived visual artifact cleanly via active StorageBackend (S3 or local)."""
    try:
        storage.upload_bytes(key, data, content_type)
    except Exception as exc:
        logger.warning("derived_artifact_store_failed", key=key, error=str(exc))


def _render_webp_from_bytes(
    raw_bytes: bytes, *, max_dim: int = 1280
) -> tuple[bytes, int, int, str]:
    from PIL import Image

    with Image.open(io.BytesIO(raw_bytes)) as im:
        rgb = im.convert("RGB")
        if max(rgb.size) > max_dim:
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        clean = Image.frombytes("RGB", rgb.size, rgb.tobytes())
        dhash = compute_dhash(clean)
        buf = io.BytesIO()
        clean.save(buf, format="WEBP", quality=85, method=4)
        return buf.getvalue(), clean.width, clean.height, dhash


def _extract_archive_media_candidates(
    data: bytes,
    *,
    document_id: str,
    prefix: str,
) -> list[VisualCandidate]:
    """Extract embedded images from DOCX (`word/media/`) or PPTX (`ppt/media/`)."""
    from PIL import Image

    candidates: list[VisualCandidate] = []
    seen_hashes: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            media_names = sorted(
                n
                for n in zf.namelist()
                if n.startswith(prefix)
                and Path(n).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
            )
            for idx, name in enumerate(media_names, start=1):
                raw = zf.read(name)
                try:
                    with Image.open(io.BytesIO(raw)) as im:
                        w, h = im.size
                        if w < MIN_EMBEDDED_DIM_PX or h < MIN_EMBEDDED_DIM_PX:
                            continue
                    webp_bytes, cw, ch, dhash = _render_webp_from_bytes(raw)
                except Exception:
                    continue
                if any(hamming_distance(dhash, prev) <= 6 for prev in seen_hashes):
                    continue
                seen_hashes.append(dhash)
                img_key = f"derived/{document_id}/figures/media_{idx}.webp"
                _store_derived_bytes(img_key, webp_bytes, "image/webp")
                candidates.append(
                    VisualCandidate(
                        item_id=f"media_{idx}",
                        page=idx,
                        kind="figure",
                        image_key=img_key,
                        image_bytes=webp_bytes,
                        bbox=[0.0, 0.0, float(cw), float(ch)],
                        area=float(cw * ch),
                        near_caption=True,
                        caption_hint=Path(name).name,
                        dhash=dhash,
                    )
                )
    except Exception as exc:
        logger.warning("archive_media_extract_failed", error=str(exc))
    return candidates


def _collect_pdf_candidates(
    pdf_bytes: bytes,
    *,
    document_id: str,
    filename: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
) -> tuple[list[VisualCandidate], list[DocumentChunk], dict[int, dict[str, Any]], int]:
    """Render PDF pages cleanly, detect QR codes, scanned pages, and unique embedded figures."""
    import fitz

    candidates: list[VisualCandidate] = []
    qr_chunks: list[DocumentChunk] = []
    page_previews: dict[int, dict[str, Any]] = {}
    raw_fig_items: list[tuple[VisualCandidate, int]] = []
    hash_pages: Counter[str] = Counter()

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        total_pages = len(doc)
        for page_idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=130)
            png_bytes = pix.tobytes("png")
            webp_bytes, pw, ph, _ = _render_webp_from_bytes(png_bytes, max_dim=1400)
            preview_key = f"derived/{document_id}/pages/p{page_idx}.webp"
            _store_derived_bytes(preview_key, webp_bytes, "image/webp")
            page_previews[page_idx] = {
                "preview_image_key": preview_key,
                "page_width": round(float(page.rect.width), 2),
                "page_height": round(float(page.rect.height), 2),
            }

            # Offline QR / barcode decoding across rendered page
            codes = decode_barcodes_from_image_bytes(png_bytes, try_rotations=True)
            if codes:
                scale_x = float(page.rect.width) / max(1.0, float(pix.width))
                scale_y = float(page.rect.height) / max(1.0, float(pix.height))
                for c in codes:
                    if c.bbox and len(c.bbox) == 4:
                        c.bbox = [
                            round(c.bbox[0] * scale_x, 1),
                            round(c.bbox[1] * scale_y, 1),
                            round(c.bbox[2] * scale_x, 1),
                            round(c.bbox[3] * scale_y, 1),
                        ]
                new_qr = qr_codes_to_chunks(
                    codes,
                    document_id=document_id,
                    filename=filename,
                    page=page_idx,
                    department=department,
                    visibility=visibility,
                    allowed_roles=allowed_roles,
                    owner_id=owner_id,
                    start_chunk_index=start_chunk_index + len(qr_chunks),
                    image_key=preview_key,
                )
                qr_chunks.extend(new_qr)

            raw_text = (page.get_text("text") or "").strip()
            has_caption = bool(_CAPTION_RE.search(raw_text))
            images_on_page = page.get_images(full=True)
            if len("".join(raw_text.split())) < 25 and (images_on_page or page.get_drawings()):
                candidates.append(
                    VisualCandidate(
                        item_id=f"p{page_idx}_ocr",
                        page=page_idx,
                        kind="ocr",
                        image_key=preview_key,
                        image_bytes=webp_bytes,
                        bbox=[
                            0.0,
                            0.0,
                            round(float(page.rect.width), 1),
                            round(float(page.rect.height), 1),
                        ],
                        area=float(pw * ph),
                        near_caption=True,
                        caption_hint=f"Scanned page {page_idx}",
                    )
                )
                continue

            seen_rects: list[fitz.Rect] = []
            page_hashes: set[str] = set()
            for fig_num, img_info in enumerate(images_on_page, start=1):
                xref = img_info[0]
                img_w = int(img_info[2] or 0)
                img_h = int(img_info[3] or 0)
                if img_w and img_h and (img_w < MIN_EMBEDDED_DIM_PX or img_h < MIN_EMBEDDED_DIM_PX):
                    continue
                for rect in page.get_image_rects(xref):
                    if rect.width < 90 or rect.height < 70:
                        continue
                    if any(
                        abs(rect.x0 - r.x0) < 10 and abs(rect.y0 - r.y0) < 10 for r in seen_rects
                    ):
                        continue
                    seen_rects.append(rect)
                    clip = fitz.Rect(
                        max(0, rect.x0 - 8),
                        max(0, rect.y0 - 8),
                        min(page.rect.width, rect.x1 + 8),
                        min(page.rect.height, rect.y1 + 28),
                    )
                    fig_pix = page.get_pixmap(clip=clip, dpi=150)
                    if fig_pix.width < MIN_EMBEDDED_DIM_PX or fig_pix.height < MIN_EMBEDDED_DIM_PX:
                        continue
                    fig_webp, fw, fh, dhash = _render_webp_from_bytes(fig_pix.tobytes("png"))
                    fig_key = f"derived/{document_id}/figures/p{page_idx}_fig{fig_num}.webp"
                    _store_derived_bytes(fig_key, fig_webp, "image/webp")
                    try:
                        out_dir = FIGURES_ROOT / document_id
                        out_dir.mkdir(parents=True, exist_ok=True)
                        fig_file = out_dir / f"p{page_idx}_fig{fig_num}.png"
                        fig_file.write_bytes(fig_pix.tobytes("png"))
                    except Exception:
                        pass
                    page_hashes.add(dhash)
                    cand = VisualCandidate(
                        item_id=f"p{page_idx}_fig{fig_num}",
                        page=page_idx,
                        kind="figure",
                        image_key=fig_key,
                        image_bytes=fig_webp,
                        bbox=[
                            round(clip.x0, 1),
                            round(clip.y0, 1),
                            round(clip.x1, 1),
                            round(clip.y1, 1),
                        ],
                        area=float(fw * fh),
                        near_caption=has_caption,
                        caption_hint=f"Figure on p.{page_idx}",
                        dhash=dhash,
                    )
                    raw_fig_items.append((cand, page_idx))
                    break
            for dh in page_hashes:
                hash_pages[dh] += 1

    # Filter out repeated logos (> 30% of pages when >= 3 pages) and deduplicate perceptual hashes
    logo_min_pages = max(2, int(total_pages * 0.3) + 1) if total_pages >= 3 else 999
    logo_hashes = {h for h, cnt in hash_pages.items() if cnt >= logo_min_pages}
    dedup_seen: list[str] = []
    for cand, _p in raw_fig_items:
        if any(hamming_distance(cand.dhash, lh) <= 6 for lh in logo_hashes):
            continue
        if any(hamming_distance(cand.dhash, prev) <= 6 for prev in dedup_seen):
            continue
        dedup_seen.append(cand.dhash)
        candidates.append(cand)

    return candidates, qr_chunks, page_previews, len(qr_chunks)


async def run_multimodal_extraction(
    raw_bytes: bytes,
    *,
    document_id: str,
    filename: str,
    mime: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
    max_vision_items: int | None = None,
    deadline_monotonic: float | None = None,
    on_vision_progress: Any | None = None,
    on_rate_wait: Any | None = None,
    specific_item_ids: set[str] | None = None,
) -> MultimodalOutcome:
    """Process images, PDFs, DOCX, and PPTX into structured visual + QR chunks and previews."""
    settings = get_settings()
    limit = int(settings.MAX_VISION_ITEMS_PER_DOC if max_vision_items is None else max_vision_items)
    ext = Path(filename).suffix.lower()

    outcome = MultimodalOutcome()
    candidates: list[VisualCandidate] = []
    cur_idx = start_chunk_index

    if ext in ALLOWED_IMAGE_EXTENSIONS or mime.startswith("image/"):
        san = sanitize_and_render_image(raw_bytes, ext=ext or ".png", filename=filename)
        src_key = f"derived/{document_id}/source.webp"
        thumb_key = f"derived/{document_id}/thumbnail.webp"
        page_key = f"derived/{document_id}/pages/p1.webp"
        _store_derived_bytes(src_key, san.webp_bytes, "image/webp")
        _store_derived_bytes(thumb_key, san.thumbnail_bytes, "image/webp")
        _store_derived_bytes(page_key, san.webp_bytes, "image/webp")
        outcome.page_previews[1] = {
            "preview_image_key": page_key,
            "thumbnail_key": thumb_key,
            "page_width": float(san.width),
            "page_height": float(san.height),
        }

        codes = decode_barcodes_from_image_bytes(san.webp_bytes, try_rotations=True)
        if codes:
            qr_list = qr_codes_to_chunks(
                codes,
                document_id=document_id,
                filename=filename,
                page=1,
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                start_chunk_index=cur_idx,
                image_key=page_key,
            )
            outcome.chunks.extend(qr_list)
            outcome.qr_count += len(qr_list)
            cur_idx += len(qr_list)

        candidates.append(
            VisualCandidate(
                item_id="image_p1",
                page=1,
                kind="image_doc",
                image_key=page_key,
                image_bytes=san.webp_bytes,
                bbox=[0.0, 0.0, float(san.width), float(san.height)],
                area=float(san.width * san.height),
                near_caption=True,
                caption_hint=filename,
                dhash=san.dhash,
            )
        )
    elif ext == ".pdf" or mime == "application/pdf":
        candidates, qr_list, previews, qr_cnt = _collect_pdf_candidates(
            raw_bytes,
            document_id=document_id,
            filename=filename,
            department=department,
            visibility=visibility,
            allowed_roles=allowed_roles,
            owner_id=owner_id,
            start_chunk_index=cur_idx,
        )
        outcome.chunks.extend(qr_list)
        outcome.page_previews.update(previews)
        outcome.qr_count += qr_cnt
        cur_idx += len(qr_list)
    elif ext == ".docx" or "wordprocessingml" in mime:
        candidates = _extract_archive_media_candidates(
            raw_bytes, document_id=document_id, prefix="word/media/"
        )
    elif ext == ".pptx" or "presentationml" in mime:
        candidates = _extract_archive_media_candidates(
            raw_bytes, document_id=document_id, prefix="ppt/media/"
        )

    if specific_item_ids is not None:
        candidates = [c for c in candidates if c.item_id in specific_item_ids]

    candidates.sort(key=lambda c: (1 if c.near_caption else 0, c.area), reverse=True)
    outcome.vision_items_total = len(candidates)

    if limit <= 0 or not candidates:
        outcome.remaining_items = [
            {
                "item_id": c.item_id,
                "page": c.page,
                "kind": c.kind,
                "image_key": c.image_key,
                "bbox": c.bbox,
                "caption_hint": c.caption_hint,
            }
            for c in candidates
        ]
        return outcome

    selected = candidates[:limit]
    overflow = candidates[limit:]
    outcome.remaining_items = [
        {
            "item_id": c.item_id,
            "page": c.page,
            "kind": c.kind,
            "image_key": c.image_key,
            "bbox": c.bbox,
            "caption_hint": c.caption_hint,
        }
        for c in overflow
    ]

    for done_idx, cand in enumerate(selected, start=1):
        if on_vision_progress is not None:
            import inspect

            prog_res = on_vision_progress(done_idx, len(selected))
            if inspect.isawaitable(prog_res):
                await prog_res

        res = await analyze_image_cached(
            cand.image_bytes,
            mime_type="image/webp",
            context_hint=cand.caption_hint,
            deadline_monotonic=deadline_monotonic,
            on_rate_wait=on_rate_wait,
        )
        source_type = classify_vision_source_type(res, default_kind=cand.kind)
        chunk_txt = vision_result_to_text(res, filename=filename, page=cand.page)
        caption = (res.description or cand.caption_hint or f"Visual item p.{cand.page}")[:180]
        outcome.chunks.append(
            DocumentChunk(
                document_id=document_id,
                filename=filename,
                page=cand.page,
                section_title=f"Visual Analysis p.{cand.page}",
                chunk_index=cur_idx,
                text=chunk_txt,
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                chunk_type="figure" if source_type != "ocr" else "content",
                source_type=source_type,
                image_key=cand.image_key,
                image_path=f"/api/v1/documents/{document_id}/pages/{cand.page}/preview",
                caption=caption,
                bbox=cand.bbox,
            )
        )
        cur_idx += 1
        outcome.vision_items_analyzed += 1

        if res.ocr_text and (cand.kind in {"image_doc", "ocr"}):
            existing_txt = outcome.ocr_text_by_page.get(cand.page, "")
            outcome.ocr_text_by_page[cand.page] = (
                f"{existing_txt}\n{res.ocr_text}".strip() if existing_txt else res.ocr_text
            )
        if res.tables:
            outcome.extracted_tables.setdefault(cand.page, []).extend(
                [t.model_dump() for t in res.tables]
            )

    return outcome


async def extract_pdf_figure_chunks(
    pdf_bytes: bytes,
    *,
    document_id: str,
    filename: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
    max_figures: int | None = None,
) -> list[DocumentChunk]:
    """Backward-compatible wrapper preserving legacy helper callers."""
    out = await run_multimodal_extraction(
        pdf_bytes,
        document_id=document_id,
        filename=filename,
        mime="application/pdf",
        department=department,
        visibility=visibility,
        allowed_roles=allowed_roles,
        owner_id=owner_id,
        start_chunk_index=start_chunk_index,
        max_vision_items=max_figures,
    )
    return out.chunks
