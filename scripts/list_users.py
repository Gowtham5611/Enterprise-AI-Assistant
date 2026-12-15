"""List user accounts (without password hashes) using configured secrets backend."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.core.secrets import load_secrets_into_settings  # noqa: E402
from app.db.models import User  # noqa: E402
from app.db.session import get_session_factory, reset_engine  # noqa: E402


async def fetch_users_summary() -> list[dict[str, Any]]:
    """Fetch user email, role, active flag, and creation timestamp without password hashes."""
    settings = get_settings()
    if settings.active_secrets_backend == "ssm":
        load_secrets_into_settings(settings)
        reset_engine()

    session_factory = get_session_factory()
    async with session_factory() as db:
        res = await db.execute(
            select(User.email, User.role, User.status, User.is_active, User.created_at).order_by(
                User.created_at.asc()
            )
        )
        rows = res.all()
        return [
            {
                "email": str(row.email),
                "role": str(row.role),
                "status": str(getattr(row, "status", "active")),
                "is_active": bool(row.is_active),
                "created_at": row.created_at.isoformat() if row.created_at else "",
            }
            for row in rows
        ]


def format_users_table(users: list[dict[str, Any]]) -> str:
    """Render user rows cleanly as an ASCII table without sensitive fields."""
    header = f"{'Email':<36} | {'Role':<10} | {'Status':<10} | {'Active':<6} | Created"
    sep = "-" * 96
    lines = [header, sep]
    for u in users:
        lines.append(
            f"{str(u.get('email', '')):<36} | "
            f"{str(u.get('role', '')):<10} | "
            f"{str(u.get('status', 'active')):<10} | "
            f"{str(bool(u.get('is_active', False))):<6} | "
            f"{str(u.get('created_at', ''))}"
        )
    return "\n".join(lines)


async def _list_users_cli() -> int:
    users = await fetch_users_summary()
    print(format_users_table(users))
    return 0


def main() -> int:
    """CLI entrypoint."""
    return asyncio.run(_list_users_cli())


if __name__ == "__main__":
    raise SystemExit(main())
