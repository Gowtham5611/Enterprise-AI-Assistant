"""Qdrant vector store with dense + sparse BM25 vectors and permission filtering."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    Modifier,
    PayloadSchemaType,
    PointStruct,
    SparseIndexParams,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import User
from app.services.ingestion.chunker import DocumentChunk
from app.services.permissions import build_qdrant_permission_filter
from app.services.retrieval.embeddings import encode_sparse_bm25, get_active_embedding_provider

logger = get_logger(__name__)

_qdrant_client: QdrantClient | None = None
_text_hash_index_ensured: set[str] = set()
_verified_collections: set[str] = set()


@dataclass
class RetrievedChunk:
    """Vector search hit with chunk text, metadata, and score."""

    chunk_id: str
    document_id: str
    filename: str
    page: int
    section_title: str | None
    chunk_index: int
    text: str
    score: float
    department: str
    visibility: str
    chunk_type: str = "content"
    source_type: str = "text"
    is_placeholder: bool = False
    doc_version: str | None = None
    image_path: str | None = None
    image_key: str | None = None
    caption: str | None = None
    bbox: list[float] | None = None


def get_qdrant_client() -> QdrantClient:
    """Return a singleton QdrantClient (supports `memory://` and `local://<path>`)."""
    global _qdrant_client
    if _qdrant_client is None:
        settings = get_settings()
        if settings.QDRANT_URL == "memory://":
            _qdrant_client = QdrantClient(":memory:")
        elif settings.QDRANT_URL.startswith("local://"):
            from pathlib import Path

            local_path = Path(settings.QDRANT_URL[len("local://") :]).resolve()
            local_path.mkdir(parents=True, exist_ok=True)
            _qdrant_client = QdrantClient(path=str(local_path))
        else:
            _qdrant_client = QdrantClient(
                url=settings.QDRANT_URL,
                api_key=settings.QDRANT_API_KEY or None,
                timeout=30.0,
            )
    return _qdrant_client


def get_indexed_doc_hashes() -> dict[str, str]:
    """Return {document_id: doc_hash} for documents already stored in Qdrant."""
    settings = get_settings()
    client = get_qdrant_client()
    try:
        existing = [c.name for c in client.get_collections().collections]
        if settings.QDRANT_COLLECTION not in existing:
            return {}
        hashes: dict[str, str] = {}
        offset = None
        while True:
            points, next_offset = client.scroll(
                collection_name=settings.QDRANT_COLLECTION,
                limit=256,
                offset=offset,
                with_payload=["document_id", "doc_hash"],
                with_vectors=False,
            )
            for p in points:
                pl = p.payload or {}
                did = str(pl.get("document_id", ""))
                dh = str(pl.get("doc_hash", ""))
                if did and dh:
                    hashes[did] = dh
            if next_offset is None:
                break
            offset = next_offset
        return hashes
    except Exception:
        return {}


def set_qdrant_client(client: QdrantClient | None) -> None:
    """Override the Qdrant client (used in unit tests)."""
    global _qdrant_client
    _qdrant_client = client
    _text_hash_index_ensured.clear()
    _verified_collections.clear()


def ensure_collection(vector_size: int = 384) -> str:
    """Create the Qdrant collection and payload indexes if they do not exist."""
    settings = get_settings()
    collection = settings.QDRANT_COLLECTION
    client = get_qdrant_client()

    existing = [c.name for c in client.get_collections().collections]
    if collection not in existing:
        client.create_collection(
            collection_name=collection,
            vectors_config={
                "dense": VectorParams(size=vector_size, distance=Distance.COSINE),
            },
            sparse_vectors_config={
                "sparse": SparseVectorParams(
                    index=SparseIndexParams(on_disk=False),
                    modifier=Modifier.IDF,
                )
            },
        )
        for field_name in (
            "document_id",
            "department",
            "visibility",
            "allowed_roles",
            "owner_id",
            "chunk_type",
            "source_type",
            "text_hash",
        ):
            client.create_payload_index(
                collection_name=collection,
                field_name=field_name,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        logger.info("qdrant_collection_created", collection=collection, dim=vector_size)
        _text_hash_index_ensured.add(collection)
        _verified_collections.add(collection)
    elif collection not in _text_hash_index_ensured:
        _verified_collections.add(collection)
        try:
            client.create_payload_index(
                collection_name=collection,
                field_name="text_hash",
                field_schema=PayloadSchemaType.KEYWORD,
            )
            _text_hash_index_ensured.add(collection)
        except Exception as exc:
            logger.debug("qdrant_text_hash_index_skipped", error=str(exc))
    return collection


def _chunk_point_id(chunk: DocumentChunk, doc_hash: str) -> str:
    id_seed = (
        f"{doc_hash}:{chunk.chunk_index}"
        if doc_hash
        else f"{chunk.document_id}:{chunk.chunk_index}"
    )
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, id_seed))


def _chunk_text_hash(chunk: DocumentChunk) -> str:
    raw = (chunk.search_text or chunk.text or "").encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _existing_point_ids(
    client: QdrantClient, collection: str, point_ids: list[str]
) -> set[str]:
    """Return subset of `point_ids` already persisted in Qdrant for resume support."""
    found: set[str] = set()
    if not point_ids:
        return found
    for idx in range(0, len(point_ids), 100):
        slice_ids = point_ids[idx : idx + 100]
        try:
            pts = client.retrieve(
                collection_name=collection,
                ids=slice_ids,
                with_payload=False,
                with_vectors=False,
            )
            for p in pts or []:
                found.add(str(p.id))
        except Exception as exc:
            logger.debug("qdrant_resume_lookup_skipped", error=str(exc))
            return found
    return found


def _lookup_owner_text_vectors(
    client: QdrantClient,
    collection: str,
    owner_id: str,
    text_hashes: list[str],
) -> dict[str, list[float]]:
    """Reuse dense vectors already indexed by the same owner for identical chunk text."""
    cached: dict[str, list[float]] = {}
    unique_hashes = list({h for h in text_hashes if h})
    if not owner_id or not unique_hashes:
        return cached
    for idx in range(0, len(unique_hashes), 64):
        batch_hashes = unique_hashes[idx : idx + 64]
        try:
            pts, _ = client.scroll(
                collection_name=collection,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="owner_id", match=MatchValue(value=str(owner_id))),
                        FieldCondition(key="text_hash", match=MatchAny(any=batch_hashes)),
                    ]
                ),
                limit=len(batch_hashes) * 2,
                with_payload=["text_hash"],
                with_vectors=["dense"],
            )
            for pt in pts or []:
                pl = pt.payload or {}
                th = str(pl.get("text_hash", ""))
                vec = pt.vector
                dense = vec.get("dense") if isinstance(vec, dict) else vec
                if th and isinstance(dense, list) and th not in cached:
                    cached[th] = [float(x) for x in dense]
        except Exception as exc:
            logger.debug("qdrant_owner_hash_lookup_skipped", error=str(exc))
            return cached
    return cached


def _call_embed_documents(
    provider: Any,
    texts: list[str],
    *,
    deadline_monotonic: float | None = None,
    on_rate_wait: Any | None = None,
) -> list[list[float]]:
    sig = inspect.signature(provider.embed_documents)
    kwargs: dict[str, Any] = {}
    if "deadline_monotonic" in sig.parameters:
        kwargs["deadline_monotonic"] = deadline_monotonic
    if "on_rate_wait" in sig.parameters:
        kwargs["on_rate_wait"] = on_rate_wait
    return list(provider.embed_documents(texts, **kwargs))


async def upsert_document_chunks(
    db: AsyncSession | None,
    document_id: uuid.UUID,
    chunks: list[DocumentChunk],
    doc_hash: str = "",
    batch_size: int | None = None,
    on_batch: Any | None = None,
    *,
    clear_existing: bool = True,
    deadline_monotonic: float | None = None,
    on_rate_wait: Any | None = None,
) -> int:
    """Embed and upsert document chunks incrementally into Qdrant with resume support."""
    if not chunks:
        return 0

    settings = get_settings()
    effective_batch = max(1, int(batch_size or settings.GEMINI_EMBED_BATCH_SIZE))

    provider = await get_active_embedding_provider(db)
    collection = ensure_collection(provider.dimension)
    client = get_qdrant_client()

    if clear_existing:
        await delete_document_vectors(document_id)
        existing_ids: set[str] = set()
    else:
        all_ids = [_chunk_point_id(c, doc_hash) for c in chunks]
        existing_ids = _existing_point_ids(client, collection, all_ids)

    total_chunks = len(chunks)
    pending: list[tuple[DocumentChunk, str, str]] = []
    for chunk in chunks:
        pid = _chunk_point_id(chunk, doc_hash)
        if pid in existing_ids:
            continue
        pending.append((chunk, pid, _chunk_text_hash(chunk)))

    done_count = total_chunks - len(pending)
    if existing_ids:
        logger.info(
            "qdrant_resume_skipping_existing",
            document_id=str(document_id),
            skipped=done_count,
            remaining=len(pending),
        )
        if on_batch is not None:
            res = on_batch(done_count, total_chunks)
            if inspect.isawaitable(res):
                await res

    if not pending:
        return total_chunks

    owner_id = str(chunks[0].owner_id)
    reusable_vectors = _lookup_owner_text_vectors(
        client,
        collection,
        owner_id,
        [th for _, _, th in pending],
    )

    total_batches = max(1, (len(pending) + effective_batch - 1) // effective_batch)
    for batch_idx in range(total_batches):
        slice_items = pending[batch_idx * effective_batch : (batch_idx + 1) * effective_batch]
        texts_all = [c.search_text or c.text for c, _, _ in slice_items]
        sparse_vecs = encode_sparse_bm25(texts_all)

        to_embed_indices: list[int] = []
        to_embed_texts: list[str] = []
        dense_by_pos: list[list[float] | None] = [None] * len(slice_items)

        for pos, (chunk, _pid, th) in enumerate(slice_items):
            if th in reusable_vectors and len(reusable_vectors[th]) == provider.dimension:
                dense_by_pos[pos] = reusable_vectors[th]
            else:
                to_embed_indices.append(pos)
                to_embed_texts.append(chunk.search_text or chunk.text)

        if to_embed_texts:
            embedded = await asyncio.to_thread(
                _call_embed_documents,
                provider,
                to_embed_texts,
                deadline_monotonic=deadline_monotonic,
                on_rate_wait=on_rate_wait,
            )
            for idx_pos, vec in zip(to_embed_indices, embedded, strict=False):
                dense_by_pos[idx_pos] = vec
                reusable_vectors[slice_items[idx_pos][2]] = vec

        points: list[PointStruct] = []
        for (chunk, point_id, th), dense, (sp_idx, sp_val) in zip(
            slice_items, dense_by_pos, sparse_vecs, strict=False
        ):
            points.append(
                PointStruct(
                    id=point_id,
                    vector={
                        "dense": dense or [0.0] * provider.dimension,
                        "sparse": SparseVector(indices=sp_idx, values=sp_val),
                    },
                    payload={
                        "document_id": chunk.document_id,
                        "filename": chunk.filename,
                        "page": chunk.page,
                        "section_title": chunk.section_title,
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                        "text_hash": th,
                        "department": chunk.department,
                        "visibility": chunk.visibility,
                        "allowed_roles": chunk.allowed_roles,
                        "owner_id": chunk.owner_id,
                        "chunk_type": chunk.chunk_type,
                        "source_type": chunk.source_type,
                        "is_placeholder": chunk.is_placeholder,
                        "doc_version": chunk.doc_version,
                        "doc_hash": doc_hash,
                        "image_path": chunk.image_path,
                        "image_key": chunk.image_key,
                        "caption": chunk.caption,
                        "bbox": chunk.bbox,
                    },
                )
            )
        client.upsert(collection_name=collection, points=points, wait=True)
        done_count += len(points)
        if on_batch is not None:
            res = on_batch(done_count, total_chunks)
            if inspect.isawaitable(res):
                await res
    return total_chunks


async def update_document_permissions_in_qdrant(
    document_id: uuid.UUID,
    visibility: str,
    department: str,
    allowed_roles: list[str],
) -> None:
    """Update permission payload fields on all Qdrant points for `document_id` immediately."""
    settings = get_settings()
    client = get_qdrant_client()
    try:
        client.set_payload(
            collection_name=settings.QDRANT_COLLECTION,
            payload={
                "visibility": visibility,
                "department": department,
                "allowed_roles": allowed_roles,
            },
            points=Filter(
                must=[
                    FieldCondition(
                        key="document_id",
                        match=MatchValue(value=str(document_id)),
                    )
                ]
            ),
            wait=True,
        )
    except Exception as exc:
        logger.warning("qdrant_set_payload_failed", document_id=str(document_id), error=str(exc))


async def delete_document_vectors(document_id: uuid.UUID) -> None:
    """Delete all Qdrant points belonging to a document."""
    settings = get_settings()
    client = get_qdrant_client()
    try:
        existing = [c.name for c in client.get_collections().collections]
        if settings.QDRANT_COLLECTION not in existing:
            return
        client.delete(
            collection_name=settings.QDRANT_COLLECTION,
            points_selector=Filter(
                must=[FieldCondition(key="document_id", match=MatchValue(value=str(document_id)))]
            ),
            wait=True,
        )
    except Exception as exc:
        logger.warning("qdrant_delete_warning", document_id=str(document_id), error=str(exc))


def _point_to_hit(point: Any) -> RetrievedChunk:
    payload = point.payload or {}
    return RetrievedChunk(
        chunk_id=str(point.id),
        document_id=str(payload.get("document_id", "")),
        filename=str(payload.get("filename", "")),
        page=int(payload.get("page", 1)),
        section_title=payload.get("section_title"),
        chunk_index=int(payload.get("chunk_index", 0)),
        text=str(payload.get("text", "")),
        score=float(getattr(point, "score", 0.0) or 0.0),
        department=str(payload.get("department", "")),
        visibility=str(payload.get("visibility", "private")),
        chunk_type=str(payload.get("chunk_type", "content")),
        source_type=str(payload.get("source_type", "text")),
        is_placeholder=bool(payload.get("is_placeholder", False)),
        doc_version=payload.get("doc_version"),
        image_path=payload.get("image_path"),
        image_key=payload.get("image_key"),
        caption=payload.get("caption"),
        bbox=payload.get("bbox"),
    )


def _collection_exists(client: QdrantClient, collection_name: str) -> bool:
    if collection_name in _verified_collections:
        return True
    existing = [c.name for c in client.get_collections().collections]
    if collection_name in existing:
        _verified_collections.add(collection_name)
        return True
    return False


def search_dense(
    user: User,
    query_vector: list[float],
    limit: int = 30,
    document_ids: list[uuid.UUID | str] | None = None,
) -> list[RetrievedChunk]:
    """Run permission-filtered dense vector search."""
    settings = get_settings()
    client = get_qdrant_client()
    if not _collection_exists(client, settings.QDRANT_COLLECTION):
        return []

    q_filter = build_qdrant_permission_filter(user, document_ids=document_ids)
    try:
        resp = client.query_points(
            collection_name=settings.QDRANT_COLLECTION,
            query=query_vector,
            using="dense",
            query_filter=q_filter,
            limit=limit,
            with_payload=True,
        )
    except Exception:
        _verified_collections.discard(settings.QDRANT_COLLECTION)
        raise
    return [_point_to_hit(p) for p in resp.points]


def search_sparse(
    user: User,
    sparse_indices: list[int],
    sparse_values: list[float],
    limit: int = 30,
    document_ids: list[uuid.UUID | str] | None = None,
) -> list[RetrievedChunk]:
    """Run permission-filtered sparse BM25 vector search."""
    settings = get_settings()
    client = get_qdrant_client()
    if not _collection_exists(client, settings.QDRANT_COLLECTION):
        return []

    q_filter = build_qdrant_permission_filter(user, document_ids=document_ids)
    try:
        resp = client.query_points(
            collection_name=settings.QDRANT_COLLECTION,
            query=SparseVector(indices=sparse_indices, values=sparse_values),
            using="sparse",
            query_filter=q_filter,
            limit=limit,
            with_payload=True,
        )
    except Exception:
        _verified_collections.discard(settings.QDRANT_COLLECTION)
        raise
    return [_point_to_hit(p) for p in resp.points]
