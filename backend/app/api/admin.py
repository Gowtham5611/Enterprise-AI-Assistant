"""Admin dashboard, user management, usage analytics, evals, models, and MCP endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.core.security import hash_password, validate_password_policy
from app.db.models import (
    AgentRun,
    AppSetting,
    AuditLog,
    Document,
    EvalRun,
    Feedback,
    McpToolLog,
    Message,
    ModelVersion,
    UsageLog,
    User,
)
from app.deps import get_current_user, get_db, require_roles
from app.schemas.auth import RoleType, UserOut, UserStatusType
from app.schemas.document import DocumentOut
from app.services.mcp.client import call_mcp_tool, load_mcp_servers
from app.services.permissions import apply_document_access_filter

router = APIRouter(prefix="/admin", tags=["admin"])
admin_only = Depends(require_roles("admin"))


class AdminUserCreate(BaseModel):
    """Admin-initiated user account creation."""

    email: EmailStr
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=10, max_length=128)
    role: RoleType = "employee"
    department: str = Field(default="Engineering", min_length=1, max_length=128)


class AdminUserUpdate(BaseModel):
    """Admin user role, department, status, or quota update."""

    role: RoleType | None = None
    department: str | None = None
    is_active: bool | None = None
    status: UserStatusType | None = None
    quota_max_documents: int | None = Field(default=None, ge=1, le=10000)
    quota_max_storage_mb: int | None = Field(default=None, ge=1, le=100000)
    quota_daily_chat_messages: int | None = Field(default=None, ge=1, le=50000)
    quota_daily_image_analyses: int | None = Field(default=None, ge=1, le=5000)
    quota_daily_research_jobs: int | None = Field(default=None, ge=1, le=1000)


class AdminUserApproveRequest(BaseModel):
    """Approve a pending user with role, department, and optional quota overrides."""

    role: RoleType = "employee"
    department: str | None = Field(default=None, min_length=1, max_length=128)
    quota_max_documents: int | None = Field(default=None, ge=1, le=10000)
    quota_max_storage_mb: int | None = Field(default=None, ge=1, le=100000)
    quota_daily_chat_messages: int | None = Field(default=None, ge=1, le=50000)
    quota_daily_image_analyses: int | None = Field(default=None, ge=1, le=5000)
    quota_daily_research_jobs: int | None = Field(default=None, ge=1, le=1000)


class BulkApproveRequest(BaseModel):
    """Bulk approve pending registration requests."""

    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    role: RoleType = "employee"
    department: str | None = Field(default=None, min_length=1, max_length=128)


class SettingUpdate(BaseModel):
    """Runtime setting toggle."""

    key: str
    value: dict[str, Any]


@router.get("/overview")
async def get_dashboard_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Summary metrics for the main /dashboard page (scoped by user permissions)."""
    doc_stmt = apply_document_access_filter(select(Document), current_user)
    docs = (await db.execute(doc_stmt.order_by(Document.created_at.desc()))).scalars().all()

    total_docs = len(docs)
    queue_docs = [
        {"id": str(d.id), "filename": d.filename, "status": d.status}
        for d in docs
        if d.status in {"queued", "parsing", "chunking", "embedding"}
    ]

    q_stmt = select(func.count(UsageLog.id))
    if current_user.role != "admin":
        q_stmt = q_stmt.where(UsageLog.user_id == current_user.id)
    total_questions = (await db.execute(q_stmt)).scalar() or 0

    recent_stmt = select(UsageLog).order_by(UsageLog.created_at.desc()).limit(10)
    if current_user.role != "admin":
        recent_stmt = recent_stmt.where(UsageLog.user_id == current_user.id)
    recent_logs = (await db.execute(recent_stmt)).scalars().all()

    pending_users_count = 0
    if current_user.role == "admin":
        pending_users_count = int(
            (
                await db.execute(
                    select(func.count(User.id)).where(User.status == "pending")
                )
            ).scalar()
            or 0
        )

    return {
        "total_documents": total_docs,
        "indexed_documents": sum(1 for d in docs if d.status == "indexed"),
        "total_questions": int(total_questions),
        "pending_users_count": pending_users_count,
        "processing_queue": queue_docs[:10],
        "recent_activity": [
            {
                "id": str(u.id),
                "query": u.query_text or u.endpoint,
                "latency_ms": u.latency_ms,
                "cache_hit": u.cache_hit,
                "created_at": u.created_at.isoformat(),
            }
            for u in recent_logs
        ],
        "top_documents": [
            {
                "id": str(d.id),
                "filename": d.filename,
                "department": d.department,
                "status": d.status,
            }
            for d in docs[:5]
        ],
    }


