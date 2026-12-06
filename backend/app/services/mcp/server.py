"""MCP Server exposing permission-aware enterprise tools (stdio and streamable HTTP)."""

from __future__ import annotations

import argparse
import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.models import Document, User
from app.db.session import get_session_factory
from app.services.agents.graph import execute_agent_run
from app.services.agents.sandbox import execute_in_sandbox
from app.services.permissions import apply_document_access_filter, can_access_document
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.reranker import rerank_chunks

mcp = FastMCP("enterprise-rag")


async def _load_user(user_id: str) -> User | None:
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        return res.scalar_one_or_none()


@mcp.tool()
async def search_documents(query: str, user_id: str, limit: int = 6) -> list[dict[str, Any]]:
    """Search permitted enterprise documents using hybrid retrieval and reranking."""
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = res.scalar_one_or_none()
        if user is None or not user.is_active:
            return []
        candidates = await hybrid_retrieve(db, user, query)
        reranked = await rerank_chunks(db, query, candidates, top_k=limit)
        return [
            {
                "document_id": c.document_id,
                "filename": c.filename,
                "page": c.page,
                "snippet": c.text[:400],
                "score": round(c.score, 4),
            }
            for c in reranked
        ]


@mcp.tool()
async def get_document(document_id: str, user_id: str) -> dict[str, Any]:
    """Retrieve document metadata and extracted pages if the user has permission."""
    factory = get_session_factory()
    async with factory() as db:
        u_res = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = u_res.scalar_one_or_none()
        d_res = await db.execute(
            select(Document)
            .options(selectinload(Document.access_entries))
            .where(Document.id == uuid.UUID(document_id))
        )
        doc = d_res.scalar_one_or_none()
        if user is None or doc is None or not can_access_document(user, doc):
            return {"error": "Document not found or permission denied"}
        return {
            "id": str(doc.id),
            "filename": doc.filename,
            "status": doc.status,
            "visibility": doc.visibility,
            "department": doc.department,
            "page_count": doc.page_count,
            "pages": doc.extracted_pages,
        }


@mcp.tool()
async def list_documents(user_id: str, search: str = "") -> list[dict[str, Any]]:
    """List documents visible to the user."""
    factory = get_session_factory()
    async with factory() as db:
        u_res = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = u_res.scalar_one_or_none()
        if user is None:
            return []
        stmt = apply_document_access_filter(select(Document), user)
        if search:
            stmt = stmt.where(Document.filename.ilike(f"%{search}%"))
        docs = (await db.execute(stmt.limit(50))).scalars().all()
        return [
            {
                "id": str(d.id),
                "filename": d.filename,
                "status": d.status,
                "visibility": d.visibility,
                "department": d.department,
            }
            for d in docs
        ]


@mcp.tool()
async def run_calculation(code: str) -> dict[str, Any]:
    """Execute safe Python/pandas calculation code in the restricted sandbox."""
    res = execute_in_sandbox(code)
    return {
        "success": res.success,
        "result": res.result,
        "stdout": res.stdout,
        "error": res.error,
    }


@mcp.tool()
async def generate_report(
    task: str,
    user_id: str,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Run the multi-agent research workflow to generate a structured report."""
    factory = get_session_factory()
    async with factory() as db:
        u_res = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = u_res.scalar_one_or_none()
        if user is None:
            return {"error": "User not found"}
        doc_uuids = [uuid.UUID(d) for d in (document_ids or [])]
        run = await execute_agent_run(db, user, task, document_ids=doc_uuids, agent_type="mcp")
        return {
            "run_id": str(run.id),
            "status": run.status,
            "result": run.result,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Enterprise AI MCP Server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    args = parser.parse_args()
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
