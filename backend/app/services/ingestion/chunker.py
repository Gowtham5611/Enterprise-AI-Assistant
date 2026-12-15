"""Structure-aware recursive chunker that preserves table rows, sections, and placeholder flags."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.ingestion.parsers import ParsedPage

_PLACEHOLDER_PATTERNS = [
    re.compile(
        r"\[(?:guide|student|author|department|college|usn|hod|principal)\s*(?:name|\d)*\]", re.I
    ),
    re.compile(r"\bstudent\s+name\s*\d+\b", re.I),
    re.compile(r"\b1bm\*{3,}\b", re.I),
    re.compile(r"\*{4,}"),
    re.compile(r"<(?:guide|student|author|name|usn)>", re.I),
    re.compile(r"\b(?:xxxx+|enter\s+name\s+here)\b", re.I),
]

_HEADING_PATTERNS = [
    re.compile(r"^#{1,4}\s+(.{2,80})$"),
    re.compile(r"^(?:CHAPTER\s+\d+[:.\s-]*.*|\d+(?:\.\d+){0,2}\s+[A-Z][A-Za-z0-9\s,&:-]{2,70})$"),
    re.compile(
        r"^(CERTIFICATE|DECLARATION|ABSTRACT|ACKNOWLEDGEMENT|ACKNOWLEDGEMENTS|"
        r"INTRODUCTION|METHODOLOGY|LITERATURE\s+SURVEY|SYSTEM\s+ARCHITECTURE|"
        r"IMPLEMENTATION|RESULTS(?:\s+AND\s+DISCUSSION)?|CONCLUSION|REFERENCES)\s*$",
        re.I,
    ),
]


def detect_placeholder_chunk(text: str) -> bool:
    """Return True if the chunk contains template/placeholder markers like [Guide Name]."""
    return any(pat.search(text) for pat in _PLACEHOLDER_PATTERNS)


def detect_section_title(text: str, fallback: str | None = None) -> str | None:
    """Detect a section heading from the first lines of a page/block."""
    for line in text.splitlines()[:8]:
        s = line.strip()
        if not s or len(s) > 90:
            continue
        for pat in _HEADING_PATTERNS:
            m = pat.match(s)
            if m:
                title = m.group(1) if m.lastindex else s
                return title.strip().lstrip("#").strip()[:80]
    return fallback


@dataclass
class DocumentChunk:
    """Chunk with full provenance, permission metadata, chunk_type, and placeholder flag."""

    document_id: str
    filename: str
    page: int
    section_title: str | None
    chunk_index: int
    text: str
    department: str
    visibility: str
    allowed_roles: list[str]
    owner_id: str
    chunk_type: str = "content"  # "content" | "card" | "summary" | "figure" | "table" | "qr"
    source_type: str = "text"  # "text" | "ocr" | "figure" | "chart" | "table_image" | "qr"
    is_placeholder: bool = False
    doc_version: str | None = None
    search_text: str | None = None
    image_path: str | None = None
    image_key: str | None = None
    caption: str | None = None
    bbox: list[float] | None = None


def estimate_tokens(text: str) -> int:
    """Approximate token count (~1.3 tokens per whitespace-delimited word)."""
    if not text:
        return 0
    return max(1, int(len(text.split()) * 1.3))


def _group_atomic_blocks(lines: list[str], max_table_tokens: int = 500) -> list[str]:
    """Group contiguous table lines into blocks up to max_table_tokens (split at row bounds)."""
    blocks: list[str] = []
    table_buf: list[str] = []
    table_tokens = 0

    def _flush_table() -> None:
        nonlocal table_tokens
        if table_buf:
            blocks.append("\n".join(table_buf))
            table_buf.clear()
            table_tokens = 0

    for line in lines:
        stripped = line.strip()
        is_table_line = (
            stripped == "[Table]"
            or (" | " in stripped)
            or (stripped.startswith("|") and stripped.endswith("|"))
        )
        if is_table_line:
            line_tok = estimate_tokens(line)
            if table_buf and table_tokens + line_tok > max_table_tokens:
                _flush_table()
            table_buf.append(line)
            table_tokens += line_tok
        else:
            _flush_table()
            blocks.append(line)
    _flush_table()
    return blocks


def _split_preserving_lines(text: str, target_tokens: int, overlap_tokens: int) -> list[str]:
    """Split text along paragraph/line boundaries while keeping table blocks intact."""
    if estimate_tokens(text) <= target_tokens:
        return [text.strip()] if text.strip() else []

    units = _group_atomic_blocks(text.splitlines(), max_table_tokens=target_tokens)
    chunks: list[str] = []
    current_lines: list[str] = []
    current_tokens = 0

    for unit in units:
        unit_tokens = estimate_tokens(unit)
        if current_lines and current_tokens + unit_tokens > target_tokens:
            chunk_text = "\n".join(current_lines).strip()
            if chunk_text:
                chunks.append(chunk_text)

            # Build overlap from trailing non-table lines
            overlap_lines: list[str] = []
            overlap_count = 0
            for prev in reversed(current_lines):
                if " | " in prev or prev.strip() == "[Table]":
                    break
                prev_tokens = estimate_tokens(prev)
                if overlap_count + prev_tokens > overlap_tokens:
                    break
                overlap_lines.insert(0, prev)
                overlap_count += prev_tokens

            current_lines = overlap_lines
            current_tokens = overlap_count

        current_lines.append(unit)
        current_tokens += unit_tokens

    if current_lines:
        tail = "\n".join(current_lines).strip()
        if tail:
            chunks.append(tail)

    # Merge tiny trailing or isolated chunks (< 60 tokens) with adjacent chunks on the same page
    if len(chunks) <= 1:
        return chunks
    merged: list[str] = []
    for piece in chunks:
        if (
            merged
            and (estimate_tokens(piece) < 60 or estimate_tokens(merged[-1]) < 60)
            and estimate_tokens(merged[-1]) + estimate_tokens(piece) <= target_tokens + 150
        ):
            merged[-1] = f"{merged[-1]}\n{piece}".strip()
        else:
            merged.append(piece)
    return merged


def chunk_pages(
    pages: list[ParsedPage],
    *,
    document_id: str,
    filename: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    target_tokens: int = 600,
    overlap_tokens: int = 100,
    doc_version: str | None = None,
) -> list[DocumentChunk]:
    """Chunk parsed pages into 500-700 token segments with 100-token overlap."""
    result: list[DocumentChunk] = []
    chunk_index = 0
    current_section: str | None = None

    for page in pages:
        if not page.text.strip():
            continue
        current_section = page.section_title or detect_section_title(page.text, current_section)
        pieces = _split_preserving_lines(
            page.text,
            target_tokens=target_tokens,
            overlap_tokens=overlap_tokens,
        )
        for piece in pieces:
            sec_label = current_section or "General"
            prefixed = f"[{filename} | p.{page.page_number} | {sec_label}]\n{piece}"
            is_ph = detect_placeholder_chunk(piece)
            result.append(
                DocumentChunk(
                    document_id=document_id,
                    filename=filename,
                    page=page.page_number,
                    section_title=current_section,
                    chunk_index=chunk_index,
                    text=prefixed,
                    department=department,
                    visibility=visibility,
                    allowed_roles=allowed_roles,
                    owner_id=owner_id,
                    chunk_type="content",
                    source_type="ocr" if getattr(page, "used_ocr", False) else "text",
                    is_placeholder=is_ph,
                    doc_version=doc_version,
                )
            )
            chunk_index += 1

    return result
