"""Redis semantic cache scoped per user permission set."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import User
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
    if redis_client is None:
        return "0"
    try:
        v = await redis_client.get("semcache:version")
        return str(v.decode() if isinstance(v, bytes) else (v or "0"))
    except Exception:
        return "0"


async def invalidate_semantic_cache(redis_client: Any) -> None:
    """Bump the global semantic cache version so permission/doc changes take effect immediately."""
    if redis_client is None:
        return
    try:
        await redis_client.incr("semcache:version")
    except Exception as exc:
        logger.warning("semantic_cache_invalidate_error", error=str(exc))


async def get_cached_answer(
    redis_client: Any,
    user: User,
    query: str,
    query_embedding: list[float],
    detail_mode: str = "concise",
) -> dict[str, Any] | None:
    """Check exact-match and >0.95 semantic similarity cache scoped by permissions and mode."""
    if redis_client is None:
        return None

    settings = get_settings()
    ver = await _get_cache_version(redis_client)
    scope = f"{get_permission_scope_key(user)}:v={ver}:mode={detail_mode}"
    norm_q = _normalize_query(query)
    exact_key = f"semcache:exact:{scope}:{hashlib.sha256(norm_q.encode()).hexdigest()}"

    try:
        raw = await redis_client.get(exact_key)
        if raw:
            return json.loads(raw)

        vec_list_key = f"semcache:vecs:{scope}"
        entries = await redis_client.lrange(vec_list_key, 0, 49)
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
) -> None:
    """Store an answer + citations in the permission-scoped Redis cache."""
    if redis_client is None:
        return

    settings = get_settings()
    ttl = settings.SEMANTIC_CACHE_TTL_SECONDS
    ver = await _get_cache_version(redis_client)
    scope = f"{get_permission_scope_key(user)}:v={ver}:mode={detail_mode}"
    norm_q = _normalize_query(query)
    exact_key = f"semcache:exact:{scope}:{hashlib.sha256(norm_q.encode()).hexdigest()}"
    vec_list_key = f"semcache:vecs:{scope}"

    try:
        await redis_client.setex(exact_key, ttl, json.dumps(payload))
        entry = json.dumps({"embedding": query_embedding, "payload": payload})
        await redis_client.lpush(vec_list_key, entry)
        await redis_client.ltrim(vec_list_key, 0, 49)
        await redis_client.expire(vec_list_key, ttl)
    except Exception as exc:
        logger.warning("semantic_cache_write_error", error=str(exc))
