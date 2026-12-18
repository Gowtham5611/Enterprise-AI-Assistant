"""End-to-end RAG pipeline with hybrid retrieval, reranking, caching, and guardrails."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from prometheus_client import Counter, Histogram
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import AppSetting, Conversation, Message, UsageLog, User
from app.services.llm.prompts import (
    CONCISE_MODE_INSTRUCTION,
    DETAILED_MODE_INSTRUCTION,
    RAG_SYSTEM_PROMPT,
)
from app.services.llm.provider import get_helper_llm_provider, get_llm_provider
from app.services.rag.citations import (
    build_citations,
    deduplicate_chunks,
    filter_citations_used,
    format_context_for_llm,
)
from app.services.rag.guardrails import (
    check_faithfulness,
    fast_lexical_faithfulness,
    mask_pii,
    strip_prompt_injection,
)
from app.services.retrieval.cache import get_cached_answer, set_cached_answer
from app.services.retrieval.embeddings import embed_query_cached, get_active_embedding_provider
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.query_rewrite import rewrite_and_classify_query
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


async def _async_verify_message_faithfulness(
    message_id: uuid.UUID,
    answer_text: str,
    context_str: str,
    helper_llm: Any,
) -> None:
    """Run deep LLM faithfulness check asynchronously after the stream completes."""
    try:
        from app.db.session import async_session_factory

        faithful, score, _reason = await check_faithfulness(answer_text, context_str, helper_llm)
        status = (
            "verified"
            if faithful and score >= 0.7
            else ("partially_verified" if score >= 0.4 else "unverified")
        )
        async with async_session_factory() as bg_db:
            msg = await bg_db.get(Message, message_id)
            if msg is not None:
                msg.verification_status = status
                await bg_db.commit()
    except Exception as exc:
        logger.debug("async_faithfulness_update_skipped", error=str(exc))


async def stream_rag_chat(
    db: AsyncSession,
    redis_client: Any,
    user: User,
    conversation: Conversation,
    question: str,
    history: list[dict[str, str]],
    *,
    detail_mode: str = "concise",
    answer_mode: str = "ground_only",
    attachments: list[dict[str, Any]] | None = None,
    document_ids: list[str] | None = None,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> AsyncGenerator[str, None]:
    """Stream SSE events (token, citations, done, error) for a RAG chat turn."""
    total_start = time.perf_counter()
    raw_doc_ids = (
        document_ids
        if document_ids is not None
        else (getattr(conversation, "document_ids", None) or [])
    )
    scope_doc_ids = sorted({str(d) for d in raw_doc_ids if str(d)})
    scope_set = set(scope_doc_ids)
    scope_uuids: list[uuid.UUID] = []
    for did in scope_doc_ids:
        try:
            scope_uuids.append(uuid.UUID(did))
        except ValueError:
            pass

    init_stage = (
        f"searching {len(scope_doc_ids)} document{'s' if len(scope_doc_ids) != 1 else ''}"
        if scope_doc_ids
        else "searching documents"
    )
    yield _sse_event("status", {"stage": init_stage})

    try:
        llm = get_llm_provider()
        helper_llm = get_helper_llm_provider()
        emb_provider = await get_active_embedding_provider(db)
        q_vec = await asyncio.to_thread(embed_query_cached, emb_provider, question)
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
        # 1. Semantic Cache (skip cache when attachments or general_knowledge are requested)
        cached = (
            await get_cached_answer(
                redis_client,
                user,
                question,
                q_vec,
                detail_mode=detail_mode,
                document_ids=scope_doc_ids or None,
            )
            if not attachments and answer_mode == "ground_only"
            else None
        )
        if cached:
            CACHE_HITS.inc()
            answer_text = str(cached["answer"])
            citations = list(cached.get("citations", []))
            for word in answer_text.split(" "):
                yield _sse_event("token", {"token": word + " "})
            yield _sse_event("citations", {"citations": citations})

            latency_ms = int((time.perf_counter() - total_start) * 1000)
            cached_debug = {
                "cache_hit": True,
                "document_ids": scope_doc_ids,
                "searched_docs_count": cached.get(
                    "searched_docs_count", len(scope_doc_ids) or None
                ),
            }
            assistant_msg = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=answer_text,
                citations=citations,
                verification_status="verified",
                debug_info=cached_debug,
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
                {
                    "message_id": str(assistant_msg.id),
                    "conversation_id": str(conversation.id),
                    "answer_mode": answer_mode,
                    "verification_status": "verified",
                    "searched_docs_count": cached_debug["searched_docs_count"],
                    "document_ids": scope_doc_ids,
                    "debug_info": cached_debug,
                },
            )
            return

        CACHE_MISSES.inc()

        # 2. Single-call follow-up rewrite & classification (0 LLM calls on first turn)
        t_cls = time.perf_counter()
        rewritten, query_type = await rewrite_and_classify_query(question, history, helper_llm)
        classify_ms = int((time.perf_counter() - t_cls) * 1000)
        expanded_queries: list[str] = []

        # 2b. Check Text-to-SQL router for tabular data questions
        sql_result: dict[str, Any] | None = None
        try:
            from app.services.sql.text_to_sql import (
                answer_data_question,
                is_data_query,
                list_accessible_datasets,
            )

            accessible_ds = list_accessible_datasets(user)
            if scope_set:
                accessible_ds = [d for d in accessible_ds if str(d.get("id")) in scope_set]
            if is_data_query(rewritten, accessible_ds):
                sql_res = await answer_data_question(rewritten, accessible_ds, helper_llm)
                if sql_res is not None:
                    sql_result = {
                        "sql": sql_res["sql"],
                        "columns": sql_res["columns"],
                        "rows": sql_res["rows"],
                    }
                    ans = sql_res["answer"]
                    yield _sse_event("token", {"token": ans})
                    yield _sse_event("citations", {"citations": []})
                    latency_ms = int((time.perf_counter() - total_start) * 1000)
                    debug_info = {
                        "cache_hit": False,
                        "model_name": helper_llm.model_name,
                        "detail_mode": detail_mode,
                        "query_type": "sql_data",
                        "rewritten_query": rewritten,
                        "timings": {
                            "classify_ms": classify_ms,
                            "retrieve_ms": 0,
                            "rerank_ms": 0,
                            "first_token_ms": latency_ms,
                            "total_ms": latency_ms,
                        },
                        "sql_result": sql_result,
                    }
                    assistant_msg = Message(
                        conversation_id=conversation.id,
                        role="assistant",
                        content=ans,
                        citations=[],
                        debug_info=debug_info,
                        tokens=max(1, len(ans.split())),
                        latency_ms=latency_ms,
                    )
                    db.add(assistant_msg)
                    await db.commit()
                    await db.refresh(assistant_msg)
                    yield _sse_event(
                        "done",
                        {
                            "message_id": str(assistant_msg.id),
                            "conversation_id": str(conversation.id),
                            "latency_ms": latency_ms,
                            "model_name": helper_llm.model_name,
                            "debug_info": debug_info,
                        },
                    )
                    return
        except Exception as exc:
            logger.warning("sql_router_failed", error=str(exc))

        # 3. Hybrid retrieval + Cross-encoder Rerank + Dedup
        t_ret = time.perf_counter()
        if detail_mode == "detailed":
            cand_k = 60
        elif scope_doc_ids and len(scope_doc_ids) <= 3:
            cand_k = min(20, get_settings().RETRIEVAL_TOP_K_CANDIDATES)
        else:
            cand_k = get_settings().RETRIEVAL_TOP_K_CANDIDATES
        candidates = await hybrid_retrieve(
            db,
            user,
            rewritten,
            llm=None,
            document_ids=scope_doc_ids or None,
            top_k_candidates=cand_k,
            query_type=query_type,
            expanded_queries_out=expanded_queries,
            prefetched_query_vector=q_vec if rewritten.strip() == question.strip() else None,
        )
        if scope_set:
            candidates = [c for c in candidates if str(c.document_id) in scope_set]
        retrieve_ms = int((time.perf_counter() - t_ret) * 1000)

        yield _sse_event("status", {"stage": "reading pages"})
        t_rr = time.perf_counter()
        rerank_k = (
            15
            if detail_mode == "detailed"
            else (12 if query_type in {"list_summary", "comparison"} else 6)
        )
        reranked = deduplicate_chunks(
            await rerank_chunks(db, rewritten, candidates, top_k=rerank_k)
        )
        rerank_ms = int((time.perf_counter() - t_rr) * 1000)
        RETRIEVAL_LATENCY.observe(time.perf_counter() - t_ret)

        # 4. Guardrails on retrieved chunks
        pii_enabled = await is_pii_masking_enabled(db)
        sanitized_chunks: list[RetrievedChunk] = []
        for att in (attachments or [])[:3]:
            att_key = str(att.get("storage_key") or "")
            att_name = str(att.get("filename") or "attachment.png")
            if not att_key.startswith(f"uploads/chat/{user.id}/"):
                continue
            try:
                from pathlib import Path as _AttPath

                from app.services import storage as _att_storage
                from app.services.ingestion.images import sanitize_and_render_image
                from app.services.ingestion.qr import decode_barcodes_from_image_bytes
                from app.services.ingestion.vision import (
                    analyze_image_cached,
                    vision_result_to_text,
                )
                from app.services.quotas import record_image_analysis_usage

                att_bytes = _att_storage.download_bytes(att_key)
                ext_att = (
                    _AttPath(att_key).suffix.lower()
                    or _AttPath(att_name).suffix.lower()
                    or ".png"
                )
                san_att = sanitize_and_render_image(
                    att_bytes, ext=ext_att, filename=att_name
                )
                vis_res = await analyze_image_cached(
                    san_att.webp_bytes,
                    mime_type="image/webp",
                    context_hint=f"Chat attachment: {att_name}",
                )
                att_txt = vision_result_to_text(vis_res, filename=att_name, page=1)
                qr_codes = decode_barcodes_from_image_bytes(
                    san_att.webp_bytes, try_rotations=True
                )
                if qr_codes:
                    qr_lines = "\n".join(
                        f"QR ({c.payload_type}): {c.raw_payload}" for c in qr_codes
                    )
                    att_txt = f"{att_txt}\n\nDecoded QR Codes:\n{qr_lines}"
                att_txt = strip_prompt_injection(att_txt)
                await record_image_analysis_usage(db, user.id, count=1)
                sanitized_chunks.append(
                    RetrievedChunk(
                        chunk_id=f"att:{att_key}",
                        document_id=att_key,
                        filename=att_name,
                        page=1,
                        section_title="Chat Image Attachment",
                        chunk_index=0,
                        text=att_txt,
                        score=1.0,
                        department=user.department,
                        visibility="private",
                        chunk_type="figure",
                        source_type="attachment",
                        image_key=att_key,
                        caption=f"Uploaded image: {att_name}",
                    )
                )
            except Exception as att_exc:
                logger.warning("chat_attachment_analysis_failed", key=att_key, error=str(att_exc))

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
                    source_type=c.source_type,
                    is_placeholder=c.is_placeholder,
                    doc_version=c.doc_version,
                    image_path=c.image_path,
                    image_key=c.image_key,
                    caption=c.caption,
                    bbox=c.bbox,
                )
            )

        context_str = format_context_for_llm(sanitized_chunks)
        try:
            from app.db.models import Document
            from app.services.graph.knowledge_graph import is_relational_query, query_graph_context
            from app.services.permissions import apply_document_access_filter

            if is_relational_query(rewritten, query_type):
                graph_stmt = apply_document_access_filter(select(Document.id), user)
                if scope_uuids:
                    graph_stmt = graph_stmt.where(Document.id.in_(scope_uuids))
                doc_rows = (await db.execute(graph_stmt)).scalars().all()
                g_ctx = query_graph_context({str(d) for d in doc_rows}, rewritten)
                if g_ctx:
                    context_str = f"{context_str}\n\n---\n\n{g_ctx}" if context_str else g_ctx
        except Exception as exc:
            logger.warning("graph_query_failed", error=str(exc))

        citations = build_citations(sanitized_chunks, query=rewritten)

        # Check accessible documents & total pages for truthfulness & refusal context
        processing_warnings: list[str] = []
        searchable_docs_count = 0
        searchable_pages_count = 0
        try:
            from sqlalchemy import select as sa_select

            from app.db.models import Document
            from app.services.permissions import apply_document_access_filter

            doc_stmt = apply_document_access_filter(
                sa_select(
                    Document.id,
                    Document.filename,
                    Document.status,
                    Document.progress_percent,
                    Document.page_count,
                ),
                user,
            )
            if scope_uuids:
                doc_stmt = doc_stmt.where(Document.id.in_(scope_uuids))
            accessible_docs = (await db.execute(doc_stmt)).all()
            searchable_docs_count = sum(1 for d in accessible_docs if d.status == "indexed")
            searchable_pages_count = sum(
                int(d.page_count or 0) for d in accessible_docs if d.status == "indexed"
            )
            for d in accessible_docs:
                if d.status in ("queued", "parsing", "chunking", "embedding"):
                    processing_warnings.append(
                        f"{d.filename} is still indexing: {d.progress_percent}%"
                    )
                elif d.status == "failed" and scope_uuids:
                    processing_warnings.append(
                        f"{d.filename} failed indexing and cannot be searched"
                    )
        except Exception:
            pass

        # 5. Stream answer tokens via SSE
        yield _sse_event("status", {"stage": "writing answer"})
        llm_start = time.perf_counter()
        first_token_ms: int | None = None
        full_answer_parts: list[str] = []
        sys_prompt = (
            RAG_SYSTEM_PROMPT + DETAILED_MODE_INSTRUCTION
            if detail_mode == "detailed"
            else RAG_SYSTEM_PROMPT + CONCISE_MODE_INSTRUCTION
        )
        if not sanitized_chunks:
            if answer_mode == "general_knowledge":
                gk_prefix = "General knowledge, not from your documents\n\n"
                full_answer_parts.append(gk_prefix)
                yield _sse_event("token", {"token": gk_prefix})
                gk_sys = (
                    "You are a helpful AI assistant. The workspace documents contain no relevant "
                    "match for this question. Answer using general background knowledge only, "
                    "concisely and accurately, and NEVER fabricate or mention document citations."
                )
                async for token in llm.stream_generate(gk_sys, f"Question: {question}"):
                    if is_disconnected and await is_disconnected():
                        return
                    if first_token_ms is None:
                        first_token_ms = int((time.perf_counter() - total_start) * 1000)
                    full_answer_parts.append(token)
                    yield _sse_event("token", {"token": token})
                citations = []
            else:
                fallback = (
                    f"I could not find this in the available documents "
                    f"(searched {searchable_docs_count} documents, {searchable_pages_count} pages)."
                )
                full_answer_parts.append(fallback)
                first_token_ms = int((time.perf_counter() - total_start) * 1000)
                yield _sse_event("token", {"token": fallback})
                citations = []
        else:
            user_prompt = f"Context:\n{context_str}\n\nQuestion: {question}\nAnswer:"
            async for token in llm.stream_generate(sys_prompt, user_prompt):
                if is_disconnected and await is_disconnected():
                    logger.info("rag_stream_cancelled_by_client", user_id=str(user.id))
                    return
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - total_start) * 1000)
                full_answer_parts.append(token)
                yield _sse_event("token", {"token": token})

        LLM_LATENCY.observe(time.perf_counter() - llm_start)
        answer_text = "".join(full_answer_parts).strip()

        # 5b. Auto-retry once with broader context if first pass refused
        if (
            answer_mode == "ground_only"
            and "could not find this in the available documents" in answer_text.lower()
            and searchable_docs_count > 0
        ):
            broader_cands = await hybrid_retrieve(
                db,
                user,
                rewritten,
                llm=None,
                document_ids=scope_doc_ids or None,
                top_k_candidates=60,
                query_type="factoid_metadata",
            )
            if scope_set:
                broader_cands = [c for c in broader_cands if str(c.document_id) in scope_set]
            broader_reranked = deduplicate_chunks(
                await rerank_chunks(db, rewritten, broader_cands, top_k=16, score_threshold=0.0)
            )
            if broader_reranked:
                b_sanitized = []
                for c in broader_reranked:
                    txt = strip_prompt_injection(c.text)
                    if pii_enabled:
                        txt = mask_pii(txt)
                    b_sanitized.append(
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
                            image_path=c.image_path,
                            bbox=c.bbox,
                        )
                    )
                b_ctx = format_context_for_llm(b_sanitized)
                retry_ans = (
                    await llm.generate(
                        sys_prompt, f"Context:\n{b_ctx}\n\nQuestion: {question}\nAnswer:"
                    )
                ).strip()
                if "could not find this in the available documents" not in retry_ans.lower():
                    answer_text = retry_ans
                    sanitized_chunks = b_sanitized
                    context_str = b_ctx
                    citations = build_citations(sanitized_chunks, query=rewritten)
                    yield _sse_event("replace", {"content": answer_text})
                elif f"searched {searchable_docs_count}" not in answer_text.lower():
                    answer_text = (
                        f"I could not find this in the available documents "
                        f"(searched {searchable_docs_count} documents, "
                        f"{searchable_pages_count} pages)."
                    )
                    yield _sse_event("replace", {"content": answer_text})

        # 6. Post-streaming faithfulness check (append warning; never wipe a non-empty answer)
        if answer_mode == "general_knowledge" and not sanitized_chunks:
            faithful, faith_score, faith_reason = (
                False,
                0.0,
                "Answered from general knowledge outside uploaded documents.",
            )
            verification_status = "unverified"
        else:
            faithful, faith_score, faith_reason = fast_lexical_faithfulness(
                answer_text, context_str
            )
            if faithful and faith_score >= 0.7:
                verification_status = "verified"
            elif faith_score >= 0.4:
                verification_status = "partially_verified"
            else:
                verification_status = "unverified"
        if not faithful and sanitized_chunks:
            note = f"\n\n> ⚠️ Verification note: {faith_reason}"
            answer_text += note
            yield _sse_event("token", {"token": note})

        if processing_warnings:
            proc_note = "\n\n> ⏳ Processing notice: " + "; ".join(processing_warnings[:3])
            answer_text += proc_note
            yield _sse_event("token", {"token": proc_note})

        if pii_enabled:
            answer_text = mask_pii(answer_text)

        citations = filter_citations_used(citations, answer_text)
        unanswered = "could not find this in the available documents" in answer_text.lower()
        if faithful and not unanswered and sanitized_chunks and not processing_warnings:
            await set_cached_answer(
                redis_client,
                user,
                question,
                q_vec,
                {
                    "answer": answer_text,
                    "citations": citations,
                    "searched_docs_count": searchable_docs_count,
                },
                detail_mode=detail_mode,
                document_ids=scope_doc_ids or None,
            )

        yield _sse_event("citations", {"citations": citations})

        latency_ms = int((time.perf_counter() - total_start) * 1000)
        debug_info = {
            "cache_hit": False,
            "model_name": llm.model_name,
            "detail_mode": detail_mode,
            "query_type": query_type,
            "rewritten_query": rewritten,
            "expanded_queries": expanded_queries,
            "document_ids": scope_doc_ids,
            "searchable_docs_count": searchable_docs_count,
            "processing_warnings": processing_warnings,
            "timings": {
                "classify_ms": classify_ms,
                "retrieve_ms": retrieve_ms,
                "rerank_ms": rerank_ms,
                "first_token_ms": first_token_ms or latency_ms,
                "total_ms": latency_ms,
            },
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
            verification_status=verification_status,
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
                "answer_mode": answer_mode,
                "verification_status": verification_status,
                "searched_docs_count": searchable_docs_count,
                "document_ids": scope_doc_ids,
                "debug_info": debug_info,
            },
        )
        if (
            sanitized_chunks
            and not get_settings().is_aws_mode
            and getattr(helper_llm, "model_name", "mock") != "mock"
        ):
            asyncio.create_task(
                _async_verify_message_faithfulness(
                    assistant_msg.id, answer_text, context_str, helper_llm
                )
            )
    except Exception as exc:
        logger.exception("rag_stream_error", error=str(exc))
        yield _sse_event("error", {"message": str(exc)})
