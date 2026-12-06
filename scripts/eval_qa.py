"""Evaluate FedSecureAI QA accuracy, retrieval recall@5, placeholder suppression, and raw-chunk checks."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("QDRANT_URL", "memory://")
os.environ.setdefault("MINIO_ENDPOINT", "local")

from app.db.models import User  # noqa: E402
from app.services.ingestion.cards import generate_document_card_chunks  # noqa: E402
from app.services.ingestion.chunker import chunk_pages  # noqa: E402
from app.services.ingestion.parsers import parse_pdf  # noqa: E402
from app.services.llm.prompts import RAG_SYSTEM_PROMPT  # noqa: E402
from app.services.llm.provider import check_llm_available, get_llm_provider  # noqa: E402
from app.services.rag.citations import format_context_for_llm  # noqa: E402
from app.services.retrieval.hybrid import hybrid_retrieve  # noqa: E402
from app.services.retrieval.query_rewrite import classify_query  # noqa: E402
from app.services.retrieval.reranker import rerank_chunks  # noqa: E402
from app.services.retrieval.vector_store import upsert_document_chunks  # noqa: E402

FIXTURE_PATH = BACKEND_DIR / "tests" / "fixtures" / "qa_fedsecureai.jsonl"
PDF_DIR = BACKEND_DIR / ".local_storage" / "e3b3ba35-19c4-4135-8dce-d9ffb8cfc6b8"
REPORT_PATH = ROOT / "docs" / "QA_EVAL.md"


async def main() -> int:
    """Index the FedSecureAI PDFs into Qdrant memory:// and evaluate all QA fixture cases."""
    cases = [
        json.loads(line)
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pdfs = sorted(PDF_DIR.rglob("*.pdf"))
    if not pdfs:
        print(f"ERROR: No PDFs found in {PDF_DIR}")
        return 1

    llm_ok, llm_model, llm_detail = await check_llm_available()
    llm = get_llm_provider() if llm_ok else None

    eval_user = User(
        id=uuid.uuid4(),
        email="eval@enterprise.local",
        hashed_password="x",
        role="admin",
        department="Engineering",
    )

    total_chunks = 0
    for pdf in pdfs:
        doc_id = uuid.uuid5(uuid.NAMESPACE_DNS, pdf.name)
        pages = parse_pdf(pdf.read_bytes())
        chunks = chunk_pages(
            pages,
            document_id=str(doc_id),
            filename=pdf.name,
            department="Engineering",
            visibility="org",
            allowed_roles=[],
            owner_id=str(eval_user.id),
        )
        _, card_chunks = await generate_document_card_chunks(
            pages,
            document_id=str(doc_id),
            filename=pdf.name,
            department="Engineering",
            visibility="org",
            allowed_roles=[],
            owner_id=str(eval_user.id),
            start_chunk_index=len(chunks),
            llm=llm,
        )
        chunks.extend(card_chunks)
        total_chunks += await upsert_document_chunks(None, doc_id, chunks)

    answerable_total = 0
    recall_hits = 0
    passed = 0
    placeholder_hits = 0
    raw_chunk_hits = 0
    rows_md: list[str] = []

    for case in cases:
        q = case["question"]
        q_type = classify_query(q)
        candidates = await hybrid_retrieve(
            None,
            eval_user,
            q,
            llm=llm,
            top_k_candidates=40,
            query_type=q_type,
        )
        rerank_k = 15 if q_type in {"list_summary", "comparison"} else 8
        reranked = await rerank_chunks(None, q, candidates, top_k=rerank_k, score_threshold=0.01)

        top5_text = " ".join(c.text.lower() for c in reranked[:5])
        expected_kws = [k.lower() for k in case.get("expected_keywords", [])]
        forbidden = [f.lower() for f in case.get("forbidden_substrings", [])]

        if case.get("answerable", True):
            answerable_total += 1
            kw_hit = any(k in top5_text for k in expected_kws) if expected_kws else True
            if kw_hit:
                recall_hits += 1
        else:
            kw_hit = True

        answer = ""
        if llm is not None:
            ctx = format_context_for_llm(reranked)
            answer = (
                await llm.generate(RAG_SYSTEM_PROMPT, f"Context:\n{ctx}\n\nQuestion: {q}\nAnswer:")
            ).strip()
            ans_l = answer.lower()
            is_raw_chunk = answer.startswith("[") and "| p." in answer[:80]
            if is_raw_chunk:
                raw_chunk_hits += 1
            has_ph = any(f in ans_l for f in forbidden)
            if has_ph:
                placeholder_hits += 1
            if case.get("answerable", True):
                case_pass = (not has_ph) and (not is_raw_chunk) and any(
                    k in ans_l for k in expected_kws
                )
            else:
                case_pass = "could not find" in ans_l or "not stated" in ans_l or "no " in ans_l
        else:
            # Retrieval-only evaluation when no LLM daemon/API key is configured
            has_ph = any(f in top5_text for f in forbidden)
            if has_ph:
                placeholder_hits += 1
            case_pass = kw_hit and not has_ph

        if case_pass:
            passed += 1

        top_src = f"{reranked[0].filename} p.{reranked[0].page}" if reranked else "none"
        print(f"[{case['id']}/{len(cases)}] {q_type} -> {'PASS' if case_pass else 'FAIL'} ({top_src})", flush=True)
        rows_md.append(
            f"| {case['id']} | {q[:55]} | {q_type} | {top_src} | {'PASS' if case_pass else 'FAIL'} |"
        )

    recall_at_5 = recall_hits / max(1, answerable_total)
    pass_rate = passed / max(1, len(cases))

    report = [
        "# FedSecureAI QA Evaluation Report",
        "",
        f"- **Date**: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        "- **Command**: `backend\\.venv\\Scripts\\python scripts\\eval_qa.py`",
        f"- **Indexed PDFs**: {len(pdfs)} ({', '.join(p.name for p in pdfs)})",
        f"- **Total Chunks Indexed**: {total_chunks}",
        f"- **LLM Status**: `{llm_model}` ({'active' if llm_ok else f'unavailable: {llm_detail}'})",
        f"- **Recall@5 (answerable)**: {recall_hits}/{answerable_total} ({recall_at_5:.2%})",
        f"- **Pass Rate**: {passed}/{len(cases)} ({pass_rate:.2%})",
        f"- **Placeholder Answers**: {placeholder_hits}",
        f"- **Raw-Chunk Answers**: {raw_chunk_hits}",
        "",
        "| ID | Question | Query Type | Top-1 Source | Status |",
        "| --- | --- | --- | --- | --- |",
        *rows_md,
        "",
    ]
    REPORT_PATH.write_text("\n".join(report), encoding="utf-8")
    print(
        f"QA Eval complete: Recall@5={recall_at_5:.2%} ({recall_hits}/{answerable_total}), "
        f"Pass={pass_rate:.2%} ({passed}/{len(cases)}), Placeholders={placeholder_hits}, RawChunks={raw_chunk_hits}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
