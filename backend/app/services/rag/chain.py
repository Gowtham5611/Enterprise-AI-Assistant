"""End-to-end RAG pipeline with hybrid retrieval, reranking, caching, and guardrails."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from prometheus_client import Counter, Histogram
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import AppSetting, Conversation, Message, UsageLog, User
from app.services.llm.prompts import RAG_SYSTEM_PROMPT
from app.services.llm.provider import get_llm_provider
from app.services.rag.citations import build_citations, deduplicate_chunks, format_context_for_llm
from app.services.rag.guardrails import check_faithfulness, mask_pii, strip_prompt_injection
from app.services.retrieval.cache import get_cached_answer, set_cached_answer
from app.services.retrieval.embeddings import get_active_embedding_provider
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.query_rewrite import classify_query, rewrite_query
from app.services.retrieval.reranker import rerank_chunks
from app.services.retrieval.vector_store import RetrievedChunk

logger = get_logger(__name__)

RETRIEVAL_LATENCY = Histogram("rag_retrieval_duration_seconds", "RAG retrieval+rerank latency")
LLM_LATENCY = Histogram("rag_llm_duration_seconds", "RAG LLM generation latency")
CACHE_HITS = Counter("rag_semantic_cache_hits_total", "Semantic cache hits")
CACHE_MISSES = Counter("rag_semantic_cache_misses_total", "Semantic cache misses")


async def is_pii_masking_enabled(db: AsyncSession) -> bool:
    """Check runtime PII masking setting in DB, falling back to config."""
    settings = get_settings()
    try:
        res = await db.execute(select(AppSetting).where(AppSetting.key == "pii_masking_enabled"))
        row = res.scalar_one_or_none()
        if row is not None and isinstance(row.value, dict):
            return bool(row.value.get("enabled", settings.PII_MASKING_ENABLED))
    except Exception:
        pass
    return settings.PII_MASKING_ENABLED


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _check_monthly_token_limit(db: AsyncSession, user: User) -> tuple[bool, int, int]:
    """Check whether the user is within their monthly token budget."""
    settings = get_settings()
    limit = settings.MONTHLY_TOKEN_LIMIT_PER_USER
    try:
        row = (
            await db.execute(select(AppSetting).where(AppSetting.key == "monthly_token_limit"))
        ).scalar_one_or_none()
        if row and isinstance(row.value, dict) and "limit" in row.value:
            limit = int(row.value["limit"])
    except Exception:
        pass

    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used_res = await db.execute(
        select(
            func.coalesce(func.sum(UsageLog.prompt_tokens + UsageLog.completion_tokens), 0)
        ).where(UsageLog.user_id == user.id, UsageLog.created_at >= month_start)
    )
    used = int(used_res.scalar() or 0)
    return used < limit, used, limit


async def stream_rag_chat(
    db: AsyncSession,
    redis_client: Any,
    user: User,
    conversation: Conversation,
    question: str,
    history: list[dict[str, str]],
    *,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> AsyncGenerator[str, None]:
    """Stream SSE events (token, citations, done, error) for a RAG chat turn."""
    total_start = time.perf_counter()
    try:
        llm = get_llm_provider()
        emb_provider = await get_active_embedding_provider(db)
        q_vec = emb_provider.embed_query(question)
    except Exception as exc:
        logger.error("rag_init_failed", error=str(exc))
        yield _sse_event(
            "error",
            {"message": f"LLM not available: start Ollama or set GEMINI_API_KEY ({exc})"},
        )
        return

    try:
        within_limit, used_tokens, limit_tokens = await _check_monthly_token_limit(db, user)
        if not within_limit:
            yield _sse_event(
                "error",
                {"message": f"Monthly token limit ({used_tokens}/{limit_tokens}) exceeded."},
            )
            return
        # 1. Semantic Cache
        cached = await get_cached_answer(redis_client, user, question, q_vec)
        if cached:
            CACHE_HITS.inc()
            answer_text = str(cached["answer"])
            citations = list(cached.get("citations", []))
            for word in answer_text.split(" "):
                yield _sse_event("token", {"token": word + " "})
            yield _sse_event("citations", {"citations": citations})

            latency_ms = int((time.perf_counter() - total_start) * 1000)
            assistant_msg = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=answer_text,
                citations=citations,
                debug_info={"cache_hit": True},
                tokens=max(1, len(answer_text.split())),
                latency_ms=latency_ms,
            )
            db.add(assistant_msg)
            db.add(
                UsageLog(
                    user_id=user.id,
                    endpoint="/api/v1/chat",
                    model=llm.model_name,
                    prompt_tokens=len(question.split()),
                    completion_tokens=len(answer_text.split()),
                    latency_ms=latency_ms,
                    cache_hit=True,
                    query_text=question,
                    unanswered="could not find this" in answer_text.lower(),
                )
            )
            await db.commit()
            await db.refresh(assistant_msg)
            yield _sse_event(
                "done",
                {"message_id": str(assistant_msg.id), "conversation_id": str(conversation.id)},
            )
            return

        CACHE_MISSES.inc()

        # 2. Query rewrite & classification
        rewritten = await rewrite_query(question, history, llm)
        query_type = classify_query(rewritten)
        expanded_queries: list[str] = []

        # 3. Hybrid retrieval (top 40 RRF) + Cross-encoder Rerank (top 8 or 15) + Dedup
        ret_start = time.perf_counter()
        candidates = await hybrid_retrieve(
            db,
            user,
            rewritten,
            llm=llm,
            query_type=query_type,
            expanded_queries_out=expanded_queries,
        )
        rerank_k = (
            15 if query_type in {"list_summary", "comparison"} else get_settings().RERANK_TOP_K
        )
        reranked = deduplicate_chunks(
            await rerank_chunks(db, rewritten, candidates, top_k=rerank_k)
        )
        RETRIEVAL_LATENCY.observe(time.perf_counter() - ret_start)

        # 4. Guardrails on retrieved chunks
        pii_enabled = await is_pii_masking_enabled(db)
        sanitized_chunks: list[RetrievedChunk] = []
        for c in reranked:
            txt = strip_prompt_injection(c.text)
            if pii_enabled:
                txt = mask_pii(txt)
            sanitized_chunks.append(
                RetrievedChunk(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    filename=c.filename,
                    page=c.page,
                    section_title=c.section_title,
                    chunk_index=c.chunk_index,
                    text=txt,
                    score=c.score,
                    department=c.department,
                    visibility=c.visibility,
                    chunk_type=c.chunk_type,
                    is_placeholder=c.is_placeholder,
                    doc_version=c.doc_version,
                )
            )

        context_str = format_context_for_llm(sanitized_chunks)
        citations = build_citations(sanitized_chunks, query=rewritten)

        # 5. Generate answer (with token-level cancellation)
        llm_start = time.perf_counter()
        full_answer_parts: list[str] = []
        if not sanitized_chunks:
            closest_docs = list(dict.fromkeys(c.filename for c in candidates[:3] if c.filename))
            closest_note = (
                f" Closest documents checked: {', '.join(closest_docs)}." if closest_docs else ""
            )
            fallback = f"I could not find this in the available documents.{closest_note}"
            full_answer_parts.append(fallback)
            yield _sse_event("token", {"token": fallback})
            citations = []
        else:
            user_prompt = f"Context:\n{context_str}\n\nQuestion: {question}\nAnswer:"
            async for token in llm.stream_generate(RAG_SYSTEM_PROMPT, user_prompt):
                if is_disconnected and await is_disconnected():
                    logger.info("rag_stream_cancelled_by_client", user_id=str(user.id))
                    return
                full_answer_parts.append(token)
                yield _sse_event("token", {"token": token})

        LLM_LATENCY.observe(time.perf_counter() - llm_start)
        answer_text = "".join(full_answer_parts).strip()

        # 6. Second-pass LLM answer verifier (regenerate once with more context, else refuse)
        faithful, faith_score, faith_reason = await check_faithfulness(
            answer_text, context_str, llm
        )
        if not faithful and sanitized_chunks:
            more_chunks = deduplicate_chunks(
                await rerank_chunks(
                    db,
                    rewritten,
                    candidates,
                    top_k=min(15, len(candidates)),
                    score_threshold=0.05,
                )
            )
            more_context = format_context_for_llm(more_chunks or sanitized_chunks)
            retry_prompt = (
                f"Context:\n{more_context}\n\nQuestion: {question}\n"
                "Ensure EVERY statement is strictly supported by the Context "
                "with [filename, page] citations. If unsupported, say "
                "'I could not find this in the available documents.'"
            )
            regenerated = (await llm.generate(RAG_SYSTEM_PROMPT, retry_prompt)).strip()
            faithful2, faith_score2, faith_reason2 = await check_faithfulness(
                regenerated, more_context, llm
            )
            if faithful2:
                answer_text = regenerated
                faithful, faith_score, faith_reason = faithful2, faith_score2, faith_reason2
                citations = build_citations(more_chunks or sanitized_chunks, query=rewritten)
                yield _sse_event("replace", {"content": answer_text})
            else:
                answer_text = "I could not find this in the available documents."
                faithful, faith_score, faith_reason = False, faith_score2, faith_reason2
                citations = []
                yield _sse_event("replace", {"content": answer_text})

        if pii_enabled:
            answer_text = mask_pii(answer_text)

        unanswered = "could not find this in the available documents" in answer_text.lower()
        if faithful and not unanswered and sanitized_chunks:
            await set_cached_answer(
                redis_client,
                user,
                question,
                q_vec,
                {"answer": answer_text, "citations": citations},
            )

        yield _sse_event("citations", {"citations": citations})

        latency_ms = int((time.perf_counter() - total_start) * 1000)
        debug_info = {
            "cache_hit": False,
            "model_name": llm.model_name,
            "query_type": query_type,
            "rewritten_query": rewritten,
            "expanded_queries": expanded_queries,
            "faithfulness_score": faith_score,
            "faithfulness_reason": faith_reason,
            "candidates": [
                {
                    "filename": c.filename,
                    "page": c.page,
                    "chunk_type": c.chunk_type,
                    "is_placeholder": c.is_placeholder,
                    "score": round(c.score, 4),
                }
                for c in candidates[:12]
            ],
            "reranked": [
                {
                    "filename": c.filename,
                    "page": c.page,
                    "section_title": c.section_title,
                    "chunk_type": c.chunk_type,
                    "is_placeholder": c.is_placeholder,
                    "score": round(c.score, 4),
                    "snippet": c.text[:220],
                }
                for c in sanitized_chunks
            ],
        }

        assistant_msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=answer_text,
            citations=citations,
            debug_info=debug_info,
            tokens=max(1, len(answer_text.split())),
            latency_ms=latency_ms,
        )
        db.add(assistant_msg)
        db.add(
            UsageLog(
                user_id=user.id,
                endpoint="/api/v1/chat",
                model=llm.model_name,
                prompt_tokens=max(1, len(context_str.split()) + len(question.split())),
                completion_tokens=max(1, len(answer_text.split())),
                latency_ms=latency_ms,
                cache_hit=False,
                query_text=question,
                unanswered=unanswered,
            )
        )
        await db.commit()
        await db.refresh(assistant_msg)

        yield _sse_event(
            "done",
            {
                "message_id": str(assistant_msg.id),
                "conversation_id": str(conversation.id),
                "latency_ms": latency_ms,
                "model_name": llm.model_name,
                "debug_info": debug_info,
            },
        )
    except Exception as exc:
        logger.exception("rag_stream_error", error=str(exc))
        yield _sse_event("error", {"message": str(exc)})
