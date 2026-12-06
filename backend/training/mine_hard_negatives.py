"""Mine hard negatives using the base embedding model."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.retrieval.embeddings import get_embedding_provider  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def mine_hard_negatives(input_path: Path, output_path: Path) -> int:
    """Attach a hard negative chunk to each training example."""
    if not input_path.exists():
        return 0
    rows = [json.loads(line) for line in input_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) < 2:
        output_path.write_text(input_path.read_text(encoding="utf-8"), encoding="utf-8")
        return len(rows)

    provider = get_embedding_provider()
    corpus = list({r["positive_chunk"] for r in rows})
    corpus_vecs = provider.embed_documents(corpus)
    q_vecs = provider.embed_documents([r["question"] for r in rows])

    enriched: list[dict[str, Any]] = []
    for row, q_vec in zip(rows, q_vecs, strict=False):
        best_neg = None
        best_sim = -1.0
        for cand_text, cand_vec in zip(corpus, corpus_vecs, strict=False):
            if cand_text == row["positive_chunk"]:
                continue
            sim = _cosine(q_vec, cand_vec)
            if sim > best_sim:
                best_sim = sim
                best_neg = cand_text
        if best_neg:
            row["hard_negative"] = best_neg
        enriched.append(row)

    with output_path.open("w", encoding="utf-8") as f:
        for r in enriched:
            f.write(json.dumps(r) + "\n")
    return len(enriched)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DATA_DIR / "train.jsonl")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "train_mined.jsonl")
    args = parser.parse_args()
    n = mine_hard_negatives(args.input, args.output)
    print(f"Mined hard negatives for {n} training rows -> {args.output}")


if __name__ == "__main__":
    main()
