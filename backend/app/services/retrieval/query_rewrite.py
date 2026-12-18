"""Query rewriting, classification, keyword extraction, and multi-query expansion."""

from __future__ import annotations

import re

from app.core.logging import get_logger
from app.services.llm.prompts import MULTI_QUERY_PROMPT, QUERY_REWRITE_PROMPT
from app.services.llm.provider import LLMProvider

logger = get_logger(__name__)

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "for",
    "from",
    "had",
    "has",
    "have",
    "how",
    "in",
    "is",
    "it",
    "its",
    "many",
    "much",
    "of",
    "on",
    "or",
    "per",
    "please",
    "tell",
    "that",
    "the",
    "their",
    "them",
    "these",
    "this",
    "to",
    "us",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "whom",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
}


def classify_query(question: str) -> str:
    """Classify query: factoid_metadata | list_summary | numeric_metric | comparison."""
    q = question.strip().lower()
    if any(
        kw in q
        for kw in (
            "compare",
            "comparison",
            "difference between",
            "differences between",
            "versus",
            " vs ",
            "disagree",
            "conflict",
        )
    ):
        return "comparison"
    if any(
        kw in q
        for kw in (
            "who is",
            "who are",
            "guide",
            "supervisor",
            "mentor",
            "author",
            "authors",
            "student",
            "students",
            "usn",
            "institution",
            "college",
            "university",
            "department",
            "title of",
            "when was",
            "year of",
        )
    ):
        return "factoid_metadata"
    if any(
        kw in q
        for kw in (
            "list all",
            "summarize",
            "summary",
            "overview",
            "all models",
            "all algorithms",
            "what are the",
            "key findings",
            "limitations",
            "objectives",
            "features",
            "modules",
        )
    ):
        return "list_summary"
    if any(
        kw in q
        for kw in (
            "accuracy",
            "precision",
            "recall",
            "f1",
            "auc",
            "roc",
            "threshold",
            "latency",
            "score",
            "percentage",
            "how many",
            "how much",
            "rate",
            "revenue",
            "growth",
            "dataset size",
            "rows",
            "epochs",
        )
    ):
        return "numeric_metric"
    return "factoid_metadata" if len(q.split()) <= 7 else "list_summary"


def extract_keywords(question: str) -> str:
    """Extract salient non-stopword keywords for BM25 matching."""
    tokens = re.findall(r"[A-Za-z0-9_.-]+", question)
    kept = [t for t in tokens if t.lower() not in _STOPWORDS and len(t) > 1]
    return " ".join(kept) if kept else question.strip()


_FOLLOWUP_PRONOUN_RE = re.compile(
    r"\b(it|its|they|their|them|that|those|this|these|same|above|previous|former|latter|he|she|his|her)\b",
    re.I,
)
_FOLLOWUP_PREFIX_RE = re.compile(
    r"^\s*(and\b|also\b|what about\b|how about\b|tell me more\b|explain further\b|elaborate\b)",
    re.I,
)


async def rewrite_and_classify_query(
    question: str,
    history: list[dict[str, str]],
    llm: LLMProvider | None,
) -> tuple[str, str]:
    """Rewrite/classify query; use instant rules on first turn or self-contained short queries."""
    q = question.strip()
    if not history or llm is None:
        return q, classify_query(q)
    if (
        len(q.split()) <= 8
        and not _FOLLOWUP_PRONOUN_RE.search(q)
        and not _FOLLOWUP_PREFIX_RE.match(q)
    ):
        return q, classify_query(q)

    formatted_history = "\n".join(
        f"{m['role'].capitalize()}: {m['content'][:250]}" for m in history[-4:]
    )
    prompt = (
        "Given the conversation history and latest question, return ONLY JSON with two keys:\n"
        '{"query": "<standalone search query>", '
        '"type": "<factoid_metadata|list_summary|numeric_metric|comparison|unanswerable>"}\n\n'
        f"History:\n{formatted_history}\n\nLatest question: {q}\nJSON:"
    )
    try:
        import json

        raw = await llm.generate("You rewrite and classify search queries.", prompt)
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            rewritten = str(data.get("query", "")).strip() or q
            q_type = str(data.get("type", "")).strip()
            if q_type not in {
                "factoid_metadata",
                "list_summary",
                "numeric_metric",
                "comparison",
                "unanswerable",
            }:
                q_type = classify_query(rewritten)
            return rewritten, q_type
    except Exception as exc:
        logger.warning("rewrite_and_classify_failed", error=str(exc))
    return q, classify_query(q)


async def rewrite_query(
    question: str,
    history: list[dict[str, str]],
    llm: LLMProvider,
) -> str:
    """Rewrite a follow-up question into a standalone search query using recent history."""
    if not history:
        return question.strip()

    formatted_history = "\n".join(
        f"{m['role'].capitalize()}: {m['content'][:300]}" for m in history[-6:]
    )
    prompt = QUERY_REWRITE_PROMPT.format(history=formatted_history, question=question.strip())
    try:
        rewritten = (await llm.generate("You rewrite search queries.", prompt)).strip()
        return rewritten or question.strip()
    except Exception as exc:
        logger.warning("query_rewrite_failed", error=str(exc))
        return question.strip()


async def expand_queries(question: str, llm: LLMProvider | None) -> list[str]:
    """Generate up to 3 paraphrases plus extracted keywords for multi-query hybrid retrieval."""
    q = question.strip()
    unique: list[str] = [q]
    kw = extract_keywords(q)
    if kw and kw.lower() != q.lower():
        unique.append(kw)

    if llm is None or len(q.split()) >= 4:
        return unique

    try:
        raw = await llm.generate(
            "You generate concise search paraphrases.",
            MULTI_QUERY_PROMPT.format(question=q),
        )
        variants = [line.strip("-•0123456789. ").strip() for line in raw.splitlines()]
        for v in variants:
            if v and v.lower() not in {u.lower() for u in unique}:
                unique.append(v)
            if len(unique) >= 4:  # original + up to 3 variants/keywords
                break
        return unique
    except Exception as exc:
        logger.warning("query_expansion_failed", error=str(exc))
        return unique
