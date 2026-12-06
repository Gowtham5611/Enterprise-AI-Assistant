"""Document ingestion pipeline: queued -> parsing -> chunking -> embedding -> indexed."""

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


async def ingest_document(document_id: str) -> None:
    """Run the full ingestion pipeline for a single document."""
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

        try:
            doc.status = "parsing"
            doc.error = None
            await db.commit()

            raw_bytes = storage.download_bytes(doc.storage_key)
            pages = parse_document(raw_bytes, doc.filename, doc.mime)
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

            card, card_chunks = await generate_document_card_chunks(
                pages,
                document_id=str(doc.id),
                filename=doc.filename,
                department=doc.department,
                visibility=doc.visibility,
                allowed_roles=allowed_roles,
                owner_id=str(doc.owner_id),
                start_chunk_index=len(chunks),
                llm=llm_for_card,
            )
            doc_version = await detect_document_version(db, doc, card)
            if doc_version:
                for c in chunks + card_chunks:
                    c.doc_version = doc_version
            chunks.extend(card_chunks)

            from app.config import get_settings

            cfg = get_settings()
            if cfg.CONTEXTUAL_RETRIEVAL:
                from app.services.ingestion.contextual import contextualize_chunks

                helper_llm = None
                try:
                    from app.services.llm.provider import get_helper_llm_provider

                    helper_llm = get_helper_llm_provider()
                except Exception:
                    pass
                doc_title = card.get("title", {}).get("value", doc.filename)
                if not doc_title or doc_title == "not stated":
                    doc_title = doc.filename
                await contextualize_chunks(chunks, doc_title=doc_title, llm=helper_llm)

            doc.status = "embedding"
            await db.commit()

            # Index chunks in Qdrant if retrieval service is available
            try:
                import hashlib

                from app.config import get_settings
                from app.services.retrieval.vector_store import upsert_document_chunks

                file_hash = hashlib.sha256(raw_bytes).hexdigest()
                doc_sig = f"{file_hash}:{get_settings().EMBEDDING_MODEL}"
                await upsert_document_chunks(db, doc.id, chunks, doc_hash=doc_sig)

                if (
                    doc.filename.lower().endswith(".pdf")
                    and not get_settings().ALLOW_LOCAL_FALLBACKS
                ):
                    import asyncio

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
                            )
                            if fig_chunks:
                                await upsert_document_chunks(
                                    None, doc.id, chunks + fig_chunks, doc_hash=doc_sig
                                )
                        except Exception as exc:
                            logger.warning("bg_figure_extraction_failed", error=str(exc))

                    asyncio.create_task(_bg_figures())
            except ImportError:
                logger.info("vector_store_not_yet_wired", document_id=document_id)

            doc.status = "indexed"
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
        except Exception as exc:
            doc.status = "failed"
            doc.error = str(exc)[:2000]
            await db.commit()
            logger.exception("document_ingestion_failed", document_id=document_id, error=str(exc))
            raise
