"""Async client for KoboldCpp's native ``/api/v1/generate`` endpoint."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, AsyncIterator, Sequence

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://127.0.0.1:5001"


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %.1f", name, raw, default)
        return default
    if value <= 0:
        logger.warning("Ignoring non-positive %s=%r; using %.1f", name, raw, default)
        return default
    return value


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %d", name, raw, default)
        return default
    if value < 1:
        logger.warning("Ignoring non-positive %s=%r; using %d", name, raw, default)
        return default
    return value


class KoboldError(RuntimeError):
    """Base class for errors safe to surface to the WebSocket client."""

    code = "kobold_error"


class KoboldUnavailableError(KoboldError):
    code = "kobold_unavailable"


class KoboldTimeoutError(KoboldError):
    code = "kobold_timeout"


class KoboldAPIError(KoboldError):
    code = "kobold_api_error"

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class KoboldResponseError(KoboldError):
    code = "kobold_bad_response"


def _response_detail(response: httpx.Response) -> str:
    """Extract a short diagnostic without dumping a large HTML error page."""
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("detail", "error", "message"):
            value = data.get(key)
            if value:
                return str(value)[:300]
    text = " ".join(response.text.split())
    return text[:300] or "no response body"


class KoboldClient:
    """Reusable async HTTP client for a local KoboldCpp instance."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        *,
        max_length: int | None = None,
        max_context_length: int = 4_096,
        temperature: float = 0.8,
        top_p: float = 0.9,
        top_k: int = 40,
        repetition_penalty: float = 1.08,
        stop_sequence: Sequence[str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (
            base_url or os.getenv("KOBOLD_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        self.timeout = timeout if timeout is not None else _env_float(
            "KOBOLD_TIMEOUT_SECONDS", 180.0
        )
        self.max_length = (
            max_length
            if max_length is not None
            else _env_int("KOBOLD_MAX_LENGTH", 512)
        )
        self.max_context_length = max_context_length
        self.temperature = temperature
        self.top_p = top_p
        self.top_k = top_k
        self.repetition_penalty = repetition_penalty
        self.stop_sequence = (
            list(stop_sequence)
            if stop_sequence is not None
            else [
                # Stop only on clear speaker-turn boundaries. A bare newline
                # must not stop generation because paragraph breaks are normal.
                "\nUser:",
                "\nYou:",
                "\n### User:",
                "\n[System:",
                "\nSystem:",
                "\nAssistant:",
            ]
        )
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    @property
    def is_started(self) -> bool:
        return self._client is not None and not self._client.is_closed

    async def start(self) -> None:
        """Create the underlying connection pool (no network call is made)."""
        if self.is_started:
            return
        try:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                # Local engines must never be routed through a system proxy.
                trust_env=False,
                timeout=httpx.Timeout(
                    self.timeout,
                    connect=min(10.0, self.timeout),
                ),
                headers={"Content-Type": "application/json"},
                transport=self._transport,
            )
        except Exception as exc:
            raise KoboldUnavailableError(
                f"Could not initialize the KoboldCpp HTTP client: {exc}"
            ) from exc

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "KoboldClient":
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def _get_client(self) -> httpx.AsyncClient:
        if not self.is_started:
            await self.start()
        assert self._client is not None
        return self._client

    def _build_payload(
        self,
        prompt: str,
        *,
        max_length: int | None = None,
        temperature: float | None = None,
        stop_sequence: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "prompt": prompt,
            "max_length": max_length if max_length is not None else self.max_length,
            "max_context_length": self.max_context_length,
            "temperature": (
                temperature if temperature is not None else self.temperature
            ),
            "top_p": self.top_p,
            "top_k": self.top_k,
            "rep_pen": self.repetition_penalty,
            "stop_sequence": (
                list(stop_sequence)
                if stop_sequence is not None
                else self.stop_sequence
            ),
        }

    async def generate(
        self,
        prompt: str,
        *,
        max_length: int | None = None,
        temperature: float | None = None,
        stop_sequence: Sequence[str] | None = None,
    ) -> str:
        """Generate one completion, with optional per-request overrides.

        The main roleplay chat calls this with its defaults. Background
        utilities such as scene translation can pass a shorter budget and
        stricter sampling without changing the roleplay behavior.
        """
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")

        payload = self._build_payload(
            prompt,
            max_length=max_length,
            temperature=temperature,
            stop_sequence=stop_sequence,
        )
        client = await self._get_client()

        try:
            response = await client.post("/api/v1/generate", json=payload)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise KoboldTimeoutError(
                f"KoboldCpp did not respond within {self.timeout:.0f} seconds."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise KoboldAPIError(
                f"KoboldCpp returned HTTP {exc.response.status_code}: "
                f"{_response_detail(exc.response)}",
                status_code=exc.response.status_code,
            ) from exc
        except httpx.RequestError as exc:
            raise KoboldUnavailableError(
                f"KoboldCpp is not reachable at {self.base_url}. "
                "Start KoboldCpp with its API enabled on port 5001."
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise KoboldResponseError(
                "KoboldCpp returned a response that was not valid JSON."
            ) from exc

        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or not results:
            raise KoboldResponseError(
                "KoboldCpp returned no generation results."
            )
        first = results[0]
        text = first.get("text") if isinstance(first, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise KoboldResponseError("KoboldCpp returned an empty reply.")
        return text.strip()

    async def generate_stream(
        self,
        prompt: str,
        *,
        max_length: int | None = None,
        temperature: float | None = None,
        stop_sequence: Sequence[str] | None = None,
    ) -> AsyncIterator[str]:
        """Stream completion chunks from KoboldCpp SSE, falling back to /api/v1/generate."""
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")

        payload = self._build_payload(
            prompt,
            max_length=max_length,
            temperature=temperature,
            stop_sequence=stop_sequence,
        )
        client = await self._get_client()
        yielded_any = False

        try:
            async with client.stream(
                "POST", "/api/extra/generate/stream", json=payload
            ) as response:
                if response.status_code in {404, 405, 501}:
                    full = await self.generate(
                        prompt,
                        max_length=max_length,
                        temperature=temperature,
                        stop_sequence=stop_sequence,
                    )
                    yield full
                    return
                if response.is_error:
                    await response.aread()
                    raise KoboldAPIError(
                        f"KoboldCpp returned HTTP {response.status_code}: "
                        f"{_response_detail(response)}",
                        status_code=response.status_code,
                    )

                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        event_data = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(event_data, dict):
                        continue
                    token = event_data.get("token")
                    if token is None:
                        token = event_data.get("text")
                    if isinstance(token, str) and token:
                        yielded_any = True
                        yield token
        except httpx.TimeoutException as exc:
            raise KoboldTimeoutError(
                f"KoboldCpp did not respond within {self.timeout:.0f} seconds."
            ) from exc
        except httpx.RequestError as exc:
            raise KoboldUnavailableError(
                f"KoboldCpp is not reachable at {self.base_url}. "
                "Start KoboldCpp with its API enabled on port 5001."
            ) from exc

        if not yielded_any:
            raise KoboldResponseError("KoboldCpp returned an empty reply.")
