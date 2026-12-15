"""Document ingestion pipeline: queued -> parsing -> chunking -> embedding -> indexed."""

import asyncio
import hashlib
import time
import uuid

from prometheus_client import Histogram
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.db.models import Document
from app.db.session import get_session_factory
from app.services import storage
from app.services.ingestion.cards import (
    detect_document_version,
    generate_document_card_chunks,
)
from app.services.ingestion.chunker import chunk_pages
from app.services.ingestion.parsers import parse_document

logger = get_logger(__name__)

INGESTION_DURATION = Histogram(
    "document_ingestion_duration_seconds",
    "Time spent ingesting and indexing a document",
)


async def ingest_document(
    document_id: str,
    *,
    force: bool = False,
    continuation: int = 0,
    deadline_monotonic: float | None = None,
) -> str:
    """Run resumable, rate-limit-aware ingestion; returns 'indexed' or 'continued'."""
    start = time.perf_counter()
    doc_uuid = uuid.UUID(document_id)
    factory = get_session_factory()

    async with factory() as db:
        result = await db.execute(
            select(Document)
            .options(selectinload(Document.access_entries))
            .where(Document.id == doc_uuid)
        )
        doc = result.scalar_one_or_none()
        if doc is None:
            logger.warning("ingest_document_not_found", document_id=document_id)
            return

        was_indexed = doc.status == "indexed"
        prev_hash = doc.content_hash
        try:
            doc.status = "parsing"
            doc.stage = "parsing"
            doc.progress_percent = 5
            doc.error = None
            await db.commit()

            raw_bytes = storage.download_bytes(doc.storage_key)
            file_hash = hashlib.sha256(raw_bytes).hexdigest()
            if not force and was_indexed and prev_hash == file_hash:
                doc.status = "indexed"
                doc.stage = "indexed"
                doc.progress_percent = 100
                await db.commit()
                logger.info(
                    "ingest_idempotent_skip", document_id=document_id, content_hash=file_hash
                )
                return "indexed"
            doc.content_hash = file_hash

            if not force:
                existing_dup = (
                    await db.execute(
                        select(Document)
                        .where(
                            Document.owner_id == doc.owner_id,
                            Document.content_hash == file_hash,
                            Document.status == "indexed",
                            Document.id != doc.id,
                        )
                        .order_by(Document.created_at.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if existing_dup is not None:
                    doc.page_count = existing_dup.page_count
                    doc.extracted_pages = existing_dup.extracted_pages
                    doc.coverage_report = existing_dup.coverage_report
                    doc.status = "indexed"
                    doc.stage = f"indexed (duplicate of {existing_dup.filename})"
                    doc.progress_percent = 100
                    doc.error = None
                    await db.commit()
                    logger.info(
                        "ingest_duplicate_reused",
                        document_id=document_id,
                        source_id=str(existing_dup.id),
                        content_hash=file_hash,
                    )
                    return "indexed"

            def _on_page(done: int, total: int) -> None:
                pct = 5 + int(30 * (done / max(1, total)))
                doc.stage = f"parsing page {done}/{total}"
                doc.progress_percent = min(35, pct)

            pages = await asyncio.wait_for(
                asyncio.to_thread(parse_document, raw_bytes, doc.filename, doc.mime, _on_page),
                timeout=120.0,
            )
            doc.page_count = len(pages)
            doc.extracted_pages = [
                {
                    "page": p.page_number,
                    "section_title": p.section_title,
                    "text": p.text[:8000],
                }
                for p in pages
            ]

            doc.status = "chunking"
            doc.stage = "chunking"
            doc.progress_percent = 45
            await db.commit()

            allowed_roles: list[str] = []
            for entry in doc.access_entries or []:
                if entry.role:
                    allowed_roles.append(entry.role)
                if entry.user_id:
                    allowed_roles.append(str(entry.user_id))

            chunks = chunk_pages(
                pages,
                document_id=str(doc.id),
                filename=doc.filename,
                department=doc.department,
                visibility=doc.visibility,
                allowed_roles=allowed_roles,
                owner_id=str(doc.owner_id),
            )

            llm_for_card = None
            try:
                from app.services.llm.provider import get_llm_provider

                llm_for_card = get_llm_provider()
            except Exception as exc:
                logger.warning("card_llm_unavailable", document_id=document_id, error=str(exc))

            try:
                card, card_chunks = await asyncio.wait_for(
                    generate_document_card_chunks(
                        pages,
                        document_id=str(doc.id),
                        filename=doc.filename,
                        department=doc.department,
                        visibility=doc.visibility,
                        allowed_roles=allowed_roles,
                        owner_id=str(doc.owner_id),
                        start_chunk_index=len(chunks),
                        llm=llm_for_card,
                    ),
                    timeout=45.0,
                )
            except Exception as exc:
                logger.warning("card_llm_timeout_fallback", document_id=document_id, error=str(exc))
                card, card_chunks = await generate_document_card_chunks(
                    pages,
                    document_id=str(doc.id),
                    filename=doc.filename,
                    department=doc.department,
                    visibility=doc.visibility,
                    allowed_roles=allowed_roles,
                    owner_id=str(doc.owner_id),
                    start_chunk_index=len(chunks),
                    llm=None,
                )
            doc_version = await detect_document_version(db, doc, card)
            if doc_version:
                for c in chunks + card_chunks:
                    c.doc_version = doc_version
            chunks.extend(card_chunks)

            from app.services.ingestion.kv_extractor import build_page_kv_table_chunks

            kv_helper_llm = None
            try:
                from app.services.llm.provider import get_helper_llm_provider

                kv_helper_llm = get_helper_llm_provider()
            except Exception:
                kv_helper_llm = None

            extra_chunks, cov_counts = await build_page_kv_table_chunks(
                pages,
                document_id=str(doc.id),
                filename=doc.filename,
                department=doc.department,
                visibility=doc.visibility,
                allowed_roles=allowed_roles,
                owner_id=str(doc.owner_id),
                start_chunk_index=len(chunks),
                llm=kv_helper_llm,
            )
            chunks.extend(extra_chunks)
            ocr_pages_count = sum(1 for p in pages if getattr(p, "used_ocr", False))

            from app.config import get_settings

            cfg = get_settings()

            # Multimodal pass (image files, scanned PDF pages, figures/charts, DOCX/PPTX media, QR)
            mm_figures_analyzed = 0
            mm_items_total = 0
            mm_qr_count = 0
            mm_remaining: list[dict[str, object]] = []
            try:
                from app.services.ingestion.multimodal import run_multimodal_extraction
                from app.services.job_store import get_job_store
                from app.services.queue_backend import get_queue_backend
                from app.services.quotas import (
                    get_user_quota_summary,
                    record_image_analysis_usage,
                )
                from app.services.retrieval.embed_limiter import RateLimitBudgetTimeoutError

                vision_budget = cfg.MAX_VISION_ITEMS_PER_DOC
                if vision_budget > 0:
                    try:
                        owner_res = await db.execute(
                            select(Document.owner_id).where(Document.id == doc.id)
                        )
                        _ = owner_res
                        from app.db.models import User as _User

                        owner_obj = (
                            await db.execute(select(_User).where(_User.id == doc.owner_id))
                        ).scalar_one_or_none()
                        if owner_obj is not None:
                            qsum = await get_user_quota_summary(db, owner_obj)
                            rem_quota = max(
                                0, qsum.daily_image_analyses - qsum.image_analyses_today
                            )
                            vision_budget = min(vision_budget, rem_quota)
                    except Exception:
                        pass

                async def _on_vision_progress(done_v: int, total_v: int) -> None:
                    doc.status = "processing"
                    doc.stage = f"Analyzing images {done_v} of {total_v}"
                    doc.progress_percent = min(64, 48 + int(15 * (done_v / max(1, total_v))))
                    await db.commit()

                try:
                    mm_out = await run_multimodal_extraction(
                        raw_bytes,
                        document_id=str(doc.id),
                        filename=doc.filename,
                        mime=doc.mime,
                        department=doc.department,
                        visibility=doc.visibility,
                        allowed_roles=allowed_roles,
                        owner_id=str(doc.owner_id),
                        start_chunk_index=len(chunks),
                        max_vision_items=vision_budget,
                        deadline_monotonic=deadline_monotonic,
                        on_vision_progress=_on_vision_progress,
                    )
                except RateLimitBudgetTimeoutError as wait_exc:
                    if continuation < cfg.INGEST_MAX_CONTINUATIONS:
                        get_queue_backend().enqueue_ingest(
                            {
                                "document_id": document_id,
                                "bucket": cfg.S3_BUCKET,
                                "key": doc.storage_key,
                                "continuation": continuation + 1,
                            },
                            delay_seconds=cfg.INGEST_CONTINUATION_DELAY_SECONDS,
                        )
                        doc.status = "processing"
                        doc.stage = "Waiting for the vision service, resuming automatically"
                        doc.error = None
                        await db.commit()
                        await get_job_store().update_job(
                            document_id,
                            job_type="ingest",
                            document_id=document_id,
                            status="PROCESSING",
                            stage=doc.stage,
                            progress_percent=doc.progress_percent,
                        )
                        logger.info(
                            "vision_continuation_scheduled",
                            document_id=document_id,
                            continuation=continuation + 1,
                            reason=str(wait_exc)[:180],
                        )
                        return "continued"
                    raise RuntimeError(
                        "Automatic continuation limit reached while waiting on vision rate limits"
                    ) from wait_exc

                if mm_out.chunks:
                    chunks.extend(mm_out.chunks)
                mm_figures_analyzed = mm_out.vision_items_analyzed
                mm_items_total = mm_out.vision_items_total
                mm_qr_count = mm_out.qr_count
                mm_remaining = list(mm_out.remaining_items)

                if mm_figures_analyzed > 0:
                    await record_image_analysis_usage(
                        db, doc.owner_id, count=mm_figures_analyzed
                    )

                updated_pages = list(doc.extracted_pages or [])
                for p_entry in updated_pages:
                    pno = int(p_entry.get("page", 1))
                    if pno in mm_out.page_previews:
                        p_entry.update(mm_out.page_previews[pno])
                    if pno in mm_out.ocr_text_by_page and not p_entry.get("text"):
                        p_entry["text"] = mm_out.ocr_text_by_page[pno][:8000]
                    if pno in mm_out.extracted_tables:
                        p_entry["tables"] = mm_out.extracted_tables[pno]
                doc.extracted_pages = updated_pages
            except Exception as mm_exc:
                if "continuation" in str(mm_exc).lower():
                    raise
                logger.warning(
                    "multimodal_extraction_skipped",
                    document_id=document_id,
                    error=str(mm_exc)[:240],
                )

            doc.coverage_report = {
                "pages": len(pages),
                "chunks": len(chunks),
                "tables": cov_counts["tables"]
                + sum(
                    len(p.get("tables", []))
                    for p in (doc.extracted_pages or [])
                    if isinstance(p, dict)
                ),
                "figures_analysed": mm_figures_analyzed,
                "vision_items_total": mm_items_total,
                "vision_items_analyzed": mm_figures_analyzed,
                "vision_remaining_items": mm_remaining,
                "qr_codes_found": mm_qr_count,
                "kv_records": cov_counts["kv_records"],
                "ocr_pages": ocr_pages_count,
            }
            if cfg.CONTEXTUAL_RETRIEVAL:
                from app.services.ingestion.contextual import contextualize_chunks

                doc_title = card.get("title", {}).get("value", doc.filename)
                if not doc_title or doc_title == "not stated":
                    doc_title = doc.filename
                try:
                    ctx_llm = None
                    if len(chunks) <= 12:
                        try:
                            from app.services.llm.provider import get_helper_llm_provider

                            ctx_llm = get_helper_llm_provider()
                        except Exception:
                            ctx_llm = None
                    await asyncio.wait_for(
                        contextualize_chunks(chunks, doc_title=doc_title, llm=ctx_llm),
                        timeout=45.0,
                    )
                except Exception as exc:
                    logger.warning(
                        "contextualize_fallback", document_id=document_id, error=str(exc)
                    )
                    await contextualize_chunks(chunks, doc_title=doc_title, llm=None)

            doc.status = "processing"
            doc.stage = f"Processing: 0 of {len(chunks)} sections indexed"
            doc.progress_percent = 65
            await db.commit()

            # Index chunks incrementally in Qdrant with resume + shared TPM rate limiting
            try:
                from app.services.job_store import get_job_store
                from app.services.queue_backend import get_queue_backend
                from app.services.retrieval.embed_limiter import RateLimitBudgetTimeoutError
                from app.services.retrieval.vector_store import upsert_document_chunks

                doc_sig = f"{file_hash}:{cfg.EMBEDDING_MODEL}"
                total_chunks = len(chunks)
                progress_state = {"done": 0, "total": total_chunks}
                clear_existing = bool(force or (prev_hash is not None and prev_hash != file_hash))
                loop = asyncio.get_running_loop()
                job_store = get_job_store()

                async def _update_job_safe(**fields: object) -> None:
                    try:
                        await job_store.update_job(
                            document_id,
                            job_type="ingest",
                            document_id=document_id,
                            **fields,
                        )
                    except Exception as job_exc:
                        logger.debug("ingest_job_store_update_skipped", error=str(job_exc))

                await _update_job_safe(
                    status="PROCESSING",
                    stage=doc.stage,
                    progress_percent=65,
                    chunks_done=0,
                    chunks_total=total_chunks,
                )

                async def _on_batch(done: int, total: int) -> None:
                    progress_state["done"] = done
                    progress_state["total"] = total
                    doc.status = "processing"
                    doc.stage = f"Processing: {done} of {total} sections indexed"
                    doc.progress_percent = min(95, 65 + int(30 * (done / max(1, total))))
                    await db.commit()
                    await _update_job_safe(
                        status="PROCESSING",
                        stage=doc.stage,
                        progress_percent=doc.progress_percent,
                        chunks_done=done,
                        chunks_total=total,
                    )

                async def _mark_rate_wait() -> None:
                    doc.status = "processing"
                    doc.stage = "Waiting for the embedding service, resuming automatically"
                    await db.commit()
                    await _update_job_safe(
                        status="PROCESSING",
                        stage=doc.stage,
                        progress_percent=doc.progress_percent,
                        chunks_done=progress_state["done"],
                        chunks_total=progress_state["total"],
                    )

                def _on_rate_wait(_wait_s: float) -> None:
                    try:
                        fut = asyncio.run_coroutine_threadsafe(_mark_rate_wait(), loop)
                        fut.result(timeout=5.0)
                    except Exception:
                        pass

                try:
                    await upsert_document_chunks(
                        db,
                        doc.id,
                        chunks,
                        doc_hash=doc_sig,
                        batch_size=cfg.GEMINI_EMBED_BATCH_SIZE,
                        on_batch=_on_batch,
                        clear_existing=clear_existing,
                        deadline_monotonic=deadline_monotonic,
                        on_rate_wait=_on_rate_wait,
                    )
                except RateLimitBudgetTimeoutError as wait_exc:
                    if continuation < cfg.INGEST_MAX_CONTINUATIONS:
                        get_queue_backend().enqueue_ingest(
                            {
                                "document_id": document_id,
                                "bucket": cfg.S3_BUCKET,
                                "key": doc.storage_key,
                                "continuation": continuation + 1,
                            },
                            delay_seconds=cfg.INGEST_CONTINUATION_DELAY_SECONDS,
                        )
                        doc.status = "processing"
                        doc.stage = "Waiting for the embedding service, resuming automatically"
                        doc.error = None
                        await db.commit()
                        await _update_job_safe(
                            status="PROCESSING",
                            stage=doc.stage,
                            progress_percent=doc.progress_percent,
                            chunks_done=progress_state["done"],
                            chunks_total=progress_state["total"],
                        )
                        logger.info(
                            "ingest_continuation_scheduled",
                            document_id=document_id,
                            continuation=continuation + 1,
                            done=progress_state["done"],
                            total=total_chunks,
                            delay_s=cfg.INGEST_CONTINUATION_DELAY_SECONDS,
                            reason=str(wait_exc)[:200],
                        )
                        return "continued"
                    raise RuntimeError(
                        "Automatic continuation limit reached while waiting on rate limits"
                    ) from wait_exc

                if (
                    doc.filename.lower().endswith(".pdf")
                    and not cfg.ALLOW_LOCAL_FALLBACKS
                    and not cfg.is_aws_mode
                ):
                    from app.services.ingestion.multimodal import extract_pdf_figure_chunks

                    async def _bg_figures() -> None:
                        try:
                            fig_chunks = await extract_pdf_figure_chunks(
                                raw_bytes,
                                document_id=str(doc.id),
                                filename=doc.filename,
                                department=doc.department,
                                visibility=doc.visibility,
                                allowed_roles=allowed_roles,
                                owner_id=str(doc.owner_id),
                                start_chunk_index=len(chunks),
                                max_figures=cfg.MAX_FIGURES_PER_DOC,
                            )
                            if fig_chunks:
                                await upsert_document_chunks(
                                    None, doc.id, chunks + fig_chunks, doc_hash=doc_sig
                                )
                                async with factory() as bg_db:
                                    bg_doc = (
                                        await bg_db.execute(
                                            select(Document).where(Document.id == doc.id)
                                        )
                                    ).scalar_one_or_none()
                                    if bg_doc is not None:
                                        cov = dict(bg_doc.coverage_report or {})
                                        cov["figures_analysed"] = len(fig_chunks)
                                        cov["chunks"] = len(chunks) + len(fig_chunks)
                                        bg_doc.coverage_report = cov
                                        n_fig = len(fig_chunks)
                                        bg_doc.stage = (
                                            f"indexed (figures analysed: {n_fig}/{n_fig})"
                                        )
                                        await bg_db.commit()
                        except Exception as exc:
                            logger.warning("bg_figure_extraction_failed", error=str(exc))

                    asyncio.create_task(_bg_figures())
            except ImportError:
                logger.info("vector_store_not_yet_wired", document_id=document_id)

            doc.status = "indexed"
            doc.stage = "indexed"
            doc.progress_percent = 100
            doc.error = None
            await db.commit()

            if doc.filename.lower().endswith((".csv", ".xlsx", ".xls")):
                try:
                    from app.services.sql.text_to_sql import register_tabular_dataset

                    register_tabular_dataset(
                        raw_bytes,
                        dataset_id=str(doc.id),
                        filename=doc.filename,
                        owner_id=str(doc.owner_id),
                        department=doc.department,
                        visibility=doc.visibility,
                        allowed_roles=allowed_roles,
                    )
                except Exception as exc:
                    logger.warning(
                        "dataset_register_failed", document_id=document_id, error=str(exc)
                    )

            try:
                from app.services.graph.knowledge_graph import extract_and_store_graph
                from app.services.llm.provider import get_helper_llm_provider

                g_llm = None
                try:
                    g_llm = get_helper_llm_provider()
                except Exception:
                    pass
                await extract_and_store_graph(
                    pages, document_id=str(doc.id), filename=doc.filename, llm=g_llm
                )
            except Exception as exc:
                logger.warning("graph_ingestion_failed", document_id=document_id, error=str(exc))
            elapsed = time.perf_counter() - start
            INGESTION_DURATION.observe(elapsed)
            logger.info(
                "document_indexed",
                document_id=document_id,
                pages=doc.page_count,
                chunks=len(chunks),
                duration_s=round(elapsed, 2),
            )
            return "indexed"
        except Exception as exc:
            from app.services.retrieval.embed_limiter import sanitize_provider_error

            doc.status = "failed"
            doc.stage = "failed"
            doc.error = sanitize_provider_error(exc)
            await db.commit()
            logger.exception("document_ingestion_failed", document_id=document_id, error=str(exc))
            raise
