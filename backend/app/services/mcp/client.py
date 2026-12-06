"""MCP client used by agents and admin diagnostics to invoke configured MCP tools."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import McpToolLog, User
from app.services.agents.sandbox import execute_in_sandbox
from app.services.permissions import apply_document_access_filter, can_access_document
from app.services.retrieval.hybrid import hybrid_retrieve
from app.services.retrieval.reranker import rerank_chunks

logger = get_logger(__name__)
CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


def load_mcp_servers() -> list[dict[str, Any]]:
    """Load configured MCP servers from config.json."""
    if not CONFIG_PATH.exists():
        return []
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return list(data.get("servers", []))


async def call_mcp_tool(
    db: AsyncSession,
    user: User,
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Invoke an MCP tool, enforce permissions, and persist an audit log in mcp_tool_logs."""
    t0 = time.perf_counter()
    status_str = "success"
    error_msg: str | None = None
    output: Any = None

    try:
        if server_name != "enterprise-rag":
            raise ValueError(f"MCP server '{server_name}' is not enabled or unreachable")

        if tool_name == "search_documents":
            query = str(arguments.get("query", ""))
            limit = int(arguments.get("limit", 6))
            candidates = await hybrid_retrieve(db, user, query)
            reranked = await rerank_chunks(db, query, candidates, top_k=limit)
            output = [
                {
                    "document_id": c.document_id,
                    "filename": c.filename,
                    "page": c.page,
                    "snippet": c.text[:400],
                    "score": round(c.score, 4),
                }
                for c in reranked
            ]
        elif tool_name == "list_documents":
            from sqlalchemy import select

            from app.db.models import Document

            search = str(arguments.get("search", ""))
            stmt = apply_document_access_filter(select(Document), user)
            if search:
                stmt = stmt.where(Document.filename.ilike(f"%{search}%"))
            docs = (await db.execute(stmt.limit(50))).scalars().all()
            output = [
                {
                    "id": str(d.id),
                    "filename": d.filename,
                    "status": d.status,
                    "visibility": d.visibility,
                }
                for d in docs
            ]
        elif tool_name == "get_document":
            from sqlalchemy import select
            from sqlalchemy.orm import selectinload

            from app.db.models import Document

            doc_id = uuid.UUID(str(arguments["document_id"]))
            res = await db.execute(
                select(Document)
                .options(selectinload(Document.access_entries))
                .where(Document.id == doc_id)
            )
            doc = res.scalar_one_or_none()
            if doc is None or not can_access_document(user, doc):
                raise PermissionError("Document not found or permission denied")
            output = {
                "id": str(doc.id),
                "filename": doc.filename,
                "page_count": doc.page_count,
                "pages": doc.extracted_pages,
            }
        elif tool_name == "run_calculation":
            sb = execute_in_sandbox(str(arguments.get("code", "")))
            output = {
                "success": sb.success,
                "result": sb.result,
                "stdout": sb.stdout,
                "error": sb.error,
            }
        else:
            raise ValueError(f"Unknown MCP tool '{tool_name}'")
    except Exception as exc:
        status_str = "error"
        error_msg = str(exc)
        output = {"error": error_msg}

    latency_ms = int((time.perf_counter() - t0) * 1000)
    db.add(
        McpToolLog(
            user_id=user.id,
            server_name=server_name,
            tool_name=tool_name,
            arguments=arguments,
            status=status_str,
            latency_ms=latency_ms,
            error=error_msg,
        )
    )
    await db.commit()
    return {"status": status_str, "latency_ms": latency_ms, "output": output}
