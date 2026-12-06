"""Hybrid retrieval: dense + BM25 sparse fused with Reciprocal Rank Fusion (RRF)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User
from app.services.ingestion.kv_extractor import (
    expand_query_with_glossary,
    fuzzy_token_score,
)
from app.services.llm.provider import LLMProvider
from app.services.retrieval.embeddings import encode_sparse_bm25, get_active_embedding_provider
from app.services.retrieval.query_rewrite import expand_queries
from app.services.retrieval.vector_store import RetrievedChunk, search_dense, search_sparse


def reciprocal_rank_fusion(
    result_lists: list[list[RetrievedChunk]],
    rrf_k: int = 60,
    top_n: int = 40,
    query_type: str | None = None,
    query: str = "",
) -> list[RetrievedChunk]:
    """Fuse ranked chunk lists via RRF with placeholder down-weighting, KV/page & fuzzy boosts."""
    scores: dict[str, float] = {}
    best_chunk: dict[str, RetrievedChunk] = {}

    for results in result_lists:
        for rank, chunk in enumerate(results, start=1):
            key = f"{chunk.document_id}:{chunk.chunk_index}"
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)
            if key not in best_chunk:
                best_chunk[key] = chunk

    for key, chunk in best_chunk.items():
        if chunk.is_placeholder:
            scores[key] *= 0.25
        else:
            if query_type in {"factoid_metadata", "relational"}:
                if chunk.chunk_type in {"card", "summary", "kv", "page"}:
                    scores[key] += 0.02
                if chunk.chunk_type == "page" and chunk.page <= 3:
                    scores[key] += 0.015
            if query:
                scores[key] += fuzzy_token_score(query, chunk.text)

    ranked_keys = sorted(scores.keys(), key=lambda k: scores[k], reverse=True)[:top_n]
    fused: list[RetrievedChunk] = []
    for k in ranked_keys:
        c = best_chunk[k]
        fused.append(
            RetrievedChunk(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                filename=c.filename,
                page=c.page,
                section_title=c.section_title,
                chunk_index=c.chunk_index,
                text=c.text,
                score=scores[k],
                department=c.department,
                visibility=c.visibility,
                chunk_type=c.chunk_type,
                is_placeholder=c.is_placeholder,
                doc_version=c.doc_version,
                image_path=c.image_path,
                bbox=c.bbox,
            )
        )
    return fused


async def hybrid_retrieve(
    db: AsyncSession | None,
    user: User,
    query: str,
    *,
    llm: LLMProvider | None = None,
    document_ids: list[uuid.UUID | str] | None = None,
    top_k_candidates: int | None = None,
    query_type: str | None = None,
    expanded_queries_out: list[str] | None = None,
) -> list[RetrievedChunk]:
    """Run multi-query hybrid dense + BM25 search with RRF fusion and permission filtering."""
    settings = get_settings()
    top_n = top_k_candidates or settings.RETRIEVAL_TOP_K_CANDIDATES

    expanded_q = expand_query_with_glossary(query)
    queries = await expand_queries(expanded_q, llm)
    if expanded_queries_out is not None:
        expanded_queries_out.clear()
        expanded_queries_out.extend(queries)

    provider = await get_active_embedding_provider(db)

    dense_vecs = provider.embed_documents(queries)
    sparse_vecs = encode_sparse_bm25(queries)

    all_lists: list[list[RetrievedChunk]] = []
    for d_vec, (sp_idx, sp_val) in zip(dense_vecs, sparse_vecs, strict=False):
        all_lists.append(search_dense(user, d_vec, limit=top_n, document_ids=document_ids))
        all_lists.append(
            search_sparse(user, sp_idx, sp_val, limit=top_n, document_ids=document_ids)
        )

    return reciprocal_rank_fusion(all_lists, top_n=top_n, query_type=query_type, query=query)
