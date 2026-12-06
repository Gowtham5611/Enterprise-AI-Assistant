"""Celery background tasks for document ingestion, training, evaluation, and reindexing."""

import asyncio
from pathlib import Path

from app.core.logging import get_logger
from app.services.ingestion.pipeline import ingest_document
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=5)
def process_document_task(self, document_id: str) -> dict[str, str]:
    """Ingest, chunk, embed, and index an uploaded document with up to 3 retries."""
    try:
        asyncio.run(ingest_document(document_id))
        return {"document_id": document_id, "status": "indexed"}
    except Exception as exc:
        logger.warning(
            "process_document_retry",
            document_id=document_id,
            attempt=self.request.retries + 1,
            error=str(exc),
        )
        backoff = 5 * (2**self.request.retries)
        raise self.retry(exc=exc, countdown=backoff) from exc


@celery_app.task(bind=True)
def run_training_pipeline_task(self) -> dict[str, object]:
    """Execute the full retrieval fine-tuning, evaluation, and promotion loop."""
    from training.evaluate import evaluate_golden_dataset, persist_eval_run
    from training.export_feedback_pairs import export_feedback
    from training.finetune_embeddings import finetune_embeddings
    from training.finetune_reranker import finetune_reranker
    from training.generate_synthetic_qa import main as gen_qa_main
    from training.mine_hard_negatives import mine_hard_negatives
    from training.promote import promote_candidate

    training_dir = Path(__file__).resolve().parents[2] / "training"
    data_dir = training_dir / "data"
    models_dir = training_dir / "models"

    asyncio.run(gen_qa_main())
    asyncio.run(export_feedback(data_dir / "train.jsonl"))
    mine_hard_negatives(data_dir / "train.jsonl", data_dir / "train_mined.jsonl")
    emb_metrics = finetune_embeddings(
        data_dir / "train_mined.jsonl",
        data_dir / "val.jsonl",
        models_dir / "embedding-candidate",
    )
    rerank_metrics = finetune_reranker(
        data_dir / "train_mined.jsonl",
        models_dir / "reranker-candidate",
    )
    report = evaluate_golden_dataset(
        data_dir / "golden.jsonl",
        models_dir / "embedding-candidate" / "metrics.json",
    )
    (data_dir / "eval_comparison.json").write_text(
        __import__("json").dumps(report, indent=2), encoding="utf-8"
    )
    eval_id = asyncio.run(persist_eval_run(report))
    promo = asyncio.run(
        promote_candidate(
            data_dir / "eval_comparison.json",
            models_dir / "embedding-candidate",
        )
    )
    return {
        "eval_run_id": eval_id,
        "embedding_metrics": emb_metrics,
        "reranker_metrics": rerank_metrics,
        "promotion": promo,
    }


@celery_app.task(bind=True)
def run_ragas_eval_task(self) -> dict[str, object]:
    """Run RAGAS evaluation on golden.jsonl and persist EvalRun."""
    from training.evaluate import evaluate_golden_dataset, persist_eval_run

    training_dir = Path(__file__).resolve().parents[2] / "training"
    data_dir = training_dir / "data"
    report = evaluate_golden_dataset(data_dir / "golden.jsonl")
    eval_id = asyncio.run(persist_eval_run(report))
    return {"eval_run_id": eval_id, "report": report}
