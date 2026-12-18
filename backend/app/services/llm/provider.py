"""LLM provider abstraction supporting Ollama (default), Gemini, OpenAI, and Mock."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _is_transient_error(exc: Exception) -> bool:
    """Return True if an upstream LLM failure is likely transient and safe to retry."""
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx.ConnectError)):
        return True
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "429",
            "500",
            "502",
            "503",
            "504",
            "timeout",
            "timed out",
            "rate",
            "unavailable",
            "resource_exhausted",
        )
    )


class LLMProvider(ABC):
    """Abstract interface for chat completion and streaming."""

    model_name: str = "unknown"

    @abstractmethod
    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a complete response."""

    @abstractmethod
    async def stream_generate(
        self, system_prompt: str, user_prompt: str
    ) -> AsyncGenerator[str, None]:
        """Yield response tokens incrementally."""


class OllamaProvider(LLMProvider):
    """Local Ollama chat API provider."""

    def __init__(self, base_url: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            res = await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model_name,
                    "stream": False,
                    "options": {"temperature": 0.1},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            res.raise_for_status()
            return str(res.json().get("message", {}).get("content", ""))

    async def stream_generate(
        self, system_prompt: str, user_prompt: str
    ) -> AsyncGenerator[str, None]:
        import asyncio

        from app.services.retrieval.embed_limiter import (
            estimate_tokens_for_texts,
            get_llm_rate_limiter,
        )

        est_tokens = estimate_tokens_for_texts([system_prompt, user_prompt])
        await asyncio.to_thread(get_llm_rate_limiter().acquire, est_tokens, is_query=True)
        async with (
            httpx.AsyncClient(timeout=120.0) as client,
            client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model_name,
                    "stream": True,
                    "options": {"temperature": 0.1},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            ) as res,
        ):
            res.raise_for_status()
            async for line in res.aiter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                content = data.get("message", {}).get("content")
                if content:
                    yield str(content)
                if data.get("done"):
                    break


