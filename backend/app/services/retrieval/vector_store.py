"""Qdrant vector store with dense + sparse BM25 vectors and permission filtering."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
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
    is_placeholder: bool = False
    doc_version: str | None = None
    image_path: str | None = None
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
        ):
            client.create_payload_index(
                collection_name=collection,
                field_name=field_name,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        logger.info("qdrant_collection_created", collection=collection, dim=vector_size)
    return collection


async def upsert_document_chunks(
    db: AsyncSession | None,
    document_id: uuid.UUID,
    chunks: list[DocumentChunk],
    doc_hash: str = "",
    batch_size: int = 64,
    on_batch: Any | None = None,
) -> int:
    """Embed and upsert document chunks in batches of 64 into Qdrant."""
    if not chunks:
        return 0

    provider = await get_active_embedding_provider(db)
    collection = ensure_collection(provider.dimension)
    client = get_qdrant_client()

    # Delete existing vectors for idempotent re-indexing
    await delete_document_vectors(document_id)

    total_batches = max(1, (len(chunks) + batch_size - 1) // batch_size)
    total_points = 0
    for batch_idx in range(total_batches):
        batch_chunks = chunks[batch_idx * batch_size : (batch_idx + 1) * batch_size]
        texts = [c.search_text or c.text for c in batch_chunks]
        dense_vecs = provider.embed_documents(texts)
        sparse_vecs = encode_sparse_bm25(texts)

        points: list[PointStruct] = []
        for chunk, dense, (sp_idx, sp_val) in zip(
            batch_chunks, dense_vecs, sparse_vecs, strict=False
        ):
            id_seed = (
                f"{doc_hash}:{chunk.chunk_index}"
                if doc_hash
                else f"{chunk.document_id}:{chunk.chunk_index}"
            )
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, id_seed))
            points.append(
                PointStruct(
                    id=point_id,
                    vector={
                        "dense": dense,
                        "sparse": SparseVector(indices=sp_idx, values=sp_val),
                    },
                    payload={
                        "document_id": chunk.document_id,
                        "filename": chunk.filename,
                        "page": chunk.page,
                        "section_title": chunk.section_title,
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                        "department": chunk.department,
                        "visibility": chunk.visibility,
                        "allowed_roles": chunk.allowed_roles,
                        "owner_id": chunk.owner_id,
                        "chunk_type": chunk.chunk_type,
                        "is_placeholder": chunk.is_placeholder,
                        "doc_version": chunk.doc_version,
                        "doc_hash": doc_hash,
                        "image_path": chunk.image_path,
                        "bbox": chunk.bbox,
                    },
                )
            )
        client.upsert(collection_name=collection, points=points, wait=True)
        total_points += len(points)
        if on_batch is not None:
            on_batch(batch_idx + 1, total_batches)
    return total_points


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
        is_placeholder=bool(payload.get("is_placeholder", False)),
        doc_version=payload.get("doc_version"),
        image_path=payload.get("image_path"),
        bbox=payload.get("bbox"),
    )


def search_dense(
    user: User,
    query_vector: list[float],
    limit: int = 30,
    document_ids: list[uuid.UUID | str] | None = None,
) -> list[RetrievedChunk]:
    """Run permission-filtered dense vector search."""
    settings = get_settings()
    client = get_qdrant_client()
    existing = [c.name for c in client.get_collections().collections]
    if settings.QDRANT_COLLECTION not in existing:
        return []

    q_filter = build_qdrant_permission_filter(user, document_ids=document_ids)
    resp = client.query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=query_vector,
        using="dense",
        query_filter=q_filter,
        limit=limit,
        with_payload=True,
    )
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
    existing = [c.name for c in client.get_collections().collections]
    if settings.QDRANT_COLLECTION not in existing:
        return []

    q_filter = build_qdrant_permission_filter(user, document_ids=document_ids)
    resp = client.query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=SparseVector(indices=sparse_indices, values=sparse_values),
        using="sparse",
        query_filter=q_filter,
        limit=limit,
        with_payload=True,
    )
    return [_point_to_hit(p) for p in resp.points]
