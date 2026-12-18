"""Permission-scoped semantic cache using Redis locally or DynamoDB in AWS mode."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import User
from app.services.cache_backend import get_cache_backend
from app.services.permissions import get_permission_scope_key

logger = get_logger(__name__)


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _normalize_query(q: str) -> str:
    return " ".join(q.strip().lower().split())


async def _get_cache_version(redis_client: Any) -> str:
    backend = get_cache_backend(redis_client, purpose="cache")
    if backend is None:
        return "0"
    try:
        val = await backend.get("semcache:version")
        return val or "0"
    except Exception:
        return "0"


async def invalidate_semantic_cache(redis_client: Any) -> None:
    """Bump the global semantic cache version so permission/doc changes take effect immediately."""
    backend = get_cache_backend(redis_client, purpose="cache")
    if backend is None:
        return
    try:
        await backend.incr("semcache:version")
    except Exception as exc:
        logger.warning("semantic_cache_invalidate_error", error=str(exc))


def _doc_scope_digest(document_ids: list[str] | None) -> str:
    if not document_ids:
        return "all"
    norm = ",".join(sorted({str(d) for d in document_ids if str(d)}))
    if not norm:
        return "all"
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


async def get_cached_answer(
    redis_client: Any,
    user: User,
    query: str,
    query_embedding: list[float],
    detail_mode: str = "concise",
    document_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Check exact and semantic similarity cache scoped by permissions, mode, and document scope."""
    backend = get_cache_backend(redis_client, purpose="cache")
    if backend is None:
        return None

    settings = get_settings()
    ver = await _get_cache_version(redis_client)
    doc_key = _doc_scope_digest(document_ids)
    scope = f"{get_permission_scope_key(user)}:v={ver}:mode={detail_mode}:docs={doc_key}"
    norm_q = _normalize_query(query)
    exact_key = f"semcache:exact:{scope}:{hashlib.sha256(norm_q.encode()).hexdigest()}"

    try:
        raw = await backend.get(exact_key)
        if raw:
            return json.loads(raw)

        vec_list_key = f"semcache:vecs:{scope}"
        entries = await backend.lrange(vec_list_key, 0, 49)
        for item_raw in entries:
            item = json.loads(item_raw)
            sim = _cosine(query_embedding, item.get("embedding", []))
            if sim >= settings.SEMANTIC_CACHE_THRESHOLD:
                return item.get("payload")
    except Exception as exc:
        logger.warning("semantic_cache_read_error", error=str(exc))
    return None


async def set_cached_answer(
    redis_client: Any,
    user: User,
    query: str,
    query_embedding: list[float],
    payload: dict[str, Any],
    detail_mode: str = "concise",
    document_ids: list[str] | None = None,
) -> None:
    """Store an answer + citations in the permission- and document-scoped cache."""
    backend = get_cache_backend(redis_client, purpose="cache")
    if backend is None:
        return

    settings = get_settings()
    ttl = settings.SEMANTIC_CACHE_TTL_SECONDS
    ver = await _get_cache_version(redis_client)
    doc_key = _doc_scope_digest(document_ids)
    scope = f"{get_permission_scope_key(user)}:v={ver}:mode={detail_mode}:docs={doc_key}"
    norm_q = _normalize_query(query)
    exact_key = f"semcache:exact:{scope}:{hashlib.sha256(norm_q.encode()).hexdigest()}"
    vec_list_key = f"semcache:vecs:{scope}"

    try:
        await backend.set(exact_key, json.dumps(payload), ttl)
        entry = json.dumps({"embedding": query_embedding, "payload": payload})
        await backend.lpush_trim(vec_list_key, entry, 50, ttl)
    except Exception as exc:
        logger.warning("semantic_cache_write_error", error=str(exc))
