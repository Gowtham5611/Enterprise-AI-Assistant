"""Cross-encoder reranker (BAAI/bge-reranker-base or active fine-tuned version)."""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import ModelVersion
from app.services.retrieval.vector_store import RetrievedChunk

logger = get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
_reranker_cache: dict[str, Any] = {}


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "many",
    "much",
    "of",
    "on",
    "or",
    "per",
    "take",
    "that",
    "the",
    "this",
    "to",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "year",
}


def _lexical_score(query: str, text: str) -> float:
    all_q = set(_TOKEN_RE.findall(query.lower()))
    q_tokens = {t for t in all_q if t not in _STOPWORDS} or all_q
    if not q_tokens:
        return 0.0
    t_tokens = set(_TOKEN_RE.findall(text.lower()))
    overlap = len(q_tokens & t_tokens)
    return overlap / len(q_tokens)


class _FastEmbedCrossEncoderAdapter:
    """Adapter exposing `.predict(pairs)` over fastembed TextCrossEncoder."""

    def __init__(self, model_name: str) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name=model_name)

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        query = pairs[0][0]
        docs = [p[1][:2400] for p in pairs]
        return [float(s) for s in self._model.rerank(query, docs, batch_size=16)]


def _load_cross_encoder(model_name: str) -> Any | None:
    if model_name in _reranker_cache:
        return _reranker_cache[model_name]
    from pathlib import Path

    # Prefer fastembed ONNX for HuggingFace models (fast load + no PyTorch DLL issues on Windows).
    # Use SentenceTransformers first only for local fine-tuned model directories.
    if not Path(model_name).exists():
        try:
            adapter = _FastEmbedCrossEncoderAdapter(model_name)
            _reranker_cache[model_name] = adapter
            logger.info("using_fastembed_reranker_backend", model=model_name)
            return adapter
        except Exception as fe_exc:
            logger.debug("fastembed_reranker_unavailable", model=model_name, error=str(fe_exc))
    try:
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(model_name)
        _reranker_cache[model_name] = model
        return model
    except Exception as exc:
        logger.warning("cross_encoder_fallback", model=model_name, error=str(exc))
        _reranker_cache[model_name] = None
        return None


async def get_active_reranker_model_name(db: AsyncSession | None) -> str:
    """Resolve active reranker from `model_versions`, falling back to base config."""
    settings = get_settings()
    if db is not None:
        try:
            res = await db.execute(
                select(ModelVersion)
                .where(ModelVersion.kind == "reranker", ModelVersion.is_active.is_(True))
                .order_by(ModelVersion.created_at.desc())
                .limit(1)
            )
            mv = res.scalar_one_or_none()
            if mv is not None:
                return mv.artifact_path or mv.base_model
        except Exception as exc:
            logger.warning("active_reranker_lookup_failed", error=str(exc))
    return settings.RERANKER_MODEL


async def rerank_chunks(
    db: AsyncSession | None,
    query: str,
    candidates: list[RetrievedChunk],
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
) -> list[RetrievedChunk]:
    """Rerank candidates using CrossEncoder (or lexical fallback) and apply threshold."""
    if not candidates:
        return []

    settings = get_settings()
    k = top_k or settings.RERANK_TOP_K
    threshold = settings.RETRIEVAL_SCORE_THRESHOLD if score_threshold is None else score_threshold

    model_name = await get_active_reranker_model_name(db)
    use_cross_encoder = True
    if (
        settings.is_aws_mode
        and not Path(model_name).exists()
        and os.getenv("FORCE_CROSS_ENCODER", "").lower() != "true"
    ):
        # Avoid multi-second cold-start ONNX/PyTorch model init on Lambda; use instant lexical+RRF.
        use_cross_encoder = False

    model = _load_cross_encoder(model_name) if use_cross_encoder else None

    scored: list[tuple[RetrievedChunk, float]] = []
    if model is not None:
        to_rerank = (
            candidates[:16]
            if isinstance(model, _FastEmbedCrossEncoderAdapter) and len(candidates) > 16
            else candidates
        )
        pairs = [(query, c.text) for c in to_rerank]
        raw_scores = model.predict(pairs)
        for chunk, raw_s in zip(to_rerank, raw_scores, strict=False):
            prob = _sigmoid(float(raw_s))
            scored.append((chunk, prob))
    else:
        if not settings.ALLOW_LOCAL_FALLBACKS and not settings.is_aws_mode:
            raise RuntimeError(
                f"Cross-encoder reranker '{model_name}' unavailable. "
                "Ensure CrossEncoder can load or set ALLOW_LOCAL_FALLBACKS=true for tests."
            )
        for chunk in candidates:
            lex = _lexical_score(query, chunk.text)
            combined = (
                0.85 * lex + 0.15 * min(1.0, max(0.0, chunk.score * 10.0)) if lex > 0.0 else 0.0
            )
            scored.append((chunk, combined))

    scored_adjusted: list[tuple[RetrievedChunk, float]] = []
    for chunk, score in scored:
        adj = score * 0.25 if chunk.is_placeholder else score
        scored_adjusted.append((chunk, adj))

    scored_adjusted.sort(key=lambda pair: pair[1], reverse=True)
    filtered = [(c, s) for c, s in scored_adjusted if s >= threshold][:k]
    if not filtered and scored_adjusted:
        non_ph = [(c, s) for c, s in scored_adjusted if not c.is_placeholder]
        filtered = (non_ph or scored_adjusted)[: min(4, k)]

    return [
        RetrievedChunk(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            filename=c.filename,
            page=c.page,
            section_title=c.section_title,
            chunk_index=c.chunk_index,
            text=c.text,
            score=round(s, 4),
            department=c.department,
            visibility=c.visibility,
            chunk_type=c.chunk_type,
            is_placeholder=c.is_placeholder,
            doc_version=c.doc_version,
            image_path=c.image_path,
            bbox=c.bbox,
        )
        for c, s in filtered
    ]