@router.get("/users", response_model=list[UserOut], dependencies=[admin_only])
async def list_users(
    status_filter: UserStatusType | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[UserOut]:
    """List all users (optionally filtered by account status)."""
    stmt = select(User).order_by(User.created_at.desc())
    if status_filter is not None:
        stmt = stmt.where(User.status == status_filter)
    res = await db.execute(stmt)
    return [UserOut.model_validate(u) for u in res.scalars().all()]


@router.post(
    "/users",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[admin_only],
)
async def create_user_by_admin(
    payload: AdminUserCreate,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> UserOut:
    """Create a user account as an administrator."""
    validate_password_policy(payload.password)
    email_norm = payload.email.strip().lower()
    existing = (await db.execute(select(User).where(User.email == email_norm))).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("An account with this email already exists")

    user = User(
        email=email_norm,
        name=payload.name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        department=payload.department.strip(),
        status="active",
        is_active=True,
        approved_by=admin_user.id,
        approved_at=datetime.now(UTC),
    )
    db.add(user)
    await db.flush()
    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="admin.user.create",
            resource_type="user",
            resource_id=str(user.id),
            details={"email": user.email, "role": user.role, "department": user.department},
        )
    )
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut, dependencies=[admin_only])
async def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> UserOut:
    """Update a user's role, department, status, or quota overrides."""
    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")

    if payload.role is not None:
        user.role = payload.role
    if payload.department is not None:
        user.department = payload.department.strip()
    if payload.status is not None:
        user.status = payload.status
        user.is_active = payload.status == "active"
        if payload.status == "active" and user.approved_at is None:
            user.approved_by = admin_user.id
            user.approved_at = datetime.now(UTC)
    elif payload.is_active is not None:
        user.is_active = payload.is_active
        user.status = "active" if payload.is_active else "disabled"
        if payload.is_active and user.approved_at is None:
            user.approved_by = admin_user.id
            user.approved_at = datetime.now(UTC)
    for field_name in (
        "quota_max_documents",
        "quota_max_storage_mb",
        "quota_daily_chat_messages",
        "quota_daily_image_analyses",
        "quota_daily_research_jobs",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(user, field_name, val)

    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="admin.user.update",
            resource_type="user",
            resource_id=str(user.id),
            details=payload.model_dump(exclude_none=True),
        )
    )
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


def _apply_approval_to_user(
    user: User,
    admin_user: User,
    *,
    role: RoleType,
    department: str | None,
    quotas: AdminUserApproveRequest | None = None,
) -> None:
    user.status = "active"
    user.is_active = True
    user.role = role
    if department:
        user.department = department.strip()
    elif user.requested_department:
        user.department = user.requested_department
    user.approved_by = admin_user.id
    user.approved_at = datetime.now(UTC)
    if quotas is not None:
        for field_name in (
            "quota_max_documents",
            "quota_max_storage_mb",
            "quota_daily_chat_messages",
            "quota_daily_image_analyses",
            "quota_daily_research_jobs",
        ):
            val = getattr(quotas, field_name)
            if val is not None:
                setattr(user, field_name, val)


