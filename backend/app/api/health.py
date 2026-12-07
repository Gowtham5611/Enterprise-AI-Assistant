"""Health check, deep dependency diagnostics, and Prometheus metrics endpoints."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.deps import get_db, get_redis

router = APIRouter(tags=["observability"])
deep_router = APIRouter(prefix="/health", tags=["observability"])

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)


@router.get("/health")
async def health_check(
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> dict[str, Any]:
    """Check database and Redis health."""
    db_ok = False
    redis_ok = False

    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    try:
        if redis_client is not None:
            await redis_client.ping()
            redis_ok = True
    except Exception:
        redis_ok = False

    cache_mode = get_settings().active_cache_backend
    status_str = (
        "healthy" if (db_ok and (redis_ok or cache_mode == "dynamodb")) else "degraded"
    )
    return {
        "status": status_str,
        "checks": {
            "database": "ok" if db_ok else "error",
            "redis": "ok" if redis_ok else ("dynamodb" if cache_mode == "dynamodb" else "error"),
        },
    }


@router.get("/ready")
async def readiness_check(
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> dict[str, Any]:
    """Readiness probe verifying DB and configured cache/storage backend."""
    settings = get_settings()
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    cache_ok = settings.active_cache_backend == "dynamodb"
    if not cache_ok and redis_client is not None:
        try:
            await redis_client.ping()
            cache_ok = True
        except Exception:
            cache_ok = False

    ready = db_ok and (cache_ok or settings.ALLOW_LOCAL_FALLBACKS or settings.is_aws_mode)
    if not ready:
        response.status_code = 503
    return {
        "ready": ready,
        "deploy_mode": settings.DEPLOY_MODE,
        "storage_backend": settings.active_storage_backend,
        "queue_backend": settings.active_queue_backend,
        "cache_backend": settings.active_cache_backend,
        "database": "ok" if db_ok else "error",
        "cache": "ok" if cache_ok else "degraded",
    }


@deep_router.get("/deep")
async def deep_health_check(
    db: AsyncSession = Depends(get_db),
    redis_client: Any = Depends(get_redis),
) -> dict[str, Any]:
    """Check Postgres, Redis, Qdrant, MinIO, Celery worker, embeddings, reranker, and LLM."""
    settings = get_settings()
    checks: dict[str, dict[str, Any]] = {}

    # 1. Postgres
    t0 = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
        checks["postgres"] = {"status": "ok", "latency_ms": int((time.perf_counter() - t0) * 1000)}
    except Exception as exc:
        checks["postgres"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "detail": str(exc),
        }

    # 2. Redis
    t0 = time.perf_counter()
    try:
        if redis_client is None:
            raise RuntimeError("Redis client not configured")
        await redis_client.ping()
        checks["redis"] = {"status": "ok", "latency_ms": int((time.perf_counter() - t0) * 1000)}
    except Exception as exc:
        checks["redis"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "detail": str(exc),
        }

    # 3. Qdrant
    t0 = time.perf_counter()
    try:
        from app.services.retrieval.vector_store import get_qdrant_client

        qc = get_qdrant_client()
        cols = qc.get_collections()
        checks["qdrant"] = {
            "status": "ok",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "collections": len(cols.collections),
        }
    except Exception as exc:
        checks["qdrant"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "detail": str(exc),
        }

    # 4. MinIO
    t0 = time.perf_counter()
    try:
        if settings.MINIO_ENDPOINT == "local":
            checks["minio"] = {"status": "degraded", "latency_ms": 0, "detail": "local fallback"}
        else:
            from app.services.storage import get_minio_client

            mc = get_minio_client()
            mc.bucket_exists(settings.MINIO_BUCKET)
            checks["minio"] = {
                "status": "ok",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }
    except Exception as exc:
        checks["minio"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "detail": str(exc),
        }

    # 5. Ingestion worker (local DEV MODE queue or Celery)
    t0 = time.perf_counter()
    from app.workers.local_worker import (
        is_dev_mode,
        is_local_worker_alive,
        local_active_doc_id,
        local_queue_length,
    )

    if is_dev_mode():
        alive = is_local_worker_alive()
        checks["celery"] = {
            "status": "ok" if alive else "error",
            "mode": "local",
            "alive": alive,
            "queue_length": local_queue_length(),
            "active_document_id": local_active_doc_id(),
            "latency_ms": 0,
        }
    elif checks["redis"]["status"] != "ok":
        checks["celery"] = {
            "status": "error",
            "mode": "celery",
            "alive": False,
            "queue_length": None,
            "latency_ms": 0,
            "detail": "Redis unavailable",
        }
    else:
        try:
            from app.workers.celery_app import celery_app

            pong = await asyncio.wait_for(
                asyncio.to_thread(celery_app.control.ping, timeout=0.5),
                timeout=1.0,
            )
            q_len = 0
            try:
                q_len = int(await redis_client.llen("celery"))
            except Exception:
                q_len = 0
            checks["celery"] = {
                "status": "ok" if pong else "degraded",
                "mode": "celery",
                "alive": bool(pong),
                "workers": len(pong or []),
                "queue_length": q_len,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }
        except Exception as exc:
            checks["celery"] = {
                "status": "degraded",
                "mode": "celery",
                "alive": False,
                "queue_length": None,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "detail": str(exc),
            }

    # 6. Embedding model
    t0 = time.perf_counter()
    try:
        from app.services.retrieval.embeddings import get_embedding_provider

        prov = get_embedding_provider()
        checks["embeddings"] = {
            "status": "ok",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "dimension": prov.dimension,
            "provider": type(prov).__name__,
        }
    except Exception as exc:
        checks["embeddings"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "detail": str(exc),
        }

    # 7. Reranker
    t0 = time.perf_counter()
    try:
        from app.services.retrieval.reranker import _load_cross_encoder

        ce = _load_cross_encoder(settings.RERANKER_MODEL)
        if ce is None and not settings.ALLOW_LOCAL_FALLBACKS:
            checks["reranker"] = {
                "status": "error",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "model": settings.RERANKER_MODEL,
                "detail": "CrossEncoder unavailable",
            }
        else:
            checks["reranker"] = {
                "status": "ok" if ce is not None else "degraded",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "model": settings.RERANKER_MODEL,
            }
    except Exception as exc:
        checks["reranker"] = {
            "status": "error",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "model": settings.RERANKER_MODEL,
            "detail": str(exc),
        }

    # 8. LLM provider / availability
    t0 = time.perf_counter()
    from app.services.llm.provider import check_llm_available

    llm_ok, llm_model, llm_detail = await check_llm_available()
    checks["llm"] = {
        "status": "ok" if llm_ok else ("pulling" if "not pulled yet" in llm_detail else "error"),
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "provider": settings.LLM_PROVIDER,
        "model": llm_model,
        "detail": llm_detail,
    }

    overall = "healthy"
    if any(v["status"] == "error" for v in checks.values()):
        overall = "unhealthy"
    elif any(v["status"] in {"degraded", "pulling"} for v in checks.values()):
        overall = "degraded"

    dev_mode = settings.QDRANT_URL.startswith(("memory://", "local://")) or (
        settings.MINIO_ENDPOINT == "local"
    )
    return {
        "status": overall,
        "dev_mode": dev_mode,
        "checks": checks,
        "active_models": {
            "llm_provider": settings.LLM_PROVIDER,
            "llm_model": llm_model,
            "embedding_model": settings.EMBEDDING_MODEL,
            "reranker_model": settings.RERANKER_MODEL,
            "allow_local_fallbacks": settings.ALLOW_LOCAL_FALLBACKS,
        },
    }


@router.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
