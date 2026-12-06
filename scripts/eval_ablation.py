"""Run M3/M4/M5 retrieval ablation benchmark and write docs/EVALUATION.md."""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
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
from app.services.graph.knowledge_graph import (  # noqa: E402
    extract_and_store_graph,
    is_relational_query,
    query_graph_context,
)
from app.services.ingestion.cards import generate_document_card_chunks  # noqa: E402
from app.services.ingestion.chunker import chunk_pages  # noqa: E402
from app.services.ingestion.contextual import contextualize_chunks  # noqa: E402
from app.services.ingestion.multimodal import extract_pdf_figure_chunks  # noqa: E402
from app.services.ingestion.parsers import parse_pdf  # noqa: E402
from app.services.retrieval.hybrid import hybrid_retrieve  # noqa: E402
from app.services.retrieval.query_rewrite import classify_query  # noqa: E402
from app.services.retrieval.reranker import rerank_chunks  # noqa: E402
from app.services.retrieval.vector_store import (  # noqa: E402
    get_qdrant_client,
    upsert_document_chunks,
)

FIXTURE_PATH = BACKEND_DIR / "tests" / "fixtures" / "qa_fedsecureai.jsonl"
PDF_DIR = BACKEND_DIR / ".local_storage" / "e3b3ba35-19c4-4135-8dce-d9ffb8cfc6b8"
EVAL_REPORT_PATH = ROOT / "docs" / "EVALUATION.md"


def _kw_match(text: str, expected_kws: list[str]) -> bool:
    tl = text.lower()
    return any(any(alt.strip() in tl for alt in k.split("|")) for k in expected_kws)


async def _eval_config(
    name: str,
    cases: list[dict],
    eval_user: User,
    *,
    use_contextual: bool,
    use_multimodal: bool,
    use_graph: bool,
) -> dict[str, str | float | int]:
    # Reset in-memory Qdrant collection between configs
    client = get_qdrant_client()
    try:
        client.delete_collection("enterprise_chunks")
    except Exception:
        pass

    pdfs = sorted(PDF_DIR.rglob("*.pdf"))
    total_chunks = 0
    doc_ids: set[str] = set()
    for pdf in pdfs:
        doc_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}:{pdf.name}")
        doc_ids.add(str(doc_id))
        raw = pdf.read_bytes()
        pages = parse_pdf(raw)
        chunks = chunk_pages(
            pages,
            document_id=str(doc_id),
            filename=pdf.name,
            department="Engineering",
            visibility="org",
            allowed_roles=[],
            owner_id=str(eval_user.id),
        )
        card, card_chunks = await generate_document_card_chunks(
            pages,
            document_id=str(doc_id),
            filename=pdf.name,
            department="Engineering",
            visibility="org",
            allowed_roles=[],
            owner_id=str(eval_user.id),
            start_chunk_index=len(chunks),
            llm=None,
        )
        chunks.extend(card_chunks)
        if use_contextual:
            title = card.get("title", {}).get("value", pdf.name)
            await contextualize_chunks(
                chunks, doc_title=title if title != "not stated" else pdf.name, llm=None
            )
        if use_multimodal:
            figs = await extract_pdf_figure_chunks(
                raw,
                document_id=str(doc_id),
                filename=pdf.name,
                department="Engineering",
                visibility="org",
                allowed_roles=[],
                owner_id=str(eval_user.id),
                start_chunk_index=len(chunks),
                max_figures=4,
            )
            chunks.extend(figs)
        if use_graph:
            await extract_and_store_graph(pages, document_id=str(doc_id), filename=pdf.name, llm=None)
        total_chunks += await upsert_document_chunks(None, doc_id, chunks)

    hits_at_5 = 0
    rr_sum = 0.0
    latencies: list[float] = []
    for case in cases:
        q = case["question"]
        expected_kws = [k.lower() for k in case.get("expected_keywords", [])]
        qt = classify_query(q)
        t0 = time.perf_counter()
        cand = await hybrid_retrieve(
            None, eval_user, q, llm=None, top_k_candidates=40, query_type=qt
        )
        rer = await rerank_chunks(None, q, cand, top_k=10, score_threshold=0.01)
        g_ctx = ""
        if use_graph and is_relational_query(q, qt):
            g_ctx = query_graph_context(doc_ids, q)
        latencies.append((time.perf_counter() - t0) * 1000)

        top5_text = " ".join(c.text.lower() for c in rer[:5]) + " " + g_ctx.lower()
        if _kw_match(top5_text, expected_kws):
            hits_at_5 += 1

        rank_found = 0
        for idx, chunk in enumerate(rer[:10], start=1):
            if _kw_match(chunk.text, expected_kws):
                rank_found = idx
                break
        if rank_found == 0 and g_ctx and _kw_match(g_ctx, expected_kws):
            rank_found = 1
        if rank_found > 0:
            rr_sum += 1.0 / rank_found

    n = max(1, len(cases))
    return {
        "name": name,
        "chunks": total_chunks,
        "recall_at_5": round(100.0 * hits_at_5 / n, 2),
        "mrr_at_10": round(rr_sum / n, 4),
        "med_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
    }


async def main() -> int:
    cases = [
        json.loads(line)
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    doc_cases = [c for c in cases if c.get("answerable", True) and c.get("category") != "sql_data"]
    eval_user = User(
        id=uuid.uuid4(),
        email="ablation@enterprise.local",
        hashed_password="x",
        role="admin",
        department="Engineering",
    )

    configs = [
        ("baseline_hybrid", False, False, False),
        ("+contextual", True, False, False),
        ("+contextual+multimodal", True, True, False),
        ("+contextual+multimodal+graph", True, True, True),
    ]
    results = []
    for cname, ctx_f, mm_f, gr_f in configs:
        res = await _eval_config(
            cname,
            doc_cases,
            eval_user,
            use_contextual=ctx_f,
            use_multimodal=mm_f,
            use_graph=gr_f,
        )
        results.append(res)
        print(res, flush=True)

    lines = [
        "# Retrieval & Feature Ablation Evaluation",
        "",
        f"- **Date**: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        "- **Command**: `backend\\.venv\\Scripts\\python scripts\\eval_ablation.py`",
        f"- **Corpus**: 3 FedSecureAI PDFs, {len(doc_cases)} answerable document questions (`qa_fedsecureai.jsonl`)",
        "",
        "| Configuration | Indexed Chunks | Recall@5 | MRR@10 | Median Retrieval+Rerank Latency |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| `{r['name']}` | {r['chunks']} | {r['recall_at_5']:.2f}% | {r['mrr_at_10']:.4f} | {r['med_ms']:.1f}ms |"
        )
    lines.append("")
    EVAL_REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {EVAL_REPORT_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
