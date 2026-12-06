"""Generate synthetic QA pairs from indexed chunks, holding out 15% of docs for golden.jsonl."""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.db.models import Document  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402
from app.services.ingestion.chunker import chunk_pages  # noqa: E402
from app.services.ingestion.parsers import ParsedPage  # noqa: E402
from app.services.llm.provider import get_llm_provider  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"


def _is_quality_pair(question: str, answer: str, chunk_text: str) -> bool:
    """Filter out pairs where question copies chunk verbatim or answer is empty."""
    q_clean = question.strip().lower()
    a_clean = answer.strip().lower()
    c_clean = chunk_text.strip().lower()
    if len(q_clean) < 12 or len(a_clean) < 5:
        return False
    if q_clean in c_clean and len(q_clean) > 40:
        return False
    # At least one content word from answer should appear in chunk
    ans_words = {w for w in re.findall(r"[a-z0-9]+", a_clean) if len(w) > 3}
    if ans_words and not any(w in c_clean for w in ans_words):
        return False
    return True


async def _generate_for_chunk(chunk_text: str, filename: str, page: int, llm: Any) -> list[dict[str, str]]:
    if llm.model_name == "mock-llm":
        first_sentence = chunk_text.split(".")[0].strip()
        return [
            {
                "question": f"What does {filename} say on page {page} regarding {first_sentence[:40]}?",
                "answer": first_sentence,
            },
            {
                "question": f"Summarize the key policy or figure in {filename} page {page}.",
                "answer": first_sentence,
            },
        ]

    prompt = (
        f"Document: {filename} (page {page})\nText:\n{chunk_text[:1500]}\n\n"
        "Generate 2 realistic employee questions answered by this text, plus a short reference answer.\n"
        'Output JSON list: [{"question": "...", "answer": "..."}]'
    )
    try:
        raw = await llm.generate("You generate grounded QA evaluation datasets.", prompt)
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if match:
            items = json.loads(match.group(0))
            return [
                {"question": str(it["question"]), "answer": str(it["answer"])}
                for it in items
                if "question" in it and "answer" in it
            ]
    except Exception:
        pass
    return []


async def generate_from_chunks(
    chunks: list[dict[str, Any]],
    output_dir: Path = DATA_DIR,
    seed: int = 42,
) -> dict[str, int]:
    """Generate train.jsonl, val.jsonl, and golden.jsonl (15% doc holdout)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    llm = get_llm_provider()
    rng = random.Random(seed)

    doc_ids = sorted({str(c["document_id"]) for c in chunks})
    rng.shuffle(doc_ids)
    holdout_count = max(1, int(len(doc_ids) * 0.15)) if len(doc_ids) > 1 else 0
    golden_docs = set(doc_ids[:holdout_count])

    golden_rows: list[dict[str, Any]] = []
    train_val_rows: list[dict[str, Any]] = []

    for c in chunks:
        pairs = await _generate_for_chunk(c["text"], c["filename"], int(c["page"]), llm)
        for p in pairs:
            if not _is_quality_pair(p["question"], p["answer"], c["text"]):
                continue
            row = {
                "question": p["question"],
                "answer": p["answer"],
                "positive_chunk": c["text"],
                "document_id": str(c["document_id"]),
                "filename": c["filename"],
                "page": int(c["page"]),
            }
            if str(c["document_id"]) in golden_docs:
                golden_rows.append(row)
            else:
                train_val_rows.append(row)

    rng.shuffle(train_val_rows)
    split_idx = max(1, int(len(train_val_rows) * 0.85)) if len(train_val_rows) > 1 else len(train_val_rows)
    train_rows = train_val_rows[:split_idx]
    val_rows = train_val_rows[split_idx:]

    def _write(path: Path, rows: list[dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    _write(output_dir / "train.jsonl", train_rows)
    _write(output_dir / "val.jsonl", val_rows)
    _write(output_dir / "golden.jsonl", golden_rows)

    return {"train": len(train_rows), "val": len(val_rows), "golden": len(golden_rows)}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()

    factory = get_session_factory()
    chunks: list[dict[str, Any]] = []
    async with factory() as db:
        docs = (await db.execute(select(Document).where(Document.status == "indexed"))).scalars().all()
        for doc in docs:
            pages = [
                ParsedPage(
                    page_number=int(p.get("page", 1)),
                    text=str(p.get("text", "")),
                    section_title=p.get("section_title"),
                )
                for p in (doc.extracted_pages or [])
            ]
            for ch in chunk_pages(
                pages,
                document_id=str(doc.id),
                filename=doc.filename,
                department=doc.department,
                visibility=doc.visibility,
                allowed_roles=[],
                owner_id=str(doc.owner_id),
            ):
                chunks.append(
                    {
                        "document_id": ch.document_id,
                        "filename": ch.filename,
                        "page": ch.page,
                        "text": ch.text,
                    }
                )

    counts = await generate_from_chunks(chunks, output_dir=args.output_dir)
    print(f"Generated synthetic QA: {counts}")


if __name__ == "__main__":
    asyncio.run(main())
