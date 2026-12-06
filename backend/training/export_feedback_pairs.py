"""Export user feedback (thumbs up/down) into positive/negative training pairs."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.db.models import Feedback, Message  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"


def merge_feedback_into_train(
    feedback_rows: list[dict[str, Any]],
    train_path: Path,
) -> int:
    """Merge feedback-derived pairs into `train_path`."""
    existing: list[dict[str, Any]] = []
    if train_path.exists():
        existing = [
            json.loads(l)
            for l in train_path.read_text(encoding="utf-8").splitlines()
            if l.strip()
        ]
    train_path.parent.mkdir(parents=True, exist_ok=True)
    combined = existing + feedback_rows
    with train_path.open("w", encoding="utf-8") as f:
        for r in combined:
            f.write(json.dumps(r) + "\n")
    return len(feedback_rows)


async def export_feedback(train_path: Path = DATA_DIR / "train.jsonl") -> int:
    """Query Postgres feedback + messages and append labeled pairs to train.jsonl."""
    factory = get_session_factory()
    pairs: list[dict[str, Any]] = []

    async with factory() as db:
        fbs = (await db.execute(select(Feedback))).scalars().all()
        for fb in fbs:
            msg_res = await db.execute(select(Message).where(Message.id == fb.message_id))
            assistant_msg = msg_res.scalar_one_or_none()
            if assistant_msg is None:
                continue

            # Find preceding user message in same conversation
            u_res = await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == assistant_msg.conversation_id,
                    Message.role == "user",
                    Message.created_at <= assistant_msg.created_at,
                )
                .order_by(Message.created_at.desc())
                .limit(1)
            )
            user_msg = u_res.scalar_one_or_none()
            if user_msg is None:
                continue

            for cite in assistant_msg.citations or []:
                snippet = str(cite.get("snippet", "")).strip()
                if not snippet:
                    continue
                if fb.rating == "up":
                    pairs.append(
                        {
                            "question": user_msg.content,
                            "positive_chunk": snippet,
                            "source": "feedback_up",
                        }
                    )
                else:
                    pairs.append(
                        {
                            "question": user_msg.content,
                            "positive_chunk": "",
                            "hard_negative": snippet,
                            "source": "feedback_down",
                        }
                    )

    valid_positives = [p for p in pairs if p.get("positive_chunk")]
    return merge_feedback_into_train(valid_positives, train_path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", type=Path, default=DATA_DIR / "train.jsonl")
    args = parser.parse_args()
    added = asyncio.run(export_feedback(args.train))
    print(f"Exported {added} feedback pairs -> {args.train}")


if __name__ == "__main__":
    main()
