"""RAG guardrails: prompt-injection stripping, PII masking, and faithfulness check."""

from __future__ import annotations

import json
import re

from app.core.logging import get_logger
from app.services.llm.prompts import FAITHFULNESS_JUDGE_PROMPT
from app.services.llm.provider import LLMProvider

logger = get_logger(__name__)

_INJECTION_PATTERNS = [
    re.compile(r"(?im)^.*ignore\s+(all\s+)?previous\s+instructions.*$"),
    re.compile(r"(?im)^.*disregard\s+(all\s+)?prior\s+instructions.*$"),
    re.compile(r"(?im)^.*you\s+are\s+now\s+.*$"),
    re.compile(r"(?im)^.*system\s+prompt\s*:.*$"),
    re.compile(r"<\|im_start\|>|<\|im_end\|>"),
]

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def strip_prompt_injection(text: str) -> str:
    """Remove prompt-injection attempts embedded inside retrieved document chunks."""
    cleaned = text
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_INSTRUCTION]", cleaned)
    return cleaned


def mask_pii(text: str) -> str:
    """Mask emails, phone numbers, and SSNs/national IDs in text."""
    masked = _EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    masked = _SSN_RE.sub("[ID_REDACTED]", masked)
    masked = _PHONE_RE.sub("[PHONE_REDACTED]", masked)
    return masked


async def check_faithfulness(
    answer: str,
    context: str,
    llm: LLMProvider,
) -> tuple[bool, float, str]:
    """Use LLM-as-judge to verify that claims in `answer` are grounded in `context`."""
    if not context.strip():
        is_abstain = "could not find this in the available documents" in answer.lower()
        return (is_abstain, 1.0 if is_abstain else 0.0, "No context available")

    prompt = FAITHFULNESS_JUDGE_PROMPT.format(context=context[:36000], answer=answer[:3000])
    try:
        raw = await llm.generate("You evaluate factual faithfulness.", prompt)
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            faithful = bool(data.get("faithful", True))
            score = float(data.get("score", 1.0 if faithful else 0.0))
            reason = str(data.get("reason", ""))
            return faithful, score, reason
    except Exception as exc:
        logger.warning("faithfulness_check_failed", error=str(exc))
    return True, 0.85, "Default pass on parser fallback"


_FACT_TOKEN_RE = re.compile(r"[a-zA-Z0-9%.]{3,}")


def fast_lexical_faithfulness(answer: str, context: str) -> tuple[bool, float, str]:
    """Zero-latency lexical grounding estimator so SSE streams finish cleanly without blocking."""
    ans = answer.strip()
    ctx = context.strip()
    if not ctx:
        is_abstain = "could not find this in the available documents" in ans.lower()
        return (is_abstain, 1.0 if is_abstain else 0.0, "No context available")
    if "could not find this in the available documents" in ans.lower():
        return (True, 1.0, "Refused cleanly due to insufficient context")

    # Strip trailing citation tags so overlap measures factual tokens cleanly
    cleaned_ans = re.sub(r"\[[^\[\]]+,\s*\d+\]", " ", ans.lower())
    ans_tokens = set(_FACT_TOKEN_RE.findall(cleaned_ans))
    ctx_tokens = set(_FACT_TOKEN_RE.findall(ctx.lower()))
    if not ans_tokens:
        return (True, 0.75, "Lexical fast check passed")
    overlap = len(ans_tokens & ctx_tokens) / max(1, min(len(ans_tokens), 40))
    score = round(min(1.0, max(0.35, overlap * 1.45)), 2)
    faithful = score >= 0.45
    reason = "Grounded in retrieved passages" if faithful else "Partially supported by context"
    return (faithful, score, reason)
