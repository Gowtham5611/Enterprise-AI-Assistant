"""Multimodal RAG: detect PDF figures/charts/tables, render crops, and describe via Vision LLM."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

from app.config import get_settings
from app.core.logging import get_logger
from app.services.ingestion.chunker import DocumentChunk

logger = get_logger(__name__)

FIGURES_ROOT = Path(__file__).resolve().parents[3] / ".local_storage" / "figures"
_VISION_CACHE_PATH = Path(__file__).resolve().parents[3] / ".qdrant_data" / "vision_cache.json"
_VISION_CACHE: dict[str, str] = {}


def _load_vision_cache() -> dict[str, str]:
    if _VISION_CACHE:
        return _VISION_CACHE
    try:
        if _VISION_CACHE_PATH.exists():
            data = json.loads(_VISION_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _VISION_CACHE.update({str(k): str(v) for k, v in data.items()})
    except Exception:
        pass
    return _VISION_CACHE


def _save_vision_cache() -> None:
    try:
        _VISION_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _VISION_CACHE_PATH.write_text(json.dumps(_VISION_CACHE), encoding="utf-8")
    except Exception:
        pass


def _describe_image_sync(png_bytes: bytes, page_num: int, filename: str) -> str:
    """Call Gemini Vision on a cropped figure/table PNG, with cache."""
    cache = _load_vision_cache()
    key = hashlib.sha256(png_bytes).hexdigest()[:16]
    if key in cache:
        return cache[key]

    settings = get_settings()
    if settings.LLM_PROVIDER != "gemini" or not settings.GEMINI_API_KEY:
        desc = f"Visual Figure/Table on {filename} p.{page_num}."
        cache[key] = desc
        return desc

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        resp = client.models.generate_content(
            model=settings.GEMINI_HELPER_MODEL,
            contents=[
                types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
                (
                    f"This image is from {filename}, page {page_num}. "
                    "Describe the figure, chart, or table in structured detail. "
                    "Extract ALL visible labels, column headers, axis values, and exact numbers."
                ),
            ],
            config=types.GenerateContentConfig(temperature=0.1),
        )
        desc = (resp.text or "").strip() or f"Figure/Table on {filename} p.{page_num}."
    except Exception as exc:
        logger.warning("vision_describe_failed", filename=filename, page=page_num, error=str(exc))
        desc = f"Figure/Table on {filename} p.{page_num}."

    cache[key] = desc
    _save_vision_cache()
    return desc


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
    """Detect figures/images in a PDF, save crops, describe with Vision LLM, and return chunks."""
    import fitz

    settings = get_settings()
    limit = settings.MAX_FIGURES_PER_DOC if max_figures is None else max_figures
    if limit <= 0:
        return []

    out_dir = FIGURES_ROOT / document_id
    out_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[tuple[int, list[float], bytes, str]] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page_idx, page in enumerate(doc, start=1):
            if len(candidates) >= limit:
                break
            seen_rects: list[fitz.Rect] = []
            for img_info in page.get_images(full=True):
                if len(candidates) >= limit:
                    break
                xref = img_info[0]
                for rect in page.get_image_rects(xref):
                    if rect.width < 80 or rect.height < 60:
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
                    pix = page.get_pixmap(clip=clip, dpi=150)
                    png_bytes = pix.tobytes("png")
                    fig_name = f"p{page_idx}_fig{len(candidates) + 1}.png"
                    (out_dir / fig_name).write_bytes(png_bytes)
                    candidates.append(
                        (
                            page_idx,
                            [
                                round(clip.x0, 1),
                                round(clip.y0, 1),
                                round(clip.x1, 1),
                                round(clip.y1, 1),
                            ],
                            png_bytes,
                            fig_name,
                        )
                    )
                    break

    chunks: list[DocumentChunk] = []
    for offset, (page_num, bbox, png_bytes, fig_name) in enumerate(candidates):
        desc = await asyncio.to_thread(_describe_image_sync, png_bytes, page_num, filename)
        chunk_txt = (
            f"[{filename} | p.{page_num} | Figure/Table]\nFigure/Table on p.{page_num}: {desc}"
        )
        chunks.append(
            DocumentChunk(
                document_id=document_id,
                filename=filename,
                page=page_num,
                section_title=f"Figure/Table p.{page_num}",
                chunk_index=start_chunk_index + offset,
                text=chunk_txt,
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                chunk_type="figure",
                is_placeholder=False,
                image_path=f"/api/v1/documents/{document_id}/figures/{fig_name}",
                bbox=bbox,
            )
        )
    return chunks
