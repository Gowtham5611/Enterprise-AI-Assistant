"""AWS Lambda SQS report/agent worker: runs LangGraph workflow and saves artifact to S3."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = _ROOT / "backend"
if _BACKEND.exists() and str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))


async def process_report_payload(payload: dict[str, Any]) -> str:
    """Execute a queued report/agent job and persist status + result artifact to S3/DynamoDB."""
    from sqlalchemy import select

    from app.db.models import User
    from app.db.session import get_session_factory
    from app.services.agents.graph import execute_agent_run
    from app.services.job_store import get_job_store
    from app.services.reports.exporter import export_report_pdf
    from app.storage import get_storage_backend

    job_id = str(payload["job_id"])
    user_id = uuid.UUID(str(payload["user_id"]))
    task = str(payload["task"])
    agent_type = str(payload.get("agent_type") or "supervisor")
    doc_ids = [uuid.UUID(str(d)) for d in payload.get("document_ids", [])]

    job_store = get_job_store()
    await job_store.update_job(
        job_id,
        owner_id=str(user_id),
        job_type="report",
        status="PROCESSING",
        stage="running_agents",
        progress_percent=20,
    )
    try:
        factory = get_session_factory()
        async with factory() as db:
            user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
            if user is None:
                raise RuntimeError(f"User {user_id} not found")
            run = await execute_agent_run(
                db,
                user,
                task,
                document_ids=doc_ids,
                agent_type=agent_type,
                run_id=uuid.UUID(job_id),
            )
            result = run.result or {}

        title = str(result.get("title") or f"Research Report: {task[:60]}")
        markdown = str(result.get("markdown") or "No report content generated.")
        pdf_bytes = export_report_pdf(title, markdown)
        report_key = f"reports/{user_id}/{job_id}/report.pdf"
        get_storage_backend().upload_bytes(report_key, pdf_bytes, "application/pdf")

        await job_store.update_job(
            job_id,
            owner_id=str(user_id),
            job_type="report",
            status="READY",
            stage="completed",
            progress_percent=100,
            result_key=report_key,
            result=result,
        )
        return report_key
    except Exception as exc:
        await job_store.update_job(
            job_id,
            owner_id=str(user_id),
            job_type="report",
            status="FAILED",
            stage="failed",
            error=str(exc)[:1000],
        )
        raise


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """SQS Lambda handler for long-running reports (up to 15 min) with partial batch failure."""
    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        msg_id = str(record.get("messageId") or "")
        try:
            body = json.loads(record.get("body") or "{}")
            asyncio.run(process_report_payload(body))
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "level": "ERROR",
                        "event": "report_worker_failed",
                        "messageId": msg_id,
                        "error": str(exc),
                    }
                )
            )
            if msg_id:
                failures.append({"itemIdentifier": msg_id})
    return {"batchItemFailures": failures}
