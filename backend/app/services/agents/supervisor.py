"""Supervisor routing logic and automatic chat-vs-agent classifier."""

from __future__ import annotations

_AGENT_KEYWORDS = (
    "compare",
    "comparison",
    "analyze",
    "analysis",
    "report",
    "growth",
    "calculate",
    "summarize all",
    "revenue",
    "trend",
)


def should_use_agent_mode(question: str) -> bool:
    """Return True if the question warrants multi-agent execution instead of single-pass RAG."""
    q = question.lower()
    return any(kw in q for kw in _AGENT_KEYWORDS)


def choose_next_node(
    *,
    task: str,
    completed_steps: list[str],
    iteration: int,
    max_iterations: int,
) -> str:
    """Deterministic supervisor routing across workers and END."""
    if iteration >= max_iterations:
        return "END"
    if "research" not in completed_steps:
        return "research"
    if "doc_analysis" not in completed_steps:
        return "doc_analysis"

    math_keywords = (
        "growth",
        "calculate",
        "revenue",
        "average",
        "total",
        "ratio",
        "compare",
        "data",
        "report",
    )
    needs_math = any(k in task.lower() for k in math_keywords)
    if needs_math and "data_analysis" not in completed_steps:
        return "data_analysis"
    if "report" not in completed_steps:
        return "report"
    return "END"
