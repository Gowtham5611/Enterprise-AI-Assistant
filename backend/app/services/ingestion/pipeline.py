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

            doc.status = "embedding"
            await db.commit()

            # Index chunks in Qdrant if retrieval service is available
            try:
                from app.services.retrieval.vector_store import upsert_document_chunks

                await upsert_document_chunks(db, doc.id, chunks)
            except ImportError:
                logger.info("vector_store_not_yet_wired", document_id=document_id)

            doc.status = "indexed"
            doc.error = None
            await db.commit()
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
