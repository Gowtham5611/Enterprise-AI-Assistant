"""Idempotently initialize the Qdrant collection and payload indexes."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.core.secrets import load_secrets_into_settings  # noqa: E402
from app.services.retrieval.embeddings import get_active_embedding_provider  # noqa: E402
from app.services.retrieval.vector_store import ensure_collection  # noqa: E402


def main() -> int:
    """Create the Qdrant collection and keyword payload indexes if missing."""
    settings = get_settings()
    if settings.active_secrets_backend == "ssm":
        load_secrets_into_settings(settings)

    dim_env = os.getenv("EMBEDDING_DIM", "").strip()
    if dim_env:
        dim = int(dim_env)
    else:
        import asyncio

        provider = asyncio.run(get_active_embedding_provider(None))
        dim = provider.dimension or settings.EMBEDDING_DIMENSION

    collection = ensure_collection(vector_size=dim)
    print(f"Qdrant collection ready: {collection} (dim={dim})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
