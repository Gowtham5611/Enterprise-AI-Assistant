"""Deduplicate repeated user uploads (same content_hash/filename per owner) and enforce private default."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "DATABASE_URL", f"sqlite+aiosqlite:///{(BACKEND_DIR / 'local_demo.db').as_posix()}"
)
os.environ.setdefault("QDRANT_URL", f"local://{(BACKEND_DIR / '.qdrant_data').as_posix()}")

from sqlalchemy import select  # noqa: E402

from app.db.models import Document  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402

SEEDED_FILENAMES = {
    "HR_Policy.pdf",
    "Salary_Report.xlsx",
    "Company_Rules.pdf",
    "Annual_Report.pdf",
    "Project_Report.docx",
    "employees_leaves.csv",
}


async def cleanup() -> tuple[int, int]:
    """Deduplicate repeated uploads per owner and set non-seeded uploads to private."""
    factory = get_session_factory()
    removed = 0
    privatized = 0
    async with factory() as db:
        docs = (
            await db.execute(select(Document).order_by(Document.created_at.desc()))
        ).scalars().all()
        seen: set[tuple[str, str]] = set()
        for doc in docs:
            key = (str(doc.owner_id), doc.content_hash or f"{doc.filename}:{doc.size}")
            if key in seen:
                await db.delete(doc)
                removed += 1
                continue
            seen.add(key)
            if doc.filename not in SEEDED_FILENAMES and doc.visibility == "company":
                doc.visibility = "private"
                privatized += 1
        await db.commit()
    print(f"Cleanup complete: removed={removed} duplicate(s), privatized={privatized} doc(s)")
    return removed, privatized


if __name__ == "__main__":
    asyncio.run(cleanup())
