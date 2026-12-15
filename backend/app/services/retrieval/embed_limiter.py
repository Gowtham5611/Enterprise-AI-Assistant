"""Shared provider rate limiter (RPM & TPM), retry-hint parser, and UI-safe error mapper."""

from __future__ import annotations

import math
import random
import re
import threading
import time
from collections.abc import Callable
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_RETRY_DELAY_RE = re.compile(
    r"(?:retryDelay['\"]?\s*:\s*['\"]?|please\s+retry\s+in\s+)(\d+(?:\.\d+)?)s?",
    re.IGNORECASE,
)

_FORBIDDEN_ERROR_MARKERS = (
    "{",
    "traceback",
    "resource_exhausted",
    "http://",
    "https://",
)


class RateLimitBudgetTimeoutError(RuntimeError):
    """Raised when waiting for provider rate-limit budget exceeds remaining worker time."""

    def __init__(self, wait_seconds: float, message: str = "") -> None:
        self.wait_seconds = float(wait_seconds)
        super().__init__(
            message or f"Provider rate-limit wait ({wait_seconds:.1f}s) exceeds remaining budget"
        )


def estimate_tokens_for_texts(texts: list[str]) -> int:
    """Estimate input tokens conservatively using ~3.5 characters per token."""
    total_chars = sum(len(t or "") for t in texts)
    if total_chars <= 0:
        return 1
    return max(1, int(math.ceil(total_chars / 3.5)))


def is_rate_limit_error(exc: Exception) -> bool:
    """Return True if exception represents an HTTP 429 or upstream rate limit."""
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    if status == 429:
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "resource_exhausted", "rate limit", "rate-limit"))


def is_transient_provider_error(exc: Exception) -> bool:
    """Return True for rate-limit, 5xx, timeout, or connection errors safe to retry."""
    if is_rate_limit_error(exc):
        return True
    if isinstance(exc, TimeoutError):
        return True
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    if status in {500, 502, 503, 504}:
        return True
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("500", "502", "503", "504", "timeout", "timed out", "unavailable", "connect")
    )


def extract_retry_delay_seconds(exc: Exception) -> float | None:
    """Extract RetryInfo.retryDelay or Retry-After header seconds from an exception."""
    resp = getattr(exc, "response", None)
    if resp is not None:
        headers = getattr(resp, "headers", None)
        if headers:
            ra = headers.get("retry-after") or headers.get("Retry-After")
            if ra is not None:
                try:
                    return max(0.0, float(ra))
                except ValueError:
                    pass

    resp_json = getattr(exc, "response_json", None) or getattr(exc, "details", None)
    text = f"{exc}\n{resp_json or ''}"
    match = _RETRY_DELAY_RE.search(text)
    if match:
        try:
            return max(0.0, float(match.group(1)))
        except ValueError:
            pass
    return None


def sanitize_provider_error(exc_or_msg: Exception | str | None) -> str | None:
    """Convert internal/provider exceptions into a concise single-sentence UI message."""
    if exc_or_msg is None:
        return None
    raw = str(exc_or_msg).strip()
    if not raw:
        return None
    low = raw.lower()
    if "decompression" in low or "pixel" in low:
        return "Uploaded image dimensions exceed safety limits and could not be processed."
    if "continuation" in low:
        return (
            "Document processing reached the automatic continuation limit due to provider "
            "rate limits; click Retry to resume."
        )
    if any(tok in low for tok in ("429", "resource_exhausted", "rate limit", "tokens per minute")):
        return (
            "Waiting for provider rate limits delayed processing; "
            "click Retry to resume from saved progress."
        )
    if any(tok in low for tok in ("timeout", "timed out")):
        return (
            "Document processing timed out contacting an external service; "
            "click Retry to resume."
        )
    if len(raw) <= 160 and "\n" not in raw and not any(m in low for m in _FORBIDDEN_ERROR_MARKERS):
        return raw
    return "Document processing encountered an error; click Retry to resume."