@router.post("/users/{user_id}/approve", response_model=UserOut, dependencies=[admin_only])
async def approve_user(
    user_id: uuid.UUID,
    payload: AdminUserApproveRequest,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> UserOut:
    """Approve a pending user account with assigned role, department, and quotas."""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")

    _apply_approval_to_user(
        user,
        admin_user,
        role=payload.role,
        department=payload.department,
        quotas=payload,
    )
    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="admin.user.approve",
            resource_type="user",
            resource_id=str(user.id),
            details={"email": user.email, "role": user.role, "department": user.department},
        )
    )
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/users/bulk-approve", response_model=list[UserOut], dependencies=[admin_only])
async def bulk_approve_users(
    payload: BulkApproveRequest,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> list[UserOut]:
    """Approve multiple pending user accounts in one action."""
    res = await db.execute(select(User).where(User.id.in_(payload.user_ids)))
    users = list(res.scalars().all())
    for user in users:
        _apply_approval_to_user(
            user,
            admin_user,
            role=payload.role,
            department=payload.department,
        )
        db.add(
            AuditLog(
                user_id=admin_user.id,
                action="admin.user.approve",
                resource_type="user",
                resource_id=str(user.id),
                details={"email": user.email, "role": user.role, "bulk": True},
            )
        )
    await db.commit()
    for user in users:
        await db.refresh(user)
    return [UserOut.model_validate(u) for u in users]


@router.post("/users/{user_id}/reject", response_model=UserOut, dependencies=[admin_only])
async def reject_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> UserOut:
    """Reject and disable a pending user account."""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")

    user.status = "disabled"
    user.is_active = False
    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="admin.user.reject",
            resource_type="user",
            resource_id=str(user.id),
            details={"email": user.email},
        )
    )
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/permissions", response_model=list[DocumentOut], dependencies=[admin_only])
async def list_all_document_permissions(
    db: AsyncSession = Depends(get_db),
) -> list[DocumentOut]:
    """List all documents and their visibility/role permissions."""
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.access_entries))
        .order_by(Document.created_at.desc())
        .limit(200)
    )
    return [DocumentOut.model_validate(d) for d in res.scalars().all()]


