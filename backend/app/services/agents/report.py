"""Report agent: structured Markdown report (Summary, Evidence, Calculations, Sources)."""

from __future__ import annotations

import json
from typing import Any

from app.services.llm.provider import LLMProvider


def _format_evidence_table(evidence: list[dict[str, Any]]) -> str:
    if not evidence:
        return "No quantitative evidence rows were extracted from the selected documents."
    lines = [
        "| Metric | Entity | Period | Value | Unit | Page | Quote |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in evidence:
        quote = str(row.get("quote", "")).replace("|", "\\|").replace("\n", " ")[:120]
        lines.append(
            f"| {row.get('metric', '')} | {row.get('entity', '')} | {row.get('period', '')} "
            f"| {row.get('value', '')} | {row.get('unit', '')} | {row.get('page', '')} | {quote} |"
        )
    return "\n".join(lines)


async def run_report_agent(
    task: str,
    analysis: str,
    data_result: dict[str, Any] | None,
    citations: list[dict[str, Any]],
    llm: LLMProvider,
) -> dict[str, Any]:
    """Synthesize a structured Markdown report and chart-ready data."""
    evidence = (data_result or {}).get("evidence") or []
    evidence_table = _format_evidence_table(evidence)
    skipped = bool((data_result or {}).get("skipped"))
    skip_reason = (data_result or {}).get("reason") or "No calculations performed."

    if llm.model_name == "mock-llm":
        calc_block = (
            skip_reason
            if skipped or not (data_result and data_result.get("result") is not None)
            else f"```json\n{json.dumps(data_result['result'], indent=2)}\n```"
        )
        sources_block = (
            "\n".join(f"- **{c['filename']}** (Page {c['page']})" for c in citations)
            if citations
            else "- No sources cited."
        )
        markdown = "\n\n".join(
            [
                f"# Research Report: {task}",
                "## Summary",
                analysis or "No findings were extracted from the selected documents.",
                "## Evidence",
                evidence_table,
                "## Calculations",
                calc_block,
                "## Limitations",
                "Findings are strictly limited to the retrieved passages.",
                "## Sources",
                sources_block,
            ]
        )
    else:
        calc_payload = (
            skip_reason
            if skipped
            else json.dumps((data_result or {}).get("result") or {}, indent=2)
        )
        prompt = (
            f"Task: {task}\n\n"
            f"Document Analysis:\n{analysis}\n\n"
            f"Evidence Table:\n{evidence_table}\n\n"
            f"Calculations:\n{calc_payload}\n\n"
            f"Sources:\n{json.dumps(citations, indent=2)}\n\n"
            "Write a clean, grounded Markdown report using EXACTLY these five sections in order:\n"
            "## Summary (written directly from the Document Analysis findings above)\n"
            "## Evidence (include the Evidence Table and key cited facts)\n"
            "## Calculations (state the calculation results, or exact skip reason if none)\n"
            "## Limitations (data gaps, missing metrics, or conflicting versions)\n"
            "## Sources (bulleted list of cited documents and pages)\n"
            "Do NOT invent numbers or claims not present above."
        )
        markdown = (
            await llm.generate("You write grounded enterprise research reports.", prompt)
        ).strip()

    chart_data: list[dict[str, Any]] = []
    if data_result and isinstance(data_result.get("result"), dict):
        series = data_result["result"].get("series")
        if isinstance(series, list):
            chart_data = series

    return {
        "title": f"Research Report: {task[:80]}",
        "markdown": markdown,
        "chart_data": chart_data,
        "citations": citations,
        "code": data_result.get("code") if data_result else None,
        "computed": data_result.get("result") if data_result else None,
    }
