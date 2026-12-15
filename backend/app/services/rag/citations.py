"""Citation extraction, near-duplicate chunk deduplication, and highlight offsets."""

from __future__ import annotations

import re
from typing import Any

from app.services.retrieval.vector_store import RetrievedChunk

_WORD_RE = re.compile(r"[a-z0-9]+")


def _jaccard_words(a: str, b: str) -> float:
    wa = set(_WORD_RE.findall(a.lower()))
    wb = set(_WORD_RE.findall(b.lower()))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def deduplicate_chunks(
    chunks: list[RetrievedChunk], threshold: float = 0.85
) -> list[RetrievedChunk]:
    """Remove near-identical chunks while preserving rank order."""
    kept: list[RetrievedChunk] = []
    for chunk in chunks:
        if any(_jaccard_words(chunk.text, k.text) >= threshold for k in kept):
            continue
        kept.append(chunk)
    return kept


def _find_highlight_span(snippet: str, query: str) -> tuple[int, int]:
    """Locate the best supporting sentence span [start, end) inside `snippet`."""
    if not snippet:
        return 0, 0
    q_words = {w for w in _WORD_RE.findall(query.lower()) if len(w) > 2}
    if not q_words:
        return 0, min(len(snippet), 160)

    best_score = -1
    best_span = (0, min(len(snippet), 160))
    for match in re.finditer(r"[^.!?\n]+[.!?]?", snippet):
        sent = match.group(0).strip()
        if not sent:
            continue
        s_words = set(_WORD_RE.findall(sent.lower()))
        score = len(q_words & s_words)
        if score > best_score:
            best_score = score
            best_span = (match.start(), match.end())
    return best_span


def build_citations(chunks: list[RetrievedChunk], query: str = "") -> list[dict[str, Any]]:
    """Convert retrieved chunks into deduplicated citation payloads with highlight offsets."""
    seen: set[tuple[str, int, str, str]] = set()
    citations: list[dict[str, Any]] = []
    for chunk in chunks:
        key = (
            chunk.document_id,
            chunk.page,
            chunk.source_type,
            str(chunk.image_key or chunk.image_path or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        snippet = chunk.text[:500]
        h_start, h_end = _find_highlight_span(snippet, query)
        citations.append(
            {
                "document_id": chunk.document_id,
                "doc_version": chunk.doc_version,
                "filename": chunk.filename,
                "page": chunk.page,
                "section_title": chunk.section_title,
                "snippet": snippet,
                "highlight_start": h_start,
                "highlight_end": h_end,
                "score": round(chunk.score, 4),
                "chunk_type": chunk.chunk_type,
                "source_type": chunk.source_type,
                "image_path": chunk.image_path,
                "image_key": chunk.image_key,
                "caption": chunk.caption,
                "bbox": chunk.bbox,
            }
        )
    return citations


def filter_citations_used(
    citations: list[dict[str, Any]],
    answer_text: str,
) -> list[dict[str, Any]]:
    """Keep only citations actually referenced in `answer_text` (or top 3 if none inline)."""
    if not citations:
        return []
    ans_l = answer_text.lower()
    if "could not find this in the available documents" in ans_l:
        return []

    used: list[dict[str, Any]] = []
    for c in citations:
        if str(c.get("source_type", "")) == "attachment":
            used.append(c)
            continue
        fname = str(c.get("filename", "")).lower()
        page = str(c.get("page", ""))
        if fname and fname in ans_l and (not page or page in ans_l):
            used.append(c)
    if not used:
        used = [c for c in citations if str(c.get("filename", "")).lower() in ans_l]
    return used if used else citations[:3]


def format_context_for_llm(chunks: list[RetrievedChunk]) -> str:
    """Format retrieved chunks with [filename, page N] headers for the LLM."""
    if not chunks:
        return ""
    blocks: list[str] = []
    for chunk in chunks:
        blocks.append(f"[{chunk.filename}, page {chunk.page}]\n{chunk.text}")
    return "\n\n---\n\n".join(blocks)