class OpenAIProvider(LLMProvider):
    """OpenAI chat completions provider (also base for OpenAI-compatible APIs like Groq)."""

    endpoint_url: str = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model_name = model
        self._http_client: httpx.AsyncClient | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=90.0,
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            )
        return self._http_client

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        import asyncio
        import random

        from app.services.retrieval.embed_limiter import (
            estimate_tokens_for_texts,
            extract_retry_delay_seconds,
            get_llm_rate_limiter,
            is_rate_limit_error,
        )

        est_tokens = estimate_tokens_for_texts([system_prompt, user_prompt])
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                await asyncio.to_thread(
                    get_llm_rate_limiter().acquire, est_tokens, is_query=True
                )
                client = self._get_http_client()
                res = await client.post(
                    self.endpoint_url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model_name,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.1,
                    },
                )
                if res.status_code in {429, 500, 502, 503, 504} and attempt < 3:
                    hint = None
                    if res.status_code == 429:
                        ra = res.headers.get("retry-after") or res.headers.get("Retry-After")
                        if ra:
                            try:
                                hint = float(ra)
                            except ValueError:
                                hint = None
                        if hint is None:
                            try:
                                hint = extract_retry_delay_seconds(RuntimeError(res.text))
                            except Exception:
                                hint = None
                    base = hint if hint is not None else 0.5 * (2**attempt)
                    wait_s = base + random.uniform(0.1, 0.75)
                    await asyncio.sleep(min(60.0, wait_s))
                    continue
                res.raise_for_status()
                return str(res.json()["choices"][0]["message"]["content"])
            except Exception as exc:
                last_exc = exc
                if attempt < 3 and _is_transient_error(exc):
                    hint = extract_retry_delay_seconds(exc) if is_rate_limit_error(exc) else None
                    wait_s = (hint if hint is not None else 0.5 * (2**attempt)) + random.uniform(
                        0.1, 0.75
                    )
                    await asyncio.sleep(min(60.0, wait_s))
                    continue
                break
        raise RuntimeError(
            f"LLM provider request failed for model '{self.model_name}' after retries: {last_exc}"
        ) from last_exc

    async def stream_generate(
        self, system_prompt: str, user_prompt: str
    ) -> AsyncGenerator[str, None]:
        import asyncio

        from app.services.retrieval.embed_limiter import (
            estimate_tokens_for_texts,
            get_llm_rate_limiter,
        )

        est_tokens = estimate_tokens_for_texts([system_prompt, user_prompt])
        await asyncio.to_thread(get_llm_rate_limiter().acquire, est_tokens, is_query=True)
        client = self._get_http_client()
        async with client.stream(
            "POST",
            self.endpoint_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model_name,
                "stream": True,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.1,
            },
        ) as res:
            res.raise_for_status()
            async for line in res.aiter_lines():
                if not line.startswith("data: "):
                    continue
                payload = line[6:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                    delta = chunk["choices"][0]["delta"].get("content")
                    if delta:
                        yield str(delta)
                except Exception:
                    continue


class GeminiProvider(LLMProvider):
    """Google Gemini provider via google-genai."""

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model_name = model
        self._genai_client: Any = None

    def _get_client(self) -> Any:
        if self._genai_client is None:
            from google import genai

            self._genai_client = genai.Client(api_key=self.api_key)
        return self._genai_client

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        import asyncio
        import random

        from google.genai import types

        from app.services.retrieval.embed_limiter import (
            estimate_tokens_for_texts,
            extract_retry_delay_seconds,
            get_llm_rate_limiter,
            is_rate_limit_error,
        )

        def _call() -> str:
            est_tokens = estimate_tokens_for_texts([system_prompt, user_prompt])
            get_llm_rate_limiter().acquire(est_tokens, is_query=True)
            client = self._get_client()
            resp = client.models.generate_content(
                model=self.model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.1,
                ),
            )
            return str(resp.text or "")

        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                return await asyncio.wait_for(asyncio.to_thread(_call), timeout=45.0)
            except Exception as exc:
                last_exc = exc
                if attempt < 3 and _is_transient_error(exc):
                    hint = extract_retry_delay_seconds(exc) if is_rate_limit_error(exc) else None
                    wait_s = (hint if hint is not None else 0.5 * (2**attempt)) + random.uniform(
                        0.1, 0.75
                    )
                    await asyncio.sleep(min(60.0, wait_s))
                    continue
                break
        raise RuntimeError(
            f"Gemini generation failed for model '{self.model_name}' after 4 attempts: {last_exc}"
        ) from last_exc

    async def stream_generate(
        self, system_prompt: str, user_prompt: str
    ) -> AsyncGenerator[str, None]:
        import asyncio
        import threading

        from google.genai import types

        from app.services.retrieval.embed_limiter import (
            estimate_tokens_for_texts,
            get_llm_rate_limiter,
        )

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        def _worker() -> None:
            try:
                est_tokens = estimate_tokens_for_texts([system_prompt, user_prompt])
                get_llm_rate_limiter().acquire(est_tokens, is_query=True)
                client = self._get_client()
                stream = client.models.generate_content_stream(
                    model=self.model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.1,
                    ),
                )
                for chunk in stream:
                    txt = getattr(chunk, "text", None)
                    if txt:
                        loop.call_soon_threadsafe(queue.put_nowait, str(txt))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=_worker, daemon=True).start()
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item


class GroqProvider(OpenAIProvider):
    """Groq fast inference provider via OpenAI-compatible API."""

    endpoint_url: str = "https://api.groq.com/openai/v1/chat/completions"


