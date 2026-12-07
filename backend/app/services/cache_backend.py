"""Cache and rate-limit backend abstraction: Redis (local) vs DynamoDB (serverless AWS)."""

from __future__ import annotations

import asyncio
import json
import time
from abc import ABC, abstractmethod
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_custom_cache_backend: CacheBackend | None = None
_custom_ratelimit_backend: CacheBackend | None = None


class CacheBackend(ABC):
    """Unified async cache & fixed-window counter interface."""

    @abstractmethod
    async def get(self, key: str) -> str | None:
        """Fetch raw string value or None if missing/expired."""

    @abstractmethod
    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """Store string value with TTL in seconds."""

    @abstractmethod
    async def incr(self, key: str, ttl_seconds: int = 0) -> int:
        """Atomically increment counter by 1, setting TTL if `ttl_seconds > 0`."""

    @abstractmethod
    async def lpush_trim(self, key: str, value: str, max_items: int, ttl_seconds: int) -> None:
        """Prepend item to bounded list and refresh TTL."""

    @abstractmethod
    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        """Return slice of items from bounded list."""


class RedisCacheBackend(CacheBackend):
    """Async Redis / FakeRedis backend implementation."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def get(self, key: str) -> str | None:
        raw = await self._client.get(key)
        if raw is None:
            return None
        return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._client.setex(key, max(1, ttl_seconds), value)

    async def incr(self, key: str, ttl_seconds: int = 0) -> int:
        val = int(await self._client.incr(key))
        if val == 1 and ttl_seconds > 0:
            await self._client.expire(key, ttl_seconds)
        return val

    async def lpush_trim(self, key: str, value: str, max_items: int, ttl_seconds: int) -> None:
        await self._client.lpush(key, value)
        await self._client.ltrim(key, 0, max_items - 1)
        await self._client.expire(key, max(1, ttl_seconds))

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = await self._client.lrange(key, start, end)
        out: list[str] = []
        for item in items:
            out.append(item.decode("utf-8") if isinstance(item, bytes) else str(item))
        return out


class DynamoDBCacheBackend(CacheBackend):
    """DynamoDB-backed cache and rate-limit counters with automatic TTL expiration."""

    def __init__(
        self,
        table_name: str,
        region_name: str = "ap-south-1",
        endpoint_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.table_name = table_name
        self.region_name = region_name
        self.endpoint_url = endpoint_url or None
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "dynamodb",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
            )
        return self._client

    @staticmethod
    def _now() -> int:
        return int(time.time())

    def _get_sync(self, key: str) -> str | None:
        resp = self._get_client().get_item(
            TableName=self.table_name,
            Key={"cache_key": {"S": key}},
            ConsistentRead=False,
        )
        item = resp.get("Item")
        if not item:
            return None
        ttl_raw = item.get("ttl", {}).get("N")
        if ttl_raw is not None and int(ttl_raw) > 0 and int(ttl_raw) < self._now():
            return None
        if "val" in item and "S" in item["val"]:
            return str(item["val"]["S"])
        if "counter" in item and "N" in item["counter"]:
            return str(item["counter"]["N"])
        return None

    async def get(self, key: str) -> str | None:
        return await asyncio.to_thread(self._get_sync, key)

    def _set_sync(self, key: str, value: str, ttl_seconds: int) -> None:
        expires_at = self._now() + max(1, ttl_seconds)
        self._get_client().put_item(
            TableName=self.table_name,
            Item={
                "cache_key": {"S": key},
                "val": {"S": value},
                "ttl": {"N": str(expires_at)},
            },
        )

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await asyncio.to_thread(self._set_sync, key, value, ttl_seconds)

    def _incr_sync(self, key: str, ttl_seconds: int) -> int:
        expr = "ADD #c :one"
        names = {"#c": "counter"}
        vals: dict[str, dict[str, str]] = {":one": {"N": "1"}}
        if ttl_seconds > 0:
            expr += " SET #t = if_not_exists(#t, :ttl)"
            names["#t"] = "ttl"
            vals[":ttl"] = {"N": str(self._now() + ttl_seconds)}
        resp = self._get_client().update_item(
            TableName=self.table_name,
            Key={"cache_key": {"S": key}},
            UpdateExpression=expr,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=vals,
            ReturnValues="UPDATED_NEW",
        )
        return int(resp["Attributes"]["counter"]["N"])

    async def incr(self, key: str, ttl_seconds: int = 0) -> int:
        return await asyncio.to_thread(self._incr_sync, key, ttl_seconds)

    def _lpush_trim_sync(self, key: str, value: str, max_items: int, ttl_seconds: int) -> None:
        existing_raw = self._get_sync(key)
        items: list[str] = []
        if existing_raw:
            try:
                loaded = json.loads(existing_raw)
                if isinstance(loaded, list):
                    items = [str(x) for x in loaded]
            except Exception:
                items = []
        items.insert(0, value)
        self._set_sync(key, json.dumps(items[:max_items]), ttl_seconds)

    async def lpush_trim(self, key: str, value: str, max_items: int, ttl_seconds: int) -> None:
        await asyncio.to_thread(self._lpush_trim_sync, key, value, max_items, ttl_seconds)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        raw = await self.get(key)
        if not raw:
            return []
        try:
            loaded = json.loads(raw)
        except Exception:
            return []
        if not isinstance(loaded, list):
            return []
        stop = None if end < 0 else end + 1
        return [str(x) for x in loaded[start:stop]]


def set_cache_backend(
    cache_backend: CacheBackend | None = None,
    ratelimit_backend: CacheBackend | None = None,
) -> None:
    """Override active cache and rate-limit backends (used in tests)."""
    global _custom_cache_backend, _custom_ratelimit_backend
    _custom_cache_backend = cache_backend
    _custom_ratelimit_backend = ratelimit_backend


def get_cache_backend(
    redis_client: Any | None = None, *, purpose: str = "cache"
) -> CacheBackend | None:
    """Return RedisCacheBackend or DynamoDBCacheBackend for cache or ratelimit."""
    if purpose == "ratelimit" and _custom_ratelimit_backend is not None:
        return _custom_ratelimit_backend
    if purpose == "cache" and _custom_cache_backend is not None:
        return _custom_cache_backend

    settings = get_settings()
    if settings.active_cache_backend == "dynamodb":
        table = (
            settings.DYNAMODB_RATELIMIT_TABLE
            if purpose == "ratelimit"
            else settings.DYNAMODB_CACHE_TABLE
        )
        return DynamoDBCacheBackend(
            table_name=table,
            region_name=settings.AWS_REGION,
            endpoint_url=settings.AWS_ENDPOINT_URL or None,
        )
    if redis_client is None:
        return None
    return RedisCacheBackend(redis_client)
