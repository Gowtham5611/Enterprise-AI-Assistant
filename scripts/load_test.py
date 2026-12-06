"""Concurrent load test for chat and health endpoints -> docs/PERFORMANCE.md."""

from __future__ import annotations

import asyncio
import os
import platform
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PERF_DOC = ROOT / "docs" / "PERFORMANCE.md"


async def _run_endpoint_load(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: dict[str, str],
    json_body: dict | None,
    total_requests: int,
    concurrency: int,
) -> dict[str, float]:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    errors = 0

    async def _one() -> None:
        nonlocal errors
        async with sem:
            t0 = time.perf_counter()
            try:
                if method == "POST":
                    r = await client.post(url, headers=headers, json=json_body)
                else:
                    r = await client.get(url, headers=headers)
                if r.status_code >= 400:
                    errors += 1
            except Exception:
                errors += 1
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    t_start = time.perf_counter()
    await asyncio.gather(*[_one() for _ in range(total_requests)])
    wall_s = time.perf_counter() - t_start

    latencies_ms.sort()
    n = len(latencies_ms)
    return {
        "requests": total_requests,
        "concurrency": concurrency,
        "p50_ms": round(latencies_ms[n // 2], 2),
        "p95_ms": round(latencies_ms[min(n - 1, int(n * 0.95))], 2),
        "throughput_rps": round(total_requests / wall_s, 2) if wall_s > 0 else 0.0,
        "error_rate": round(errors / total_requests, 4),
    }


async def main(base_url: str = "http://127.0.0.1:8000") -> None:
    api = base_url.rstrip("/") + "/api/v1"
    async with httpx.AsyncClient(timeout=30.0) as client:
        login = await client.post(
            f"{api}/auth/login",
            json={"email": "employee@company.com", "password": "Employee123!"},
        )
        token = login.json()["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        health_stats = await _run_endpoint_load(
            client, "GET", f"{base_url}/health", {}, None, total_requests=60, concurrency=10
        )
        chat_stats = await _run_endpoint_load(
            client,
            "POST",
            f"{api}/chat",
            headers,
            {"question": "How many paid leaves can an employee take in a year?"},
            total_requests=30,
            concurrency=5,
        )

    lines = [
        "# Performance & Load Test Report",
        "",
        f"**Run Date**: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        f"**Hardware / OS**: {platform.platform()} ({os.cpu_count()} logical CPUs)",
        "**Target**: Local FastAPI (`uvicorn` 1 worker, SQLite + FakeRedis + Qdrant `:memory:` + `LLM_PROVIDER=mock`)",
        "**Command**: `backend/.venv/Scripts/python scripts/load_test.py`",
        "",
        "| Endpoint | Requests | Concurrency | p50 Latency (ms) | p95 Latency (ms) | Throughput (req/s) | Error Rate |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| `GET /health` | {health_stats['requests']} | {health_stats['concurrency']} | {health_stats['p50_ms']} | {health_stats['p95_ms']} | {health_stats['throughput_rps']} | {health_stats['error_rate']} |",
        f"| `POST /api/v1/chat` (SSE, cached+RAG) | {chat_stats['requests']} | {chat_stats['concurrency']} | {chat_stats['p50_ms']} | {chat_stats['p95_ms']} | {chat_stats['throughput_rps']} | {chat_stats['error_rate']} |",
    ]
    PERF_DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {PERF_DOC}")


if __name__ == "__main__":
    asyncio.run(main())
