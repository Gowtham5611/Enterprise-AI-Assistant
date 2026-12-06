"""Promote or reject candidate retrieval models, with rollback support."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.models import ModelVersion  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"
MODELS_DIR = Path(__file__).resolve().parent / "models"


def should_promote(report: dict[str, Any], min_delta: float, max_faith_reg: float) -> bool:
    """Decide whether candidate beats baseline without regressing faithfulness."""
    base = report["baseline"]
    cand = report["candidate"]
    faith_delta = float(cand["faithfulness"]) - float(base["faithfulness"])
    if faith_delta < -max_faith_reg:
        return False
    recall_delta = float(cand["retrieval_recall_at_5"]) - float(base["retrieval_recall_at_5"])
    ndcg_delta = float(cand["retrieval_ndcg_at_10"]) - float(base["retrieval_ndcg_at_10"])
    return max(recall_delta, ndcg_delta) >= min_delta


async def promote_candidate(
    report_path: Path,
    artifact_path: Path,
    name: str = "bge-small-ft",
    trigger_reindex: bool = True,
) -> dict[str, Any]:
    """Register and activate candidate model if it beats baseline by configured margin."""
    settings = get_settings()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    approved = should_promote(
        report,
        min_delta=settings.PROMOTION_MIN_DELTA,
        max_faith_reg=settings.MAX_FAITHFULNESS_REGRESSION,
    )

    if not approved:
        return {"promoted": False, "reason": "Candidate did not beat baseline margin or regressed faithfulness"}

    factory = get_session_factory()
    async with factory() as db:
        existing = (
            await db.execute(select(ModelVersion).where(ModelVersion.kind == "embedding"))
        ).scalars().all()
        for m in existing:
            m.is_active = False

        mv = ModelVersion(
            name=name,
            kind="embedding",
            base_model=settings.EMBEDDING_MODEL,
            artifact_path=str(artifact_path),
            metrics=report["candidate"],
            is_active=True,
        )
        db.add(mv)
        await db.commit()
        await db.refresh(mv)

    if trigger_reindex:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from scripts.reindex import reindex_all

        await reindex_all()

    return {"promoted": True, "model_version_id": str(mv.id), "name": name}


async def rollback_model(kind: str = "embedding") -> dict[str, Any]:
    """Deactivate current active model and activate the previous model version."""
    factory = get_session_factory()
    async with factory() as db:
        versions = (
            await db.execute(
                select(ModelVersion)
                .where(ModelVersion.kind == kind)
                .order_by(ModelVersion.created_at.desc())
            )
        ).scalars().all()
        if len(versions) < 2:
            return {"rolled_back": False, "reason": "No previous model version to roll back to"}

        for v in versions:
            v.is_active = False
        versions[1].is_active = True
        await db.commit()
        return {"rolled_back": True, "active_model": versions[1].name}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=DATA_DIR / "eval_comparison.json")
    parser.add_argument("--artifact", type=Path, default=MODELS_DIR / "embedding-candidate")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--no-reindex", action="store_true")
    args = parser.parse_args()

    if args.rollback:
        res = asyncio.run(rollback_model())
    else:
        res = asyncio.run(
            promote_candidate(args.report, args.artifact, trigger_reindex=not args.no_reindex)
        )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
