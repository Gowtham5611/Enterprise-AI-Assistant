"""Re-embed and re-index all indexed documents using the active embedding model version."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.logging import get_logger  # noqa: E402
from app.db.models import Document  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402
from app.services import storage  # noqa: E402
from app.services.ingestion.cards import (  # noqa: E402
    detect_document_version,
    generate_document_card_chunks,
)
from app.services.ingestion.chunker import chunk_pages  # noqa: E402
from app.services.ingestion.parsers import ParsedPage, parse_document  # noqa: E402
from app.services.retrieval.vector_store import (  # noqa: E402
    get_indexed_doc_hashes,
    upsert_document_chunks,
)

logger = get_logger(__name__)


async def reindex_all(use_llm_cards: bool = True, skip_unchanged: bool = True) -> int:
    """Re-parse (if needed), re-chunk, generate cards, and re-index docs (skipping unchanged)."""
    factory = get_session_factory()
    settings = get_settings()
    indexed_hashes = get_indexed_doc_hashes() if skip_unchanged else {}
    total_chunks = 0
    llm_for_card = None
    if use_llm_cards:
        try:
            from app.services.llm.provider import get_llm_provider

            llm_for_card = get_llm_provider()
        except Exception as exc:
            logger.warning("reindex_card_llm_unavailable", error=str(exc))

    async with factory() as db:
        result = await db.execute(
            select(Document)
            .options(selectinload(Document.access_entries))
            .where(Document.status == "indexed")
        )
        docs = result.scalars().all()
        for doc in docs:
            import hashlib

            raw_bytes: bytes | None = None
            try:
                raw_bytes = storage.download_bytes(doc.storage_key)
                file_hash = hashlib.sha256(raw_bytes).hexdigest()
            except Exception:
                file_hash = str(doc.size or doc.id)
            doc_sig = f"{file_hash}:{settings.EMBEDDING_MODEL}"
            if skip_unchanged and indexed_hashes.get(str(doc.id)) == doc_sig:
                logger.info("reindex_skipped_unchanged", filename=doc.filename)
                continue
            pages: list[ParsedPage] = []
            try:
                if raw_bytes is None:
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
            except Exception:
                pages = [
                    ParsedPage(
                        page_number=int(p.get("page", 1)),
                        text=str(p.get("text", "")),
                        section_title=p.get("section_title"),
                    )
                    for p in (doc.extracted_pages or [])
                ]
            if not pages:
                continue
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

            count = await upsert_document_chunks(db, doc.id, chunks, doc_hash=doc_sig)
            total_chunks += count
            logger.info("reindexed_document", filename=doc.filename, chunks=count)
        await db.commit()
    return total_chunks


if __name__ == "__main__":
    n = asyncio.run(reindex_all())
    print(f"Reindexed {n} chunks across all indexed documents.")
