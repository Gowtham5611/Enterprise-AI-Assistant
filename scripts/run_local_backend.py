"""Run the FastAPI backend locally with SQLite, FakeRedis, in-memory Qdrant, and seeded demo data."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{(BACKEND_DIR / 'local_demo.db').as_posix()}")
os.environ.setdefault("QDRANT_URL", f"local://{(BACKEND_DIR / '.qdrant_data').as_posix()}")
os.environ.setdefault("MINIO_ENDPOINT", "local")
# Do NOT force ALLOW_LOCAL_FALLBACKS=true or LLM_PROVIDER=mock by default;
# use real embeddings + configured LLM (Ollama / Gemini / OpenAI) unless explicitly overridden.

import fakeredis.aioredis  # noqa: E402
import uvicorn  # noqa: E402
from scripts.reindex import reindex_all  # noqa: E402
from scripts.seed import main as seed_main  # noqa: E402

from app.db.session import Base, get_engine  # noqa: E402
from app.deps import get_redis, set_redis_client  # noqa: E402
from app.main import app  # noqa: E402


async def _init() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Ensure new columns exist on pre-existing local_demo.db
        from sqlalchemy import text

        cols = {
            row[1]
            for row in (await conn.execute(text("PRAGMA table_info(documents)"))).fetchall()
        }
        if "stage" not in cols:
            await conn.execute(text("ALTER TABLE documents ADD COLUMN stage VARCHAR(128)"))
        if "progress_percent" not in cols:
            await conn.execute(
                text("ALTER TABLE documents ADD COLUMN progress_percent INTEGER NOT NULL DEFAULT 0")
            )
        if "content_hash" not in cols:
            await conn.execute(text("ALTER TABLE documents ADD COLUMN content_hash VARCHAR(64)"))
        if "coverage_report" not in cols:
            await conn.execute(text("ALTER TABLE documents ADD COLUMN coverage_report JSON"))

    fake_r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    set_redis_client(fake_r)

    async def _override_redis():
        return fake_r

    app.dependency_overrides[get_redis] = _override_redis
    await seed_main()
    await reindex_all(use_llm_cards=False, skip_unchanged=True)


if __name__ == "__main__":
    asyncio.run(_init())
    uvicorn.run(app, host="127.0.0.1", port=8000)