class ProviderRateLimiter:
    """Per-UTC-minute shared RPM + TPM limiter backed by DynamoDB, Redis, or memory."""

    _mem_lock = threading.Lock()
    _mem_buckets: dict[tuple[str, int], int] = {}

    def __init__(
        self,
        *,
        scope: str = "embed",
        tpm_budget: int | None = None,
        rpm_budget: int | None = None,
        query_reserve: int | None = None,
        table_name: str | None = None,
        dynamodb_client: Any | None = None,
        redis_client: Any | None = None,
        use_dynamodb: bool | None = None,
    ) -> None:
        settings = get_settings()
        self.scope = scope
        self.tpm_budget = (
            int(tpm_budget) if tpm_budget is not None else settings.GEMINI_EMBED_TPM_BUDGET
        )
        self.rpm_budget = int(rpm_budget) if rpm_budget is not None else 0
        self.query_reserve = (
            int(query_reserve)
            if query_reserve is not None
            else (settings.GEMINI_EMBED_QUERY_RESERVE if scope == "embed" else 0)
        )
        self.table_name = (
            table_name or settings.DYNAMODB_RATELIMIT_TABLE or settings.DYNAMODB_CACHE_TABLE
        )
        self.region_name = settings.AWS_REGION
        self.endpoint_url = settings.AWS_ENDPOINT_URL or None
        self._dynamodb = dynamodb_client
        self._redis = redis_client
        self._use_dynamodb = (
            use_dynamodb
            if use_dynamodb is not None
            else (
                dynamodb_client is not None
                or (
                    settings.active_cache_backend == "dynamodb"
                    and bool(self.table_name)
                    and settings.is_aws_mode
                )
            )
        )

    @classmethod
    def reset_memory_buckets(cls) -> None:
        """Clear local in-memory minute buckets (for isolated tests)."""
        with cls._mem_lock:
            cls._mem_buckets.clear()

    def _get_ddb_client(self) -> Any:
        if self._dynamodb is None:
            import boto3

            self._dynamodb = boto3.client(
                "dynamodb",
                region_name=self.region_name,
                endpoint_url=self.endpoint_url,
            )
        return self._dynamodb

    def _try_reserve_memory(
        self, key_prefix: str, minute_bucket: int, charge: int, cap: int
    ) -> bool:
        with self._mem_lock:
            stale = [k for k in self._mem_buckets if k[1] < minute_bucket - 2]
            for k in stale:
                del self._mem_buckets[k]
            cur = self._mem_buckets.get((key_prefix, minute_bucket), 0)
            if cur + charge > cap:
                return False
            self._mem_buckets[(key_prefix, minute_bucket)] = cur + charge
            return True

    def _try_reserve_dynamodb(
        self, key_prefix: str, minute_bucket: int, charge: int, cap: int, now_epoch: int
    ) -> bool:
        key = f"{key_prefix}:{minute_bucket}"
        max_before = max(0, cap - charge)
        client = self._get_ddb_client()
        try:
            client.update_item(
                TableName=self.table_name,
                Key={"cache_key": {"S": key}},
                UpdateExpression="ADD #c :tokens SET #t = if_not_exists(#t, :ttl)",
                ConditionExpression="attribute_not_exists(#c) OR #c <= :max_before",
                ExpressionAttributeNames={"#c": "counter", "#t": "ttl"},
                ExpressionAttributeValues={
                    ":tokens": {"N": str(charge)},
                    ":max_before": {"N": str(max_before)},
                    ":ttl": {"N": str(now_epoch + 120)},
                },
            )
            return True
        except Exception as exc:
            err_code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if err_code == "ConditionalCheckFailedException" or "ConditionalCheckFailed" in str(
                exc
            ):
                return False
            logger.warning("provider_limiter_dynamodb_fallback", scope=self.scope, error=str(exc))
            return self._try_reserve_memory(key_prefix, minute_bucket, charge, cap)

    def _try_reserve_redis(
        self, key_prefix: str, minute_bucket: int, charge: int, cap: int
    ) -> bool:
        key = f"{key_prefix}:{minute_bucket}"
        try:
            new_val = int(self._redis.incrby(key, charge))
            self._redis.expire(key, 120)
            if new_val > cap:
                self._redis.decrby(key, charge)
                return False
            return True
        except Exception as exc:
            logger.warning("provider_limiter_redis_fallback", scope=self.scope, error=str(exc))
            return self._try_reserve_memory(key_prefix, minute_bucket, charge, cap)

    def _try_reserve_axis(
        self, key_prefix: str, minute_bucket: int, charge: int, cap: int, now_epoch: int
    ) -> bool:
        if self._use_dynamodb:
            return self._try_reserve_dynamodb(key_prefix, minute_bucket, charge, cap, now_epoch)
        if self._redis is not None:
            return self._try_reserve_redis(key_prefix, minute_bucket, charge, cap)
        return self._try_reserve_memory(key_prefix, minute_bucket, charge, cap)

    def _try_reserve(self, minute_bucket: int, charge: int, cap: int, now_epoch: int) -> bool:
        """Backward-compatible single-axis token reservation + optional RPM guard."""
        if self.rpm_budget > 0:
            if not self._try_reserve_axis(
                f"{self.scope}_rpm", minute_bucket, 1, max(1, self.rpm_budget), now_epoch
            ):
                return False
        if self.tpm_budget <= 0:
            return True
        tpm_key = "embed_tpm" if self.scope == "embed" else f"{self.scope}_tpm"
        return self._try_reserve_axis(tpm_key, minute_bucket, charge, cap, now_epoch)

    def acquire(
        self,
        tokens: int = 1,
        *,
        is_query: bool = False,
        deadline_monotonic: float | None = None,
        on_wait: Callable[[float], None] | None = None,
        time_fn: Callable[[], float] = time.time,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[], float] | None = None,
    ) -> float:
        """Reserve RPM + TPM budget in current UTC minute, sleeping until next minute if full."""
        if self.tpm_budget <= 0:
            cap = 1
            charge = 1
        else:
            cap = (
                max(1, self.tpm_budget)
                if is_query
                else max(1, self.tpm_budget - max(0, self.query_reserve))
            )
            charge = max(1, min(int(tokens), cap))
        waited_total = 0.0

        while True:
            now = float(time_fn())
            minute_bucket = int(now // 60)
            if self._try_reserve(minute_bucket, charge, cap, int(now)):
                return waited_total

            next_boundary = (minute_bucket + 1) * 60.0
            jitter = jitter_fn() if jitter_fn is not None else random.uniform(0.25, 1.0)
            wait_seconds = max(0.25, (next_boundary - now) + jitter)

            if (
                deadline_monotonic is not None
                and monotonic_fn() + wait_seconds > deadline_monotonic
            ):
                raise RateLimitBudgetTimeoutError(wait_seconds)

            if on_wait is not None:
                on_wait(wait_seconds)
            logger.info(
                "provider_rate_budget_wait",
                scope=self.scope,
                wait_seconds=round(wait_seconds, 2),
                minute_bucket=minute_bucket,
                charge=charge,
                cap=cap,
                rpm_budget=self.rpm_budget,
                is_query=is_query,
            )
            sleep_fn(wait_seconds)
            waited_total += wait_seconds


class EmbeddingRateLimiter(ProviderRateLimiter):
    """Per-UTC-minute shared embedding token limiter (backward-compatible alias)."""

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("scope", "embed")
        super().__init__(**kwargs)


_shared_limiter: EmbeddingRateLimiter | None = None
_shared_vision_limiter: ProviderRateLimiter | None = None
_shared_llm_limiter: ProviderRateLimiter | None = None


def get_embedding_rate_limiter() -> EmbeddingRateLimiter:
    """Return a singleton shared EmbeddingRateLimiter for the current runtime."""
    global _shared_limiter
    if _shared_limiter is None:
        _shared_limiter = EmbeddingRateLimiter()
    return _shared_limiter


def set_embedding_rate_limiter(limiter: EmbeddingRateLimiter | None) -> None:
    """Override or reset the shared EmbeddingRateLimiter (used in tests)."""
    global _shared_limiter
    _shared_limiter = limiter


def get_vision_rate_limiter() -> ProviderRateLimiter:
    """Return a singleton shared ProviderRateLimiter for vision extraction calls."""
    global _shared_vision_limiter
    if _shared_vision_limiter is None:
        s = get_settings()
        _shared_vision_limiter = ProviderRateLimiter(
            scope="vision",
            rpm_budget=s.VISION_RPM_BUDGET,
            tpm_budget=s.VISION_TPM_BUDGET,
            query_reserve=0,
        )
    return _shared_vision_limiter


def set_vision_rate_limiter(limiter: ProviderRateLimiter | None) -> None:
    """Override or reset the shared vision rate limiter (used in tests)."""
    global _shared_vision_limiter
    _shared_vision_limiter = limiter


def get_llm_rate_limiter() -> ProviderRateLimiter:
    """Return a singleton shared ProviderRateLimiter for chat/helper LLM calls."""
    global _shared_llm_limiter
    if _shared_llm_limiter is None:
        s = get_settings()
        _shared_llm_limiter = ProviderRateLimiter(
            scope="llm",
            rpm_budget=s.LLM_RPM_BUDGET,
            tpm_budget=s.LLM_TPM_BUDGET,
            query_reserve=0,
        )
    return _shared_llm_limiter


def set_llm_rate_limiter(limiter: ProviderRateLimiter | None) -> None:
    """Override or reset the shared LLM rate limiter (used in tests)."""
    global _shared_llm_limiter
    _shared_llm_limiter = limiter
