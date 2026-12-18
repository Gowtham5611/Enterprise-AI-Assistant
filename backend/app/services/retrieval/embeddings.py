"""Embedding and sparse BM25 vector providers with active model_versions lookup."""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import ModelVersion

logger = get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [x / norm for x in vec]


class EmbeddingProvider(ABC):
    """Abstract interface for dense text embeddings."""

    dimension: int = 384

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document texts into normalized vectors."""

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query text into a normalized vector."""
        return self.embed_documents([text])[0]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """Embed one or more search queries into normalized vectors."""
        return self.embed_documents(texts) if texts else []


class LocalSentenceTransformerProvider(EmbeddingProvider):
    """Local dense embedding provider (SentenceTransformer, with FastEmbed ONNX for BAAI/bge-*)."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._backend = "sentence_transformers"
        self._model: Any = None
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(model_name)
            self.dimension = self._model.get_sentence_embedding_dimension() or 384
        except Exception as st_exc:
            from fastembed import TextEmbedding

            logger.info(
                "using_fastembed_dense_backend",
                model=model_name,
                st_error=str(st_exc),
            )
            self._backend = "fastembed"
            self._model = TextEmbedding(model_name=model_name)
            sample = list(self._model.embed(["dimension probe"]))[0]
            self.dimension = len(sample)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._backend == "fastembed":
            vectors = list(self._model.embed(texts))
            return [_l2_normalize(v.tolist()) for v in vectors]
        vectors = self._model.encode(
            texts,
            batch_size=32,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """OpenAI embeddings API provider."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-small") -> None:
        self.api_key = api_key
        self.model = model
        self.dimension = 1536

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with httpx.Client(timeout=30.0) as client:
            res = client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": texts},
            )
            res.raise_for_status()
            data = res.json()["data"]
        return [_l2_normalize(item["embedding"]) for item in data]


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Google Gemini embeddings API provider with batching, shared TPM budget, and retry hints."""

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        dimension: int | None = None,
        batch_size: int | None = None,
        limiter: Any | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.model = model or settings.GEMINI_EMBEDDING_MODEL
        self.dimension = dimension or settings.EMBEDDING_DIMENSION
        self.batch_size = max(1, int(batch_size or settings.GEMINI_EMBED_BATCH_SIZE))
        self._limiter = limiter
        self._genai_client: Any = None

    def _get_client(self) -> Any:
        if self._genai_client is None:
            from google import genai

            self._genai_client = genai.Client(api_key=self.api_key)
        return self._genai_client

    def _get_limiter(self) -> Any:
        if self._limiter is not None:
            return self._limiter
        from app.services.retrieval.embed_limiter import get_embedding_rate_limiter

        return get_embedding_rate_limiter()

    def _call_batch_api(self, batch: list[str]) -> list[list[float]]:
        client = self._get_client()
        resp = client.models.embed_content(
            model=self.model,
            contents=batch if len(batch) > 1 else batch[0],
            config={"output_dimensionality": self.dimension},
        )
        embeddings = getattr(resp, "embeddings", None) or []
        return [_l2_normalize(list(item.values)) for item in embeddings]

    def _embed_single_batch(
        self,
        batch: list[str],
        *,
        is_query: bool = False,
        deadline_monotonic: float | None = None,
        on_rate_wait: Any | None = None,
    ) -> list[list[float]]:
        import random
        import time

        from app.services.retrieval.embed_limiter import (
            RateLimitBudgetTimeoutError,
            estimate_tokens_for_texts,
            extract_retry_delay_seconds,
            is_rate_limit_error,
            is_transient_provider_error,
        )

        limiter = self._get_limiter()
        est_tokens = estimate_tokens_for_texts(batch)
        max_attempts_no_deadline = 8
        attempt = 0

        while True:
            limiter.acquire(
                est_tokens,
                is_query=is_query,
                deadline_monotonic=deadline_monotonic,
                on_wait=on_rate_wait,
            )
            try:
                vecs = self._call_batch_api(batch)
                if len(vecs) != len(batch):
                    raise RuntimeError(
                        f"Gemini batch embedding returned {len(vecs)}/{len(batch)} vectors"
                    )
                return vecs
            except Exception as exc:
                if isinstance(exc, RateLimitBudgetTimeoutError):
                    raise
                if not is_transient_provider_error(exc):
                    raise RuntimeError(
                        f"Gemini embedding call failed for model '{self.model}': {exc}"
                    ) from exc

                jitter = random.uniform(0.5, 2.0)
                if is_rate_limit_error(exc):
                    hint = extract_retry_delay_seconds(exc)
                    base_wait = hint if hint is not None else min(60.0, 15.0 * (2**attempt))
                    wait_s = max(1.0, base_wait + jitter)
                else:
                    wait_s = min(30.0, 1.0 * (2**attempt)) + (jitter * 0.25)

                if deadline_monotonic is not None:
                    if time.monotonic() + wait_s > deadline_monotonic:
                        raise RateLimitBudgetTimeoutError(wait_s, str(exc)) from exc
                elif attempt >= max_attempts_no_deadline - 1:
                    raise RuntimeError(
                        f"Gemini embedding call failed for model '{self.model}' after "
                        f"{attempt + 1} attempts: {exc}"
                    ) from exc

                if on_rate_wait is not None and is_rate_limit_error(exc):
                    on_rate_wait(wait_s)
                logger.warning(
                    "gemini_embedding_retry",
                    model=self.model,
                    attempt=attempt + 1,
                    wait_seconds=round(wait_s, 2),
                    batch_size=len(batch),
                    error=str(exc)[:300],
                )
                time.sleep(wait_s)
                attempt += 1

    def embed_documents(
        self,
        texts: list[str],
        *,
        is_query: bool = False,
        deadline_monotonic: float | None = None,
        on_rate_wait: Any | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for idx in range(0, len(texts), self.batch_size):
            batch = texts[idx : idx + self.batch_size]
            vectors.extend(
                self._embed_single_batch(
                    batch,
                    is_query=is_query,
                    deadline_monotonic=deadline_monotonic,
                    on_rate_wait=on_rate_wait,
                )
            )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text], is_query=True)[0]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self.embed_documents(texts, is_query=True) if texts else []


class HashFallbackEmbeddingProvider(EmbeddingProvider):
    """Deterministic lightweight fallback used only in isolated unit tests."""

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimension
            for tok in _TOKEN_RE.findall(text.lower()):
                idx = int(hashlib.sha256(tok.encode()).hexdigest(), 16) % self.dimension
                vec[idx] += 1.0
            out.append(_l2_normalize(vec))
        return out


_cached_providers: dict[str, EmbeddingProvider] = {}
_cached_sparse_model: Any = None
_query_vec_cache: dict[str, list[float]] = {}


def _provider_cache_prefix(provider: EmbeddingProvider) -> str:
    name = type(provider).__name__
    model = getattr(provider, "model", getattr(provider, "model_name", ""))
    return f"{name}:{model}"


def embed_query_cached(provider: EmbeddingProvider, text: str) -> list[float]:
    """Embed a query with an in-memory LRU-style cache (max 512 entries)."""
    key = f"{_provider_cache_prefix(provider)}:{text}"
    if key in _query_vec_cache:
        return _query_vec_cache[key]
    vec = provider.embed_query(text)
    if len(_query_vec_cache) >= 512:
        _query_vec_cache.clear()
    _query_vec_cache[key] = vec
    return vec


def embed_queries_cached(provider: EmbeddingProvider, texts: list[str]) -> list[list[float]]:
    """Embed multiple queries reusing cached query vectors wherever already present."""
    if not texts:
        return []
    prefix = _provider_cache_prefix(provider)
    out: list[list[float] | None] = [None] * len(texts)
    missing_indices: list[int] = []
    missing_texts: list[str] = []
    for idx, t in enumerate(texts):
        key = f"{prefix}:{t}"
        cached = _query_vec_cache.get(key)
        if cached is not None:
            out[idx] = cached
        else:
            missing_indices.append(idx)
            missing_texts.append(t)
    if missing_texts:
        vecs = provider.embed_queries(missing_texts)
        if len(_query_vec_cache) >= 512:
            _query_vec_cache.clear()
        for idx, t, v in zip(missing_indices, missing_texts, vecs, strict=False):
            _query_vec_cache[f"{prefix}:{t}"] = v
            out[idx] = v
    return [v if v is not None else provider.embed_query(texts[i]) for i, v in enumerate(out)]


def get_embedding_provider(model_override: str | None = None) -> EmbeddingProvider:
    """Return a cached dense embedding provider based on settings or active model_version."""
    settings = get_settings()
    provider_kind = settings.active_embedding_backend
    model_name = model_override or settings.EMBEDDING_MODEL
    cache_key = f"{provider_kind}:{model_name}"

    if cache_key in _cached_providers:
        return _cached_providers[cache_key]

    provider: EmbeddingProvider
    if provider_kind == "openai" and settings.OPENAI_API_KEY:
        provider = OpenAIEmbeddingProvider(settings.OPENAI_API_KEY)
    elif provider_kind == "gemini" and settings.GEMINI_API_KEY:
        provider = GeminiEmbeddingProvider(
            settings.GEMINI_API_KEY,
            model=settings.GEMINI_EMBEDDING_MODEL,
            dimension=settings.EMBEDDING_DIMENSION,
        )
    elif settings.is_aws_mode and settings.GEMINI_API_KEY:
        provider = GeminiEmbeddingProvider(
            settings.GEMINI_API_KEY,
            model=settings.GEMINI_EMBEDDING_MODEL,
            dimension=settings.EMBEDDING_DIMENSION,
        )
    else:
        try:
            provider = LocalSentenceTransformerProvider(model_name)
        except Exception as exc:
            if not settings.ALLOW_LOCAL_FALLBACKS:
                raise RuntimeError(
                    f"Embedding model '{model_name}' unavailable: {exc}. "
                    "Install sentence-transformers or set ALLOW_LOCAL_FALLBACKS=true for tests."
                ) from exc
            logger.warning("local_embedding_fallback", model=model_name, error=str(exc))
            provider = HashFallbackEmbeddingProvider()

    _cached_providers[cache_key] = provider
    return provider


async def get_active_embedding_provider(db: AsyncSession | None = None) -> EmbeddingProvider:
    """Resolve active embedding model from `model_versions`, falling back to base config."""
    model_override: str | None = None
    if db is not None:
        try:
            res = await db.execute(
                select(ModelVersion)
                .where(ModelVersion.kind == "embedding", ModelVersion.is_active.is_(True))
                .order_by(ModelVersion.created_at.desc())
                .limit(1)
            )
            mv = res.scalar_one_or_none()
            if mv is not None:
                model_override = mv.artifact_path or mv.base_model
        except Exception as exc:
            logger.warning("active_embedding_lookup_failed", error=str(exc))
    return get_embedding_provider(model_override=model_override)


def encode_sparse_bm25(texts: list[str]) -> list[tuple[list[int], list[float]]]:
    """Encode texts into sparse (indices, values) vectors using fastembed BM25 or fallback."""
    global _cached_sparse_model
    if not texts:
        return []
    try:
        if _cached_sparse_model is None:
            from fastembed import SparseTextEmbedding

            _cached_sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
        embeddings = list(_cached_sparse_model.embed(texts))
        return [(e.indices.tolist(), e.values.tolist()) for e in embeddings]
    except Exception as exc:
        settings = get_settings()
        if not settings.ALLOW_LOCAL_FALLBACKS and not settings.is_aws_mode:
            raise RuntimeError(
                f"Sparse BM25 model unavailable: {exc}. "
                "Install fastembed or set ALLOW_LOCAL_FALLBACKS=true for offline tests."
            ) from exc
        logger.warning("fastembed_bm25_fallback", error=str(exc))
        out: list[tuple[list[int], list[float]]] = []
        for text in texts:
            counts: dict[int, float] = {}
            for tok in _TOKEN_RE.findall(text.lower()):
                idx = int(hashlib.md5(tok.encode()).hexdigest()[:8], 16) % 100_000
                counts[idx] = counts.get(idx, 0.0) + 1.0
            indices = sorted(counts.keys())
            values = [counts[i] for i in indices]
            out.append((indices, values))
        return out
