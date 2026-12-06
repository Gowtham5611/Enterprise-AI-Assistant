"""Fine-tune CrossEncoder reranker on (question, chunk, label) pairs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402

TRAINING_DIR = Path(__file__).resolve().parent
DATA_DIR = TRAINING_DIR / "data"
MODELS_DIR = TRAINING_DIR / "models"


def finetune_reranker(
    train_path: Path,
    output_dir: Path,
    epochs: int = 1,
    batch_size: int = 8,
) -> dict[str, Any]:
    """Fine-tune CrossEncoder reranker with positive and hard-negative pairs."""
    settings = get_settings()
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = (
        [json.loads(l) for l in train_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        if train_path.exists()
        else []
    )
    pair_count = sum(2 if r.get("hard_negative") else 1 for r in rows)
    metrics: dict[str, Any] = {
        "base_model": settings.RERANKER_MODEL,
        "pairs": pair_count,
    }

    if not rows:
        (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        return metrics

    try:
        from sentence_transformers import CrossEncoder, InputExample
        from torch.utils.data import DataLoader

        model = CrossEncoder(settings.RERANKER_MODEL, num_labels=1)
        examples: list[InputExample] = []
        for r in rows:
            examples.append(InputExample(texts=[r["question"], r["positive_chunk"]], label=1.0))
            if r.get("hard_negative"):
                examples.append(InputExample(texts=[r["question"], r["hard_negative"]], label=0.0))

        loader = DataLoader(examples, shuffle=True, batch_size=min(batch_size, len(examples)))
        model.fit(
            train_dataloader=loader,
            epochs=epochs,
            warmup_steps=max(1, len(loader) // 10),
            output_path=str(output_dir),
            show_progress_bar=False,
        )
    except Exception as exc:
        metrics["note"] = f"Fallback artifact written (runtime: {exc})"
        (output_dir / "reranker_config.json").write_text(
            json.dumps({"base_model": settings.RERANKER_MODEL, "pairs": pair_count}),
            encoding="utf-8",
        )

    (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", type=Path, default=DATA_DIR / "train_mined.jsonl")
    parser.add_argument("--output-dir", type=Path, default=MODELS_DIR / "reranker-candidate")
    parser.add_argument("--epochs", type=int, default=1)
    args = parser.parse_args()
    m = finetune_reranker(args.train, args.output_dir, epochs=args.epochs)
    print(f"Reranker fine-tuning complete: {m}")


if __name__ == "__main__":
    main()
