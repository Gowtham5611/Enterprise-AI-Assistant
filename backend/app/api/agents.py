"""Multi-agent orchestration endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import AgentRun, User
from app.deps import get_current_user, get_db, rate_limit_user
from app.schemas.agent import AgentRunOut, AgentRunRequest

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/run", response_model=None, dependencies=[Depends(rate_limit_user)])
async def run_agent(
    payload: AgentRunRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunOut | StreamingResponse:
    """Execute the multi-agent LangGraph workflow (JSON or SSE stream)."""
    from app.services.quotas import enforce_research_quota

    await enforce_research_quota(db, current_user)
    if payload.stream:
        from app.services.agents.graph import stream_agent_run

        return StreamingResponse(
            stream_agent_run(
                db,
                current_user,
                payload.task,
                document_ids=payload.document_ids,
                is_disconnected=request.is_disconnected,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    from app.config import get_settings

    settings = get_settings()
    if settings.active_queue_backend == "sqs" and settings.SQS_REPORT_QUEUE_URL:
        from app.services.job_store import get_job_store
        from app.services.queue_backend import get_queue_backend

        run = AgentRun(
            user_id=current_user.id,
            agent_type="supervisor",
            task=payload.task,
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
                "task": payload.task,
                "agent_type": "supervisor",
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
        payload.task,
        document_ids=payload.document_ids,
    )
    return AgentRunOut.model_validate(run)


@router.get("/runs", response_model=list[AgentRunOut])
async def list_agent_runs(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AgentRunOut]:
    """List agent runs for the current user (or all runs for admins)."""
    stmt = select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)
    if current_user.role != "admin":
        stmt = stmt.where(AgentRun.user_id == current_user.id)
    res = await db.execute(stmt)
    return [AgentRunOut.model_validate(r) for r in res.scalars().all()]


@router.get("/runs/{run_id}", response_model=AgentRunOut)
async def get_agent_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunOut:
    """Get details and step trace for a single agent run."""
    res = await db.execute(select(AgentRun).where(AgentRun.id == run_id))
    run = res.scalar_one_or_none()
    if run is None:
        raise NotFoundError("Agent run not found")
    if run.user_id != current_user.id and current_user.role != "admin":
        raise ForbiddenError("Cannot view another user's agent run")
    return AgentRunOut.model_validate(run)
