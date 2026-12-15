"""Research assistant endpoints (compare, summarize, report) and DOCX/PDF export."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import AgentRun, User
from app.deps import get_current_user, get_db, rate_limit_user
from app.schemas.agent import AgentRunOut, ResearchActionRequest

router = APIRouter(tags=["research"])


async def _run_research_action(
    action_label: str,
    payload: ResearchActionRequest,
    current_user: User,
    db: AsyncSession,
) -> AgentRunOut | StreamingResponse:
    from app.services.quotas import enforce_research_quota

    await enforce_research_quota(db, current_user)
    topic = payload.topic or "the selected documents"
    task = f"{action_label}: {topic}"
    if payload.stream:
        from app.services.agents.graph import stream_agent_run

        return StreamingResponse(
            stream_agent_run(
                db,
                current_user,
                task,
                document_ids=payload.document_ids,
                agent_type=action_label.lower().replace(" ", "_"),
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    from app.config import get_settings

    settings = get_settings()
    agent_type = action_label.lower().replace(" ", "_")
    if settings.active_queue_backend == "sqs" and settings.SQS_REPORT_QUEUE_URL:
        from app.services.job_store import get_job_store
        from app.services.queue_backend import get_queue_backend

        run = AgentRun(
            user_id=current_user.id,
            agent_type=agent_type,
            task=task,
            status="queued",
            steps=[],
        )
        db.add(run)
        await db.commit()
        await db.refresh(run)
        job_id = str(run.id)
        await get_job_store().put_job(
            {
                "job_id": job_id,
                "owner_id": str(current_user.id),
                "job_type": "report",
                "status": "QUEUED",
                "stage": "queued",
                "progress_percent": 0,
            }
        )
        get_queue_backend().enqueue_report(
            {
                "job_id": job_id,
                "run_id": job_id,
                "user_id": str(current_user.id),
                "task": task,
                "agent_type": agent_type,
                "document_ids": [str(d) for d in payload.document_ids],
            }
        )
        out = AgentRunOut.model_validate(run)
        out.job_id = job_id
        return out

    from app.services.agents.graph import execute_agent_run

    run = await execute_agent_run(
        db,
        current_user,
        task,
        document_ids=payload.document_ids,
        agent_type=agent_type,
    )
    return AgentRunOut.model_validate(run)


@router.post("/research/compare", response_model=None, dependencies=[Depends(rate_limit_user)])
async def compare_documents(
    payload: ResearchActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunOut | StreamingResponse:
    """Compare multiple documents and highlight key differences."""
    return await _run_research_action("Compare documents", payload, current_user, db)


@router.post("/research/summarize", response_model=None, dependencies=[Depends(rate_limit_user)])
async def summarize_documents(
    payload: ResearchActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunOut | StreamingResponse:
    """Summarize the selected documents."""
    return await _run_research_action("Summarize documents", payload, current_user, db)


@router.post("/research/report", response_model=None, dependencies=[Depends(rate_limit_user)])
async def generate_report(
    payload: ResearchActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunOut | StreamingResponse:
    """Generate a structured research report with quantitative analysis."""
    return await _run_research_action("Generate research report", payload, current_user, db)


@router.get("/reports/{run_id}/download")
async def download_report(
    run_id: uuid.UUID,
    format: Literal["docx", "pdf"] = Query("pdf"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download a completed agent report as DOCX or PDF."""
    res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
    run = res.scalar_one_or_none()
    if run is None:
        raise NotFoundError("Report run not found")
    if run.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot download another user's report")

    result = run.result or {}
    title = str(result.get("title") or f"Research Report: {run.task[:60]}")
    markdown = str(result.get("markdown") or "No report content generated.")

    if format == "docx":
        from app.services.reports.exporter import export_report_docx

        content = export_report_docx(title, markdown)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="report-{run.id}.docx"'},
        )

    from app.services.reports.exporter import export_report_pdf

    content = export_report_pdf(title, markdown)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report-{run.id}.pdf"'},
    )
