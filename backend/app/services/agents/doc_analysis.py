"""Document analysis agent: fact extraction, side-by-side comparison, and summarization."""

from __future__ import annotations

from typing import Any

from app.services.llm.provider import LLMProvider


async def run_doc_analysis_agent(
    task: str,
    snippets: list[str],
    llm: LLMProvider,
) -> dict[str, Any]:
    """Extract structured facts, tables, or side-by-side document comparisons from snippets."""
    if not snippets:
        return {
            "analysis": "No relevant document passages were found for this task.",
            "numbers": [],
        }

    context = "\n\n".join(snippets[:12])
    is_compare = any(
        kw in task.lower() for kw in ("compare", "comparison", "versus", "vs", "difference")
    )

    if is_compare:
        prompt = (
            f"Task: {task}\n\n"
            f"Document Passages:\n{context}\n\n"
            "Produce a side-by-side Markdown comparison table with columns:\n"
            "| Document | Objective | Models / Algorithms | Results / Key Metrics | Limitations |\n"
            "Rules:\n"
            "- Only use facts explicitly stated in the passages above.\n"
            "- Cite [filename, page] inside each cell.\n"
            "- If a field is missing for a document, write 'not stated'.\n"
            "- Below the table, list any conflicting values across documents/versions."
        )
        system = (
            "You are a scientific document comparison analyst. Never fabricate metrics or claims."
        )
    else:
        prompt = (
            f"Task: {task}\n\n"
            f"Document Passages:\n{context}\n\n"
            "Extract key facts, figures, tables, and limitations strictly from the passages above. "
            "Cite [filename, page] for each point."
        )
        system = "You are an enterprise document analysis specialist. Cite sources strictly."

    analysis = await llm.generate(system, prompt)
    return {"analysis": analysis.strip()}
