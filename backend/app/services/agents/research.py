"""Research agent: multi-query hybrid retrieval across permitted documents."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.services.llm.provider import LLMProvider
from app.services.rag.citations import build_citations
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.reranker import rerank_chunks


async def run_research_agent(
    db: AsyncSession,
    user: User,
    task: str,
    llm: LLMProvider,
    document_ids: list[uuid.UUID | str] | None = None,
) -> dict[str, Any]:
    """Execute sub-query retrieval and return top ranked chunks and citations (balanced per doc)."""
    reranked_all = []
    if document_ids and len(document_ids) > 1:
        for did in document_ids:
            cand = await hybrid_retrieve(
                db,
                user,
                task,
                llm=llm,
                document_ids=[did],
                top_k_candidates=20,
            )
            reranked_all.extend(
                await rerank_chunks(db, task, cand, top_k=4, score_threshold=0.05)
            )
        reranked = reranked_all
    else:
        candidates = await hybrid_retrieve(
            db,
            user,
            task,
            llm=llm,
            document_ids=document_ids,
            top_k_candidates=40,
        )
        reranked = await rerank_chunks(db, task, candidates, top_k=10, score_threshold=0.01)

    citations = build_citations(reranked)
    snippets = [
        f"[{c.filename}, p.{c.page}] {c.text}" for c in reranked
    ]
    return {
        "snippets": snippets,
        "citations": citations,
        "chunk_count": len(reranked),
    }