@router.get("/usage", dependencies=[admin_only])
async def get_usage_stats(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Compute usage, token, latency p50/p95, cache hit rate, and unanswered questions."""
    since = datetime.now(UTC) - timedelta(days=30)
    logs = (
        (
            await db.execute(
                select(UsageLog)
                .where(UsageLog.created_at >= since)
                .order_by(UsageLog.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    latencies = sorted(log.latency_ms for log in logs)
    n = len(logs)
    p50 = latencies[n // 2] if n else 0
    p95 = latencies[min(n - 1, int(n * 0.95))] if n else 0
    cache_hits = sum(1 for log in logs if log.cache_hit)
    total_tokens = sum(log.prompt_tokens + log.completion_tokens for log in logs)

    by_day: dict[str, dict[str, Any]] = {}
    by_user: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    for log in logs:
        day = log.created_at.strftime("%Y-%m-%d")
        bucket = by_day.setdefault(day, {"date": day, "queries": 0, "tokens": 0})
        bucket["queries"] += 1
        tok = log.prompt_tokens + log.completion_tokens
        bucket["tokens"] += tok

        uid = str(log.user_id) if log.user_id else "anonymous"
        ub = by_user.setdefault(uid, {"user_id": uid, "queries": 0, "tokens": 0})
        ub["queries"] += 1
        ub["tokens"] += tok

        mb = by_model.setdefault(log.model, {"model": log.model, "queries": 0, "tokens": 0})
        mb["queries"] += 1
        mb["tokens"] += tok

    unanswered = [
        {"query": log.query_text, "created_at": log.created_at.isoformat()}
        for log in reversed(logs)
        if log.unanswered and log.query_text
    ][:20]

    return {
        "total_queries": n,
        "total_tokens": total_tokens,
        "latency_p50_ms": p50,
        "latency_p95_ms": p95,
        "cache_hit_rate": round(cache_hits / n, 4) if n else 0.0,
        "daily": list(by_day.values()),
        "per_user": list(by_user.values()),
        "per_model": list(by_model.values()),
        "unanswered_questions": unanswered,
    }


@router.get("/errors", dependencies=[admin_only])
async def get_error_logs(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Return failed document ingestions, failed agent runs, and failed MCP calls."""
    failed_docs = (
        (
            await db.execute(
                select(Document)
                .where(Document.status == "failed")
                .order_by(Document.updated_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    failed_agents = (
        (
            await db.execute(
                select(AgentRun)
                .where(AgentRun.status == "failed")
                .order_by(AgentRun.updated_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    failed_mcp = (
        (
            await db.execute(
                select(McpToolLog)
                .where(McpToolLog.status == "error")
                .order_by(McpToolLog.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return {
        "documents": [
            {
                "id": str(d.id),
                "filename": d.filename,
                "error": d.error,
                "at": d.updated_at.isoformat(),
            }
            for d in failed_docs
        ],
        "agents": [
            {"id": str(a.id), "task": a.task, "error": a.error, "at": a.updated_at.isoformat()}
            for a in failed_agents
        ],
        "mcp": [
            {
                "id": str(m.id),
                "server": m.server_name,
                "tool": m.tool_name,
                "error": m.error,
                "at": m.created_at.isoformat(),
            }
            for m in failed_mcp
        ],
    }


@router.get("/audit-logs", dependencies=[admin_only])
async def list_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return recent security and administrative audit logs."""
    rows = (
        (await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "user_id": str(r.user_id) if r.user_id else None,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "details": r.details,
            "ip_address": r.ip_address,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/feedback", dependencies=[admin_only])
async def list_feedback(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """List user feedback items with associated message content."""
    fbs = (
        (await db.execute(select(Feedback).order_by(Feedback.created_at.desc()).limit(100)))
        .scalars()
        .all()
    )
    out: list[dict[str, Any]] = []
    for fb in fbs:
        msg = (
            await db.execute(select(Message).where(Message.id == fb.message_id))
        ).scalar_one_or_none()
        out.append(
            {
                "id": str(fb.id),
                "rating": fb.rating,
                "comment": fb.comment,
                "message_preview": msg.content[:200] if msg else "",
                "created_at": fb.created_at.isoformat(),
            }
        )
    return out


@router.get("/evals", dependencies=[admin_only])
async def list_eval_runs(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """List RAGAS and retrieval evaluation runs."""
    runs = (
        (await db.execute(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(50)))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "dataset_name": r.dataset_name,
            "faithfulness": r.faithfulness,
            "answer_relevancy": r.answer_relevancy,
            "context_precision": r.context_precision,
            "context_recall": r.context_recall,
            "retrieval_recall_at_5": r.retrieval_recall_at_5,
            "retrieval_mrr_at_10": r.retrieval_mrr_at_10,
            "retrieval_ndcg_at_10": r.retrieval_ndcg_at_10,
            "passed": r.passed,
            "created_at": r.created_at.isoformat(),
        }
        for r in runs
    ]


@router.post("/evals/run", dependencies=[admin_only])
async def trigger_eval_run() -> dict[str, str]:
    """Queue a RAGAS evaluation job via Celery."""
    try:
        from app.workers.tasks import run_ragas_eval_task

        task = run_ragas_eval_task.delay()
        return {"status": "queued", "task_id": str(task.id)}
    except Exception:
        return {"status": "queued_local", "task_id": "sync"}


@router.get("/models", dependencies=[admin_only])
async def list_model_versions(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """List registered embedding and reranker model versions."""
    models = (
        (await db.execute(select(ModelVersion).order_by(ModelVersion.created_at.desc())))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(m.id),
            "name": m.name,
            "kind": m.kind,
            "base_model": m.base_model,
            "artifact_path": m.artifact_path,
            "metrics": m.metrics,
            "is_active": m.is_active,
            "created_at": m.created_at.isoformat(),
        }
        for m in models
    ]


@router.post("/models/train", dependencies=[admin_only])
async def trigger_training() -> dict[str, str]:
    """Queue the full retrieval training & evaluation pipeline via Celery."""
    try:
        from app.workers.tasks import run_training_pipeline_task

        task = run_training_pipeline_task.delay()
        return {"status": "queued", "task_id": str(task.id)}
    except Exception:
        return {"status": "queued_local", "task_id": "sync"}


@router.post("/models/{model_id}/activate", dependencies=[admin_only])
async def activate_model_version(
    model_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Promote or roll back to a specific model version."""
    target = (
        await db.execute(select(ModelVersion).where(ModelVersion.id == model_id))
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError("Model version not found")

    others = (
        (await db.execute(select(ModelVersion).where(ModelVersion.kind == target.kind)))
        .scalars()
        .all()
    )
    for m in others:
        m.is_active = False
    target.is_active = True
    await db.commit()
    return {"activated": target.name, "kind": target.kind}


@router.get("/mcp/servers", dependencies=[admin_only])
async def get_mcp_servers() -> list[dict[str, Any]]:
    """List configured MCP servers."""
    return load_mcp_servers()


@router.get("/mcp/logs", dependencies=[admin_only])
async def get_mcp_logs(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """List recent MCP tool call logs."""
    logs = (
        (await db.execute(select(McpToolLog).order_by(McpToolLog.created_at.desc()).limit(100)))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(log.id),
            "server_name": log.server_name,
            "tool_name": log.tool_name,
            "arguments": log.arguments,
            "status": log.status,
            "latency_ms": log.latency_ms,
            "error": log.error,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]


@router.post("/mcp/test", dependencies=[admin_only])
async def test_mcp_tool(
    server_name: str = "enterprise-rag",
    tool_name: str = "list_documents",
    admin_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Invoke an MCP tool from the admin panel and log the result."""
    return await call_mcp_tool(db, admin_user, server_name, tool_name, {})


@router.get("/settings", dependencies=[admin_only])
async def get_runtime_settings(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Return runtime admin settings (PII masking, monthly token limit, feedback count)."""
    settings = get_settings()
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == "pii_masking_enabled"))
    ).scalar_one_or_none()
    pii = (
        bool(row.value.get("enabled", settings.PII_MASKING_ENABLED))
        if row and isinstance(row.value, dict)
        else settings.PII_MASKING_ENABLED
    )
    lim_row = (
        await db.execute(select(AppSetting).where(AppSetting.key == "monthly_token_limit"))
    ).scalar_one_or_none()
    monthly_limit = (
        int(lim_row.value.get("limit", settings.MONTHLY_TOKEN_LIMIT_PER_USER))
        if lim_row and isinstance(lim_row.value, dict)
        else settings.MONTHLY_TOKEN_LIMIT_PER_USER
    )
    fb_count = (await db.execute(select(func.count(Feedback.id)))).scalar() or 0
    from app.services.llm.provider import check_llm_available

    llm_ok, llm_model, llm_detail = await check_llm_available()
    return {
        "pii_masking_enabled": pii,
        "monthly_token_limit": monthly_limit,
        "pending_feedback_pairs": int(fb_count),
        "active_models": {
            "llm_provider": settings.LLM_PROVIDER,
            "llm_model": llm_model,
            "llm_available": llm_ok,
            "llm_detail": llm_detail,
            "embedding_model": settings.EMBEDDING_MODEL,
            "reranker_model": settings.RERANKER_MODEL,
            "allow_local_fallbacks": settings.ALLOW_LOCAL_FALLBACKS,
        },
    }


@router.patch("/settings", dependencies=[admin_only])
async def update_runtime_setting(
    payload: SettingUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Update a runtime admin setting."""
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == payload.key))
    ).scalar_one_or_none()
    if row is None:
        row = AppSetting(key=payload.key, value=payload.value)
        db.add(row)
    else:
        row.value = payload.value
    await db.commit()
    return {"key": row.key, "value": row.value}


@router.get("/graph")
async def get_knowledge_graph(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return permission-filtered Knowledge Graph nodes, edges, and communities."""
    from app.services.graph.knowledge_graph import get_permission_filtered_graph

    stmt = apply_document_access_filter(select(Document.id), current_user)
    doc_ids = {str(d) for d in (await db.execute(stmt)).scalars().all()}
    return get_permission_filtered_graph(doc_ids)
