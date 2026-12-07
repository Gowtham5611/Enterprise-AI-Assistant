"""Unit tests for Phase 1 DynamoDB cache/ratelimit, JobStatusStore, and SQSQueueBackend."""

from __future__ import annotations

import json
import time
from unittest.mock import MagicMock

import pytest

from app.core.errors import RateLimitError
from app.core.rate_limit import check_rate_limit
from app.services.cache_backend import DynamoDBCacheBackend, set_cache_backend
from app.services.job_store import DynamoDBJobStore, LocalJobStore
from app.services.queue_backend import SQSQueueBackend


@pytest.mark.asyncio
async def test_dynamodb_cache_backend_and_ratelimit() -> None:
    store: dict[str, dict] = {}
    mock_ddb = MagicMock()

    def _put_item(TableName: str, Item: dict) -> dict:
        store[Item["cache_key"]["S"]] = Item
        return {}

    def _get_item(TableName: str, Key: dict, ConsistentRead: bool = False) -> dict:
        item = store.get(Key["cache_key"]["S"])
        return {"Item": item} if item else {}

    def _update_item(TableName: str, Key: dict, **kwargs) -> dict:
        k = Key["cache_key"]["S"]
        cur = int(store.get(k, {}).get("counter", {}).get("N", "0")) + 1
        ttl_val = kwargs["ExpressionAttributeValues"].get(":ttl", {}).get("N", str(int(time.time()) + 60))
        store[k] = {"cache_key": {"S": k}, "counter": {"N": str(cur)}, "ttl": {"N": ttl_val}}
        return {"Attributes": {"counter": {"N": str(cur)}}}

    mock_ddb.put_item.side_effect = _put_item
    mock_ddb.get_item.side_effect = _get_item
    mock_ddb.update_item.side_effect = _update_item

    ddb = DynamoDBCacheBackend(table_name="cache-tbl", client=mock_ddb)
    await ddb.set("hello", "world", ttl_seconds=120)
    assert await ddb.get("hello") == "world"

    # Expired TTL should not be returned
    store["old"] = {"cache_key": {"S": "old"}, "val": {"S": "stale"}, "ttl": {"N": "1"}}
    assert await ddb.get("old") is None

    await ddb.lpush_trim("vecs", json.dumps({"v": [1, 0]}), max_items=2, ttl_seconds=60)
    await ddb.lpush_trim("vecs", json.dumps({"v": [0, 1]}), max_items=2, ttl_seconds=60)
    await ddb.lpush_trim("vecs", json.dumps({"v": [1, 1]}), max_items=2, ttl_seconds=60)
    items = await ddb.lrange("vecs", 0, 10)
    assert len(items) == 2

    # Rate limit via DynamoDB backend
    set_cache_backend(ratelimit_backend=ddb)
    try:
        await check_rate_limit(None, "user:test", limit=2, window_seconds=60)
        await check_rate_limit(None, "user:test", limit=2, window_seconds=60)
        with pytest.raises(RateLimitError):
            await check_rate_limit(None, "user:test", limit=2, window_seconds=60)
    finally:
        set_cache_backend(None, None)


@pytest.mark.asyncio
async def test_local_and_dynamodb_job_store() -> None:
    local = LocalJobStore()
    await local.put_job({"job_id": "job-1", "owner_id": "u1", "job_type": "report", "status": "QUEUED"})
    await local.update_job("job-1", status="READY", progress_percent=100, result_key="reports/r1.pdf")
    fetched = await local.get_job("job-1")
    assert fetched is not None
    assert fetched["status"] == "READY"
    assert fetched["result_key"] == "reports/r1.pdf"

    items: dict[str, dict] = {}
    mock_ddb = MagicMock()
    mock_ddb.put_item.side_effect = lambda TableName, Item: items.setdefault(Item["job_id"]["S"], Item)
    mock_ddb.get_item.side_effect = lambda TableName, Key: (
        {"Item": items[Key["job_id"]["S"]]} if Key["job_id"]["S"] in items else {}
    )
    mock_ddb.update_item.side_effect = lambda TableName, Key, **kw: {"Attributes": items[Key["job_id"]["S"]]}

    ddb_jobs = DynamoDBJobStore(table_name="jobs-tbl", client=mock_ddb)
    await ddb_jobs.put_job({"job_id": "job-2", "owner_id": "u2", "job_type": "ingest", "status": "QUEUED"})
    got = await ddb_jobs.get_job("job-2")
    assert got is not None
    assert got["job_id"] == "job-2"
    assert got["status"] == "QUEUED"


def test_sqs_queue_backend_sends_messages() -> None:
    mock_sqs = MagicMock()
    mock_sqs.send_message.return_value = {"MessageId": "msg-123"}
    q = SQSQueueBackend(
        ingest_queue_url="https://sqs.ap-south-1.amazonaws.com/123/ingest",
        report_queue_url="https://sqs.ap-south-1.amazonaws.com/123/report",
        client=mock_sqs,
    )
    msg_id = q.enqueue_ingest({"document_id": "doc-1", "key": "uploads/u1/doc-1/a.pdf"})
    assert msg_id == "msg-123"
    rep_id = q.enqueue_report({"job_id": "rep-1"})
    assert rep_id == "msg-123"
    assert mock_sqs.send_message.call_count == 2
