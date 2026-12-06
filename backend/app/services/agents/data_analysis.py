"""Data analysis agent: structured metric extraction, validation, and sandboxed calculation."""

from __future__ import annotations

import json
import re
from typing import Any

from app.services.agents.sandbox import execute_in_sandbox
from app.services.llm.provider import LLMProvider

_JSON_ARRAY_RE = re.compile(r"\[.*\]", re.DOTALL)

_METRIC_EXTRACT_SYSTEM = (
    "You extract ONLY explicitly stated quantitative metrics from document passages. "
    "Return a JSON array of objects, each with exact keys: "
    '{"metric": str, "entity": str, "period": str, "value": float, '
    '"unit": str, "page": int, "quote": str}. '
    "Rules:\n"
    "1. NEVER treat a calendar year (e.g. 2024, 2025, 2026) or page number as a metric value.\n"
    "2. `quote` MUST be an exact verbatim substring from the provided passages.\n"
    "3. If the task asks for revenue or financial figures and none exist, return [].\n"
    "4. Output ONLY valid JSON array, no prose."
)


def _norm_ws(text: str) -> str:
    return " ".join(text.lower().split())


def validate_extracted_metrics(
    items: list[dict[str, Any]],
    snippets: list[str],
    task: str = "",
) -> list[dict[str, Any]]:
    """Reject ungrounded, year-as-value, page-as-value, or degenerate metric series."""
    corpus_norm = _norm_ws("\n".join(snippets))
    task_l = task.lower()
    wants_revenue = any(k in task_l for k in ("revenue", "sales", "income", "profit", "turnover"))

    valid: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        metric = str(item.get("metric", "")).strip()
        entity = str(item.get("entity", "")).strip() or "Document"
        period = str(item.get("period", "")).strip()
        unit = str(item.get("unit", "")).strip()
        quote = str(item.get("quote", "")).strip()
        try:
            page = int(item.get("page", 1) or 1)
        except (TypeError, ValueError):
            page = 1
        try:
            val = float(item.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue

        if not metric or not quote or len(_norm_ws(quote)) < 3:
            continue
        if _norm_ws(quote) not in corpus_norm:
            continue
        if val.is_integer() and 1990 <= int(val) <= 2099 and "year" not in metric.lower():
            continue
        if val.is_integer() and int(val) == page and unit.lower() in {"", "count", "number"}:
            continue
        if str(int(val)) == period.strip() and val.is_integer():
            continue
        if wants_revenue and not any(
            k in (metric + " " + quote + " " + unit).lower()
            for k in (
                "revenue",
                "sales",
                "income",
                "profit",
                "usd",
                "inr",
                "$",
                "crore",
                "million",
                "billion",
            )
        ):
            continue

        valid.append(
            {
                "metric": metric,
                "entity": entity,
                "period": period or "N/A",
                "value": val,
                "unit": unit,
                "page": page,
                "quote": quote,
            }
        )

    if len(valid) >= 2 and len({v["value"] for v in valid}) == 1:
        return []
    return valid


def _extract_mock_table_metrics(task: str, snippets: list[str]) -> list[dict[str, Any]]:
    """Deterministic table/metric extractor for unit tests when LLM is mock-llm."""
    task_l = task.lower()
    wants_revenue = any(k in task_l for k in ("revenue", "sales", "income", "profit"))
    items: list[dict[str, Any]] = []
    for snip in snippets:
        for line in snip.splitlines():
            for m in re.finditer(
                r"(20\d{2}|Q[1-4]\s*20\d{2})\D{1,20}([\$€£]?\s*\d[\d,]*(?:\.\d+)?)\s*(%|M|B|K|USD|million|billion)?",
                line,
                re.I,
            ):
                if wants_revenue and not any(
                    k in line.lower()
                    for k in ("revenue", "sales", "income", "profit", "$", "usd", "million")
                ):
                    continue
                period = m.group(1).strip()
                raw_num = re.sub(r"[^0-9.]", "", m.group(2))
                if not raw_num:
                    continue
                val = float(raw_num)
                if val.is_integer() and 1990 <= int(val) <= 2099:
                    continue
                items.append(
                    {
                        "metric": "revenue" if wants_revenue else "metric",
                        "entity": "Document",
                        "period": period,
                        "value": val,
                        "unit": (m.group(3) or "").strip(),
                        "page": 1,
                        "quote": line.strip()[:180],
                    }
                )
    return validate_extracted_metrics(items, snippets, task=task)


async def extract_structured_metrics(
    task: str,
    snippets: list[str],
    llm: LLMProvider,
) -> list[dict[str, Any]]:
    """Extract and validate structured quantitative metrics from retrieved snippets."""
    if not snippets:
        return []
    if llm.model_name == "mock-llm":
        return _extract_mock_table_metrics(task, snippets)

    context = "\n\n".join(snippets[:10])
    prompt = f"Task: {task}\n\nPassages:\n{context}\n\nJSON array:"
    raw = await llm.generate(_METRIC_EXTRACT_SYSTEM, prompt)
    match = _JSON_ARRAY_RE.search(raw)
    if not match:
        return []
    try:
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, list):
            return []
    except json.JSONDecodeError:
        return []
    return validate_extracted_metrics(parsed, snippets, task=task)


async def run_data_analysis_agent(
    task: str,
    snippets: list[str],
    llm: LLMProvider,
) -> dict[str, Any]:
    """Extract verified structured metrics and compute calculations in the restricted sandbox."""
    task_l = task.lower()
    wants_revenue = any(k in task_l for k in ("revenue", "sales", "income", "profit", "turnover"))

    evidence = await extract_structured_metrics(task, snippets, llm)
    if not evidence:
        reason = (
            "No revenue figures found in the selected documents."
            if wants_revenue
            else "No verifiable quantitative figures found in the selected documents."
        )
        return {
            "success": True,
            "skipped": True,
            "reason": reason,
            "evidence": [],
            "result": None,
            "stdout": "",
            "code": None,
            "error": None,
        }

    series_rows = [
        {
            "period": e["period"],
            "entity": e["entity"],
            "metric": e["metric"],
            "value": e["value"],
            "unit": e["unit"],
        }
        for e in evidence
    ]
    code = (
        f"evidence = {json.dumps(series_rows)}\n"
        "values = [float(r['value']) for r in evidence]\n"
        "total = sum(values)\n"
        "avg = total / len(values)\n"
        "growth_pct = None\n"
        "if len(values) >= 2 and values[0] != 0:\n"
        "    growth_pct = round(((values[-1] - values[0]) / values[0]) * 100.0, 2)\n"
        "result = {\n"
        "    'series': [\n"
        "        {'year': r['period'], 'value': r['value'], 'metric': r['metric']}\n"
        "        for r in evidence\n"
        "    ],\n"
        "    'count': len(values),\n"
        "    'total': round(total, 4),\n"
        "    'average': round(avg, 4),\n"
        "    'growth_pct': growth_pct,\n"
        "}\n"
    )
    res = execute_in_sandbox(code)
    return {
        "success": res.success,
        "skipped": False,
        "reason": None,
        "evidence": evidence,
        "result": res.result,
        "stdout": res.stdout,
        "code": res.code,
        "error": res.error,
    }
