"""Async client for the local BooruNL prose-to-tags llama.cpp server.

The server runs on port 5002 and is a raw completion endpoint (not a chat or
instruction model). It accepts English scene descriptions and returns Danbooru
tags. The client tries llama.cpp's native ``/completion`` endpoint first and
falls back to the OpenAI-compatible ``/v1/completions`` endpoint.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://127.0.0.1:5002"
BOORUNL_PROMPT_TEMPLATE = "### Input: Tag this prompt: {scene} ### Tags:"

MAX_TAGS = 25
MAX_TAG_WORDS = 6
MAX_TAG_CHARS = 80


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


class TaggerError(RuntimeError):
    """Base class for BooruNL errors."""

    code = "tagger_error"


class TaggerUnavailableError(TaggerError):
    code = "tagger_unavailable"


class TaggerTimeoutError(TaggerError):
    code = "tagger_timeout"


class TaggerAPIError(TaggerError):
    code = "tagger_api_error"

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class TaggerResponseError(TaggerError):
    code = "tagger_bad_response"


_THINK_BLOCK_RE = re.compile(
    r"<(?:think|thinking)>.*?</(?:think|thinking)>", re.IGNORECASE | re.DOTALL
)
_THINK_TAG_RE = re.compile(r"</?think(?:ing)?>", re.IGNORECASE)
_SPECIAL_TOKEN_RE = re.compile(r"<\|[^|]*\|>")
_CODE_FENCE_RE = re.compile(r"```[a-zA-Z0-9_+-]*")
_TAGS_MARKER_RE = re.compile(r"(?:danbooru\s+)?tags?\s*[:=]\s*", re.IGNORECASE)
_BULLET_RE = re.compile(r"^(?:[-*\u2022\u25aa\u25e6]|\d+[.)])\s*")
_PROSE_MARKERS_RE = re.compile(
    r"\b(?:the scene|this scene|the image|this image|here (?:are|is)|"
    r"i see|i think|based on|shows|depicts|appears|wearing|wears|"
    r"has|have|having|is|are|was|were|with|no tags?|just prose|"
    r"plain text|as an ai|i cannot|i can't|unable to|"
    r"you|she|he|they|we|i|her|his|their|its|my|your|our|"
    r"the|a|an|danbooru|tags?|usually|generally|typically|"
    r"expected|format)\b",
    re.IGNORECASE,
)
_LEADING_FILLER_RE = re.compile(
    r"^(?:okay|ok|so|well|now|first|then|and|but|also|um|uh|oh|the|a|an)"
    r"\b[\s,:]+",
    re.IGNORECASE,
)
_FILLER_WORD_RE = re.compile(
    r"\b(?:okay|ok|so|then|also|well|um|uh|maybe|actually|basically)\b(?!-)",
    re.IGNORECASE,
)
_FILLER_PHRASE_RE = re.compile(
    r"\b(?:no need|not needed|nothing else|never mind|that'?s all)\b",
    re.IGNORECASE,
)
_FILLER_EXACT = {
    "okay", "ok", "so", "first", "then", "and", "but", "also", "well",
    "now", "no", "yes", "maybe", "actually", "basically", "please", "sure",
    "here", "there", "this", "that", "it", "is", "are", "was", "were", "be",
    "been", "the", "a", "an", "no need",
}
_VALID_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9 _'()\-:]*$")
_FALLBACK_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'_-]*")
_FALLBACK_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "so", "of", "to",
    "in", "on", "at", "by", "for", "with", "from", "as", "is", "are", "was",
    "were", "be", "been", "being", "am", "do", "does", "did", "has", "have",
    "had", "this", "that", "these", "those", "it", "its", "he", "him", "his",
    "she", "her", "hers", "they", "them", "their", "we", "us", "our", "you",
    "your", "i", "me", "my", "mine", "not", "no", "yes", "just", "very",
    "really", "about", "into", "over", "under", "while", "when", "where",
    "what", "who", "how", "why", "all", "some", "any", "can", "could",
    "would", "should", "will", "may", "might", "must", "okay", "ok", "here",
    "there", "also", "maybe", "actually", "basically", "please", "sure",
    "sorry", "cannot", "cant", "can't", "unable", "help", "assist",
    "assistance", "image", "images", "tag", "tags", "danbooru", "sentence",
    "sentences", "output", "outputs", "only", "comma", "separated",
    "describe", "describes", "describing", "description", "action", "scene",
    "current", "character", "characters", "prompt", "prompts", "use", "using",
    "write", "writing", "following", "based", "shows", "show", "showing",
    "depicts", "depicting", "appears", "appearing", "contains", "containing",
    "wearing", "wears", "wear", "worn", "provide", "provided", "request",
    "usable", "following", "make", "makes", "made", "like", "get", "usually",
    "generally", "typically", "format", "expected", "include", "includes",
    "think", "thinking", "no_think",
}


def clean_danbooru_tags(raw: str) -> str:
    """Reduce completion text to lowercase comma-separated tags (max 25)."""
    text = raw.strip()
    if not text:
        return ""

    text = _THINK_BLOCK_RE.sub(" ", text)
    text = _THINK_TAG_RE.sub(" ", text)
    text = _SPECIAL_TOKEN_RE.sub(" ", text)

    if "..." in text:
        tail = text.rsplit("...", 1)[1]
        if tail.strip():
            text = tail

    text = _CODE_FENCE_RE.sub(" ", text).replace("```", " ")
    marker = _TAGS_MARKER_RE.search(text)
    if marker:
        text = text[marker.end() :]

    text = re.sub(r"[\n\r;|]+", ",", text)

    tags: list[str] = []
    seen: set[str] = set()
    for part in text.split(","):
        tag = _BULLET_RE.sub("", part.strip())
        tag = tag.strip(" \t`'\"*")
        tag = re.sub(r"\s+", " ", tag)
        tag = tag.strip(" .,;:!?")
        tag = _TAGS_MARKER_RE.sub("", tag).strip()
        tag = tag.casefold()

        while True:
            stripped = _LEADING_FILLER_RE.sub("", tag).strip()
            if stripped == tag:
                break
            tag = stripped

        if not tag or not any(char.isalnum() for char in tag):
            continue
        if len(tag) > MAX_TAG_CHARS or len(tag.split()) > MAX_TAG_WORDS:
            continue
        if tag in _FILLER_EXACT:
            continue
        if _FILLER_WORD_RE.search(tag) or _FILLER_PHRASE_RE.search(tag):
            continue
        if _PROSE_MARKERS_RE.search(tag):
            continue
        if not _VALID_TAG_RE.fullmatch(tag):
            continue
        if tag in {
            "assistant", "user", "tags", "prompt", "none", "null", "no need",
        }:
            continue
        if tag in seen:
            continue

        seen.add(tag)
        tags.append(tag)
        if len(tags) >= MAX_TAGS:
            break

    if tags:
        return ", ".join(tags)

    fallback_words: list[str] = []
    fallback_seen: set[str] = set()
    for match in _FALLBACK_WORD_RE.findall(text):
        word = match.casefold().strip("'_-")
        if len(word) < 2 or word.isdigit():
            continue
        if word in _FALLBACK_STOPWORDS or word in _FILLER_EXACT:
            continue
        if word in fallback_seen:
            continue
        fallback_seen.add(word)
        fallback_words.append(word)
        if len(fallback_words) >= MAX_TAGS:
            break

    if fallback_words:
        logger.info(
            "Extracted fallback tags from BooruNL prose: %s",
            ", ".join(fallback_words),
        )
    return ", ".join(fallback_words)


clean_tags = clean_danbooru_tags


def _response_detail(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if message:
                return str(message)[:300]
        for key in ("detail", "message"):
            value = data.get(key)
            if value:
                return str(value)[:300]
    text = " ".join(response.text.split())
    return text[:300] or "no response body"


def _extract_completion_text(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    content = data.get("content")
    if isinstance(content, str) and content.strip():
        return content
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            text = first.get("text")
            if isinstance(text, str) and text.strip():
                return text
    return ""


class BooruNLClient:
    """Reusable async client for the local BooruNL llama.cpp server."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        *,
        max_tokens: int = 128,
        temperature: float = 0.05,
        repeat_penalty: float = 1.3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (
            base_url
            or os.getenv("BOORUNL_BASE_URL")
            or os.getenv("TAGGER_BASE_URL")
            or DEFAULT_BASE_URL
        ).rstrip("/")
        self.timeout = timeout if timeout is not None else _env_float(
            "BOORUNL_TIMEOUT_SECONDS", 60.0
        )
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.repeat_penalty = repeat_penalty
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    @property
    def is_started(self) -> bool:
        return self._client is not None and not self._client.is_closed

    async def start(self) -> None:
        if self.is_started:
            return
        try:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                trust_env=False,
                timeout=httpx.Timeout(
                    self.timeout,
                    connect=min(10.0, self.timeout),
                ),
                headers={"Content-Type": "application/json"},
                transport=self._transport,
            )
        except Exception as exc:
            raise TaggerUnavailableError(
                f"Could not initialize the BooruNL HTTP client: {exc}"
            ) from exc

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "BooruNLClient":
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def _get_client(self) -> httpx.AsyncClient:
        if not self.is_started:
            await self.start()
        assert self._client is not None
        return self._client

    async def generate_tags(self, english_scene_text: str) -> str:
        """Tag an English visual scene through BooruNL raw completion."""
        scene = english_scene_text.strip()
        if not scene:
            raise TaggerResponseError("English scene text is empty.")

        payload: dict[str, Any] = {
            "prompt": BOORUNL_PROMPT_TEMPLATE.format(scene=scene),
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "repeat_penalty": self.repeat_penalty,
            "echo": False,
            "stop": ["\n", "###"],
        }
        client = await self._get_client()

        raw_text = ""
        endpoint = ""
        errors: list[str] = []
        for path in ("/completion", "/v1/completions"):
            try:
                response = await client.post(path, json=payload)
                response.raise_for_status()
            except httpx.TimeoutException as exc:
                raise TaggerTimeoutError(
                    f"BooruNL did not respond within {self.timeout:.0f} seconds."
                ) from exc
            except httpx.HTTPStatusError as exc:
                detail = _response_detail(exc.response)
                errors.append(f"{path} HTTP {exc.response.status_code}: {detail}")
                logger.warning(
                    "BooruNL endpoint %s failed with HTTP %s: %s",
                    path,
                    exc.response.status_code,
                    detail,
                )
                continue
            except httpx.RequestError as exc:
                raise TaggerUnavailableError(
                    f"BooruNL is not reachable at {self.base_url}. "
                    "Start it on port 5002 with launcher.py."
                ) from exc

            try:
                data = response.json()
            except ValueError:
                errors.append(f"{path} returned invalid JSON")
                logger.warning("BooruNL endpoint %s returned invalid JSON.", path)
                continue

            text = _extract_completion_text(data)
            if text.strip():
                raw_text = text
                endpoint = path
                break

            errors.append(f"{path} returned no completion text")
            logger.warning("BooruNL endpoint %s returned no text.", path)

        if not raw_text:
            raise TaggerResponseError(
                "BooruNL returned no completion text: " + "; ".join(errors)
            )

        logger.info("BooruNL raw output from %s: %r", endpoint, raw_text)
        tags = clean_danbooru_tags(raw_text)
        logger.info("BooruNL cleaned tags: %s", tags or "<empty>")
        if not tags:
            raise TaggerResponseError(
                "BooruNL returned text but no usable Danbooru tags."
            )
        return tags


TaggerClient = BooruNLClient
