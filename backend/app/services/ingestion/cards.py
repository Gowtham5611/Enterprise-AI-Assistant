"""LLM-generated, span-verified Document Cards and duplicate/version detection."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import Document
from app.services.ingestion.chunker import DocumentChunk, detect_placeholder_chunk
from app.services.ingestion.parsers import ParsedPage

logger = get_logger(__name__)

CARD_FIELDS = (
    "title",
    "authors",
    "guide_supervisor",
    "institution",
    "abstract",
    "models_algorithms",
    "dataset",
    "key_metrics",
    "key_findings",
    "limitations",
)

CARD_EXTRACTION_SYSTEM = (
    "You are a precise scientific document metadata extractor. "
    "Extract ONLY facts explicitly stated in the provided document pages. "
    "NEVER guess or copy placeholders like [Guide Name], Student Name 1, or 1BM*******.\n"
    "Return ONLY valid JSON with keys: "
    "title, authors, guide_supervisor, institution, abstract, models_algorithms, "
    "dataset, key_metrics, key_findings, limitations. "
    'Each key MUST map to {"value": <str>, "page": <int>, "quote": <verbatim substring>}.\n'
    'If a field is not explicitly stated, set value to "not stated", page to 1, quote to "".'
)


def _normalize_ws(text: str) -> str:
    return " ".join(text.lower().split())


def verify_card_against_pages(
    card: dict[str, Any], pages: list[ParsedPage]
) -> dict[str, dict[str, Any]]:
    """Verify every Document Card field against verbatim spans in the parsed pages."""
    norm_pages = {p.page_number: _normalize_ws(p.text) for p in pages}
    full_norm = "\n".join(norm_pages.values())

    verified: dict[str, dict[str, Any]] = {}
    for field in CARD_FIELDS:
        raw = card.get(field)
        if not isinstance(raw, dict):
            verified[field] = {"value": "not stated", "page": 1, "quote": ""}
            continue
        val = str(raw.get("value", "")).strip()
        quote = str(raw.get("quote", "")).strip()
        try:
            page_num = int(raw.get("page", 1) or 1)
        except (TypeError, ValueError):
            page_num = 1

        if not val or val.lower() == "not stated" or not quote:
            verified[field] = {"value": "not stated", "page": 1, "quote": ""}
            continue
        if detect_placeholder_chunk(val) or detect_placeholder_chunk(quote):
            verified[field] = {"value": "not stated", "page": 1, "quote": ""}
            continue

        norm_q = _normalize_ws(quote)
        if len(norm_q) < 4:
            verified[field] = {"value": "not stated", "page": 1, "quote": ""}
            continue

        # Check cited page first, then any page
        if norm_q in norm_pages.get(page_num, ""):
            verified[field] = {"value": val, "page": page_num, "quote": quote}
        else:
            matched_page = next((pn for pn, txt in norm_pages.items() if norm_q in txt), None)
            if matched_page is not None or norm_q in full_norm:
                verified[field] = {
                    "value": val,
                    "page": matched_page or page_num,
                    "quote": quote,
                }
            else:
                verified[field] = {"value": "not stated", "page": 1, "quote": ""}
    return verified


def _extract_json_object(raw: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


async def generate_document_card_chunks(
    pages: list[ParsedPage],
    *,
    document_id: str,
    filename: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
    llm: Any | None = None,
    doc_version: str | None = None,
) -> tuple[dict[str, dict[str, Any]], list[DocumentChunk]]:
    """Generate and span-verify a Document Card + Summary chunk for a parsed document."""
    if not pages:
        return {}, []

    # Front matter (first 5 pages) + results/conclusion (last 4 pages, deduplicated)
    selected_indices: list[int] = list(range(min(5, len(pages))))
    for idx in range(max(0, len(pages) - 4), len(pages)):
        if idx not in selected_indices:
            selected_indices.append(idx)

    sample_text = "\n\n".join(
        f"--- Page {pages[i].page_number} ---\n{pages[i].text[:2500]}"
        for i in selected_indices
        if pages[i].text.strip()
    )

    raw_card: dict[str, Any] = {}
    if llm is not None and sample_text:
        try:
            prompt = (
                f"Document filename: {filename}\n\n"
                f"Pages:\n{sample_text}\n\n"
                "Extract the verified Document Card JSON:"
            )
            resp = await llm.generate(CARD_EXTRACTION_SYSTEM, prompt)
            raw_card = _extract_json_object(resp)
        except Exception as exc:
            logger.warning("document_card_llm_failed", filename=filename, error=str(exc))

    verified = verify_card_against_pages(raw_card, pages)

    has_real_field = any(v["value"] != "not stated" for v in verified.values())
    if not has_real_field:
        return verified, []

    card_lines = [f"[{filename} | p.1 | Document Card]"]
    for field in CARD_FIELDS:
        entry = verified.get(field, {"value": "not stated", "page": 1})
        label = field.replace("_", " ").title()
        if entry["value"] != "not stated":
            card_lines.append(f"{label} (p.{entry['page']}): {entry['value']}")
        else:
            card_lines.append(f"{label}: not stated")
    card_text = "\n".join(card_lines)

    abstract_entry = verified.get("abstract", {"value": "not stated", "page": 1})
    findings_entry = verified.get("key_findings", {"value": "not stated", "page": 1})
    metrics_entry = verified.get("key_metrics", {"value": "not stated", "page": 1})
    summary_parts = [f"[{filename} | p.1 | Document Summary]"]
    if verified.get("title", {}).get("value", "not stated") != "not stated":
        summary_parts.append(f"Title: {verified['title']['value']}")
    if abstract_entry["value"] != "not stated":
        summary_parts.append(f"Abstract (p.{abstract_entry['page']}): {abstract_entry['value']}")
    if metrics_entry["value"] != "not stated":
        summary_parts.append(f"Key Metrics (p.{metrics_entry['page']}): {metrics_entry['value']}")
    if findings_entry["value"] != "not stated":
        summary_parts.append(
            f"Key Findings (p.{findings_entry['page']}): {findings_entry['value']}"
        )
    if len(summary_parts) == 1:
        # Fallback to first non-placeholder page snippet
        first_clean = next(
            (p for p in pages if p.text.strip() and not detect_placeholder_chunk(p.text)),
            pages[0],
        )
        summary_parts.append(first_clean.text[:1000])
    summary_text = "\n".join(summary_parts)

    chunks = [
        DocumentChunk(
            document_id=document_id,
            filename=filename,
            page=1,
            section_title="Document Card",
            chunk_index=start_chunk_index,
            text=card_text,
            department=department,
            visibility=visibility,
            allowed_roles=allowed_roles,
            owner_id=owner_id,
            chunk_type="card",
            is_placeholder=False,
            doc_version=doc_version,
        ),
        DocumentChunk(
            document_id=document_id,
            filename=filename,
            page=1,
            section_title="Document Summary",
            chunk_index=start_chunk_index + 1,
            text=summary_text,
            department=department,
            visibility=visibility,
            allowed_roles=allowed_roles,
            owner_id=owner_id,
            chunk_type="summary",
            is_placeholder=False,
            doc_version=doc_version,
        ),
    ]
    return verified, chunks


def _norm_title_key(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    tokens = [
        t
        for t in cleaned.split()
        if len(t) > 2 and t not in {"pdf", "docx", "final", "report", "paper"}
    ]
    return " ".join(tokens[:10])


async def detect_document_version(
    db: AsyncSession,
    doc: Document,
    card: dict[str, dict[str, Any]],
) -> str | None:
    """Detect near-duplicate or versioned documents sharing the same title."""
    title_val = card.get("title", {}).get("value", "")
    key = _norm_title_key(title_val if title_val and title_val != "not stated" else doc.filename)
    if not key:
        return None

    res = await db.execute(
        select(Document).where(Document.status == "indexed", Document.id != doc.id)
    )
    others = res.scalars().all()
    for other in others:
        other_pages = other.extracted_pages or []
        other_first = str(other_pages[0].get("text", ""))[:300] if other_pages else other.filename
        other_key = _norm_title_key(other_first) or _norm_title_key(other.filename)
        if not other_key:
            continue
        key_tokens = set(key.split())
        other_tokens = set(other_key.split())
        if key_tokens and other_tokens:
            overlap = len(key_tokens & other_tokens) / max(len(key_tokens), len(other_tokens))
            if overlap >= 0.6:
                return f"version_group:{key[:40]}"
    return None
