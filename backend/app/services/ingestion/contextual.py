"""Contextual Retrieval: prepend 1-sentence LLM-generated context for embedding & BM25."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.logging import get_logger
from app.services.ingestion.chunker import DocumentChunk

logger = get_logger(__name__)

_CACHE_PATH = Path(__file__).resolve().parents[3] / ".qdrant_data" / "contextual_cache.json"
_MEM_CACHE: dict[str, str] = {}


def _load_cache() -> dict[str, str]:
    if _MEM_CACHE:
        return _MEM_CACHE
    try:
        if _CACHE_PATH.exists():
            data = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _MEM_CACHE.update({str(k): str(v) for k, v in data.items()})
    except Exception:
        pass
    return _MEM_CACHE


def _save_cache() -> None:
    try:
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_PATH.write_text(json.dumps(_MEM_CACHE), encoding="utf-8")
    except Exception:
        pass


async def _generate_one_context(
    chunk: DocumentChunk,
    doc_title: str,
    llm: Any,
    sem: asyncio.Semaphore,
    cache: dict[str, str],
) -> str:
    key = hashlib.sha256(
        f"{doc_title}:{chunk.section_title}:{chunk.text[:800]}".encode()
    ).hexdigest()[:16]
    if key in cache:
        return cache[key]

    sec = chunk.section_title or "General"
    if llm is None or getattr(llm, "model_name", "") == "mock-llm":
        ctx = f"This chunk is from {doc_title}, section {sec}, page {chunk.page}."
        cache[key] = ctx
        return ctx

    prompt = (
        f"Document: {doc_title}\nSection: {sec}\nPage: {chunk.page}\n"
        f"Chunk:\n{chunk.text[:1200]}\n\n"
        "Write ONE concise sentence starting with 'This chunk is from ...' "
        "summarizing what this chunk is about for search indexing."
    )
    async with sem:
        try:
            resp = await llm.generate(
                "You write 1-sentence retrieval context headers.",
                prompt,
            )
            ctx = " ".join(resp.strip().split())[:260]
            if not ctx:
                ctx = f"This chunk is from {doc_title}, section {sec}, page {chunk.page}."
        except Exception as exc:
            logger.warning("contextual_chunk_failed", error=str(exc))
            ctx = f"This chunk is from {doc_title}, section {sec}, page {chunk.page}."
    cache[key] = ctx
    return ctx


async def contextualize_chunks(
    chunks: list[DocumentChunk],
    *,
    doc_title: str,
    llm: Any | None = None,
    concurrency: int = 4,
) -> list[DocumentChunk]:
    """Attach `search_text` with 1-sentence contextual header while preserving `chunk.text`."""
    if not chunks:
        return chunks
    cache = _load_cache()
    sem = asyncio.Semaphore(max(1, concurrency))
    tasks = [
        _generate_one_context(c, doc_title, llm, sem, cache)
        for c in chunks
        if c.chunk_type == "content"
    ]
    contexts = await asyncio.gather(*tasks) if tasks else []
    ctx_iter = iter(contexts)
    for c in chunks:
        if c.chunk_type == "content":
            prefix = next(ctx_iter, "")
            c.search_text = f"{prefix}\n{c.text}" if prefix else c.text
    _save_cache()
    return chunks
