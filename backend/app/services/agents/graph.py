"""LangGraph multi-agent orchestration: supervisor -> workers -> supervisor -> END."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import AgentRun, User
from app.services.agents.data_analysis import run_data_analysis_agent
from app.services.agents.doc_analysis import run_doc_analysis_agent
from app.services.agents.report import run_report_agent
from app.services.agents.research import run_research_agent
from app.services.agents.supervisor import choose_next_node
from app.services.llm.provider import get_llm_provider

logger = get_logger(__name__)


class AgentState(TypedDict, total=False):
    """Shared typed state passed through the LangGraph StateGraph."""

    task: str
    document_ids: list[str]
    snippets: list[str]
    citations: list[dict[str, Any]]
    analysis: str
    data_result: dict[str, Any]
    report: dict[str, Any]
    completed_steps: list[str]
    step_logs: list[dict[str, Any]]
    next_node: str
    iteration: int
    max_iterations: int
    errors: list[str]


def build_agent_graph(db: AsyncSession, user: User):
    """Compile the LangGraph multi-agent StateGraph bound to the current DB session and user."""
    llm = get_llm_provider()

    async def supervisor_node(state: AgentState) -> AgentState:
        iteration = state.get("iteration", 0) + 1
        next_node = choose_next_node(
            task=state["task"],
            completed_steps=state.get("completed_steps", []),
            iteration=iteration,
            max_iterations=state.get("max_iterations", 8),
        )
        return {"iteration": iteration, "next_node": next_node}

    async def research_node(state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        completed = list(state.get("completed_steps", []))
        logs = list(state.get("step_logs", []))
        errors = list(state.get("errors", []))
        try:
            doc_ids = state.get("document_ids") or None
            res = await run_research_agent(db, user, state["task"], llm, document_ids=doc_ids)
            completed.append("research")
            logs.append(
                {
                    "agent": "research",
                    "status": "completed",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "output_summary": f"Retrieved {res['chunk_count']} chunks",
                }
            )
            return {
                "snippets": res["snippets"],
                "citations": res["citations"],
                "completed_steps": completed,
                "step_logs": logs,
            }
        except Exception as exc:
            completed.append("research")
            errors.append(f"research: {exc}")
            logs.append({"agent": "research", "status": "failed", "error": str(exc)})
            return {"completed_steps": completed, "step_logs": logs, "errors": errors}

    async def doc_analysis_node(state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        completed = list(state.get("completed_steps", []))
        logs = list(state.get("step_logs", []))
        errors = list(state.get("errors", []))
        try:
            res = await run_doc_analysis_agent(state["task"], state.get("snippets", []), llm)
            completed.append("doc_analysis")
            logs.append(
                {
                    "agent": "doc_analysis",
                    "status": "completed",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "output_summary": res["analysis"][:160],
                }
            )
            return {"analysis": res["analysis"], "completed_steps": completed, "step_logs": logs}
        except Exception as exc:
            completed.append("doc_analysis")
            errors.append(f"doc_analysis: {exc}")
            logs.append({"agent": "doc_analysis", "status": "failed", "error": str(exc)})
            return {"completed_steps": completed, "step_logs": logs, "errors": errors}

    async def data_analysis_node(state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        completed = list(state.get("completed_steps", []))
        logs = list(state.get("step_logs", []))
        errors = list(state.get("errors", []))
        try:
            res = await run_data_analysis_agent(state["task"], state.get("snippets", []), llm)
            completed.append("data_analysis")
            logs.append(
                {
                    "agent": "data_analysis",
                    "status": "completed" if res.get("success") else "failed",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "code": res.get("code"),
                    "result": res.get("result"),
                }
            )
            return {"data_result": res, "completed_steps": completed, "step_logs": logs}
        except Exception as exc:
            completed.append("data_analysis")
            errors.append(f"data_analysis: {exc}")
            logs.append({"agent": "data_analysis", "status": "failed", "error": str(exc)})
            return {"completed_steps": completed, "step_logs": logs, "errors": errors}

    async def report_node(state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        completed = list(state.get("completed_steps", []))
        logs = list(state.get("step_logs", []))
        errors = list(state.get("errors", []))
        try:
            res = await run_report_agent(
                state["task"],
                state.get("analysis", ""),
                state.get("data_result"),
                state.get("citations", []),
                llm,
            )
            completed.append("report")
            logs.append(
                {
                    "agent": "report",
                    "status": "completed",
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "output_summary": res["title"],
                }
            )
            return {"report": res, "completed_steps": completed, "step_logs": logs}
        except Exception as exc:
            completed.append("report")
            errors.append(f"report: {exc}")
            logs.append({"agent": "report", "status": "failed", "error": str(exc)})
            return {"completed_steps": completed, "step_logs": logs, "errors": errors}

    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("research", research_node)
    graph.add_node("doc_analysis", doc_analysis_node)
    graph.add_node("data_analysis", data_analysis_node)
    graph.add_node("report", report_node)

    graph.set_entry_point("supervisor")
    graph.add_conditional_edges(
        "supervisor",
        lambda s: s.get("next_node", "END"),
        {
            "research": "research",
            "doc_analysis": "doc_analysis",
            "data_analysis": "data_analysis",
            "report": "report",
            "END": END,
        },
    )
    for worker in ("research", "doc_analysis", "data_analysis", "report"):
        graph.add_edge(worker, "supervisor")

    return graph.compile()


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def execute_agent_run(
    db: AsyncSession,
    user: User,
    task: str,
    *,
    document_ids: list[uuid.UUID] | None = None,
    agent_type: str = "supervisor",
    run_id: uuid.UUID | None = None,
) -> AgentRun:
    """Execute the LangGraph workflow synchronously (non-streaming) and persist AgentRun."""
    from sqlalchemy import select

    run: AgentRun | None = None
    if run_id is not None:
        run = (await db.execute(select(AgentRun).where(AgentRun.id == run_id))).scalar_one_or_none()
    if run is None:
        run = AgentRun(
            id=run_id or uuid.uuid4(),
            user_id=user.id,
            agent_type=agent_type,
            task=task,
            status="running",
            steps=[],
        )
        db.add(run)
    else:
        run.status = "running"
    await db.commit()
    await db.refresh(run)

    compiled = build_agent_graph(db, user)
    initial_state: AgentState = {
        "task": task,
        "document_ids": [str(d) for d in (document_ids or [])],
        "completed_steps": [],
        "step_logs": [],
        "errors": [],
        "iteration": 0,
        "max_iterations": 8,
    }

    try:
        final_state = await compiled.ainvoke(initial_state)
        run.status = "completed"
        run.steps = final_state.get("step_logs", [])
        run.result = final_state.get("report") or {
            "markdown": final_state.get("analysis", ""),
            "citations": final_state.get("citations", []),
            "computed": (final_state.get("data_result") or {}).get("result"),
            "code": (final_state.get("data_result") or {}).get("code"),
        }
    except Exception as exc:
        logger.exception("agent_run_failed", run_id=str(run.id), error=str(exc))
        run.status = "failed"
        run.error = str(exc)

    await db.commit()
    await db.refresh(run)
    return run


async def stream_agent_run(
    db: AsyncSession,
    user: User,
    task: str,
    *,
    document_ids: list[uuid.UUID] | None = None,
    agent_type: str = "supervisor",
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> AsyncGenerator[str, None]:
    """Stream agent steps (step_started, step_finished, partial, final) over SSE."""
    run = AgentRun(
        user_id=user.id,
        agent_type=agent_type,
        task=task,
        status="running",
        steps=[],
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    yield _sse("step_started", {"run_id": str(run.id), "agent": "supervisor"})

    compiled = build_agent_graph(db, user)
    initial_state: AgentState = {
        "task": task,
        "document_ids": [str(d) for d in (document_ids or [])],
        "completed_steps": [],
        "step_logs": [],
        "errors": [],
        "iteration": 0,
        "max_iterations": 8,
    }

    final_state: AgentState = dict(initial_state)
    try:
        async for event in compiled.astream(initial_state):
            if is_disconnected and await is_disconnected():
                run.status = "cancelled"
                await db.commit()
                return
            for node_name, node_output in event.items():
                if isinstance(node_output, dict):
                    final_state.update(node_output)
                if node_name != "supervisor":
                    yield _sse(
                        "step_finished",
                        {
                            "run_id": str(run.id),
                            "agent": node_name,
                            "steps": final_state.get("step_logs", []),
                        },
                    )
                    if node_name == "doc_analysis" and final_state.get("analysis"):
                        yield _sse("partial", {"content": final_state["analysis"]})

        run.status = "completed"
        run.steps = final_state.get("step_logs", [])
        run.result = final_state.get("report") or {
            "markdown": final_state.get("analysis", ""),
            "citations": final_state.get("citations", []),
        }
        await db.commit()
        yield _sse("final", {"run_id": str(run.id), "result": run.result, "steps": run.steps})
    except Exception as exc:
        run.status = "failed"
        run.error = str(exc)
        await db.commit()
        yield _sse("error", {"run_id": str(run.id), "message": str(exc)})