class MockLLMProvider(LLMProvider):
    """Deterministic context-grounded LLM used in unit tests and offline evaluation."""

    def __init__(self) -> None:
        self.model_name = "mock-llm"

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        if (
            "factual consistency evaluator" in system_prompt
            or "factual consistency evaluator" in user_prompt
        ):
            return '{"faithful": true, "score": 0.95, "reason": "Supported by context."}'
        if "standalone search query" in user_prompt:
            match = re.search(r"Latest question:\s*(.+)", user_prompt)
            return match.group(1).strip() if match else user_prompt
        if "alternative search paraphrases" in user_prompt:
            return "company leave policy\nannual paid leave allowance\nemployee vacation days"

        # Extract first source tag and relevant sentence(s) from Context:
        src_match = re.search(
            r"\[([^\]]+,\s*page\s*\d+)\]\s*\n(.*?)(?:\n---\n|\n\nQuestion:|\Z)",
            user_prompt,
            re.DOTALL,
        )
        if not src_match:
            return "I could not find this in the available documents."
        cite = src_match.group(1).replace("page ", "")
        body = " ".join(src_match.group(2).strip().split())
        q_match = re.search(r"Question:\s*(.+)", user_prompt)
        q_words = set(re.findall(r"[a-z0-9]{3,}", (q_match.group(1) if q_match else "").lower()))
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
        best = max(
            sentences,
            key=lambda s: sum(1 for w in q_words if w in s.lower()),
            default=body[:300],
        )
        return f"Based on the available documents: {best} [{cite}]"

    async def stream_generate(
        self, system_prompt: str, user_prompt: str
    ) -> AsyncGenerator[str, None]:
        full = await self.generate(system_prompt, user_prompt)
        for word in full.split(" "):
            yield word + " "


def get_llm_provider() -> LLMProvider:
    """Return the configured LLM provider; fail clearly if unavailable unless fallbacks enabled."""
    settings = get_settings()
    kind = settings.active_llm_backend
    if kind == "mock":
        if not settings.ALLOW_LOCAL_FALLBACKS:
            raise RuntimeError(
                "LLM not available: start Ollama or set GEMINI_API_KEY "
                "(LLM_PROVIDER=mock requires ALLOW_LOCAL_FALLBACKS=true)."
            )
        return MockLLMProvider()
    if kind == "openai":
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("LLM not available: LLM_PROVIDER=openai requires OPENAI_API_KEY.")
        return OpenAIProvider(settings.OPENAI_API_KEY, settings.OPENAI_MODEL)
    if kind == "groq":
        if not settings.GROQ_API_KEY:
            raise RuntimeError("LLM not available: LLM_BACKEND=groq requires GROQ_API_KEY.")
        return GroqProvider(settings.GROQ_API_KEY, settings.GROQ_MODEL)
    if kind == "gemini":
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("LLM not available: LLM_PROVIDER=gemini requires GEMINI_API_KEY.")
        return GeminiProvider(settings.GEMINI_API_KEY, settings.active_gemini_chat_model)
    return OllamaProvider(settings.OLLAMA_BASE_URL, settings.OLLAMA_MODEL)


def get_helper_llm_provider() -> LLMProvider:
    """Return fast helper LLM provider (rewrite, contextual chunking, graph extraction)."""
    settings = get_settings()
    kind = settings.active_llm_backend
    if kind == "gemini" and settings.GEMINI_API_KEY:
        return GeminiProvider(settings.GEMINI_API_KEY, settings.GEMINI_HELPER_MODEL)
    if kind == "groq" and settings.GROQ_API_KEY:
        return GroqProvider(settings.GROQ_API_KEY, settings.GROQ_MODEL)
    return get_llm_provider()


async def check_llm_available() -> tuple[bool, str, str]:
    """Return (available, model_name, detail) for the configured LLM provider."""
    try:
        provider = get_llm_provider()
    except RuntimeError as exc:
        return False, "unavailable", str(exc)

    if isinstance(provider, OllamaProvider):
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{provider.base_url}/api/tags")
                resp.raise_for_status()
                models = [m.get("name", "") for m in resp.json().get("models", [])]
                has_model = any(provider.model_name.split(":")[0] in m for m in models)
                if not has_model:
                    return (
                        False,
                        provider.model_name,
                        f"Ollama is running, but model '{provider.model_name}' is not pulled yet.",
                    )
                return True, provider.model_name, "ok"
        except Exception as exc:
            return (
                False,
                provider.model_name,
                f"LLM not available: start Ollama or set GEMINI_API_KEY ({exc})",
            )
    return True, provider.model_name, "ok"
