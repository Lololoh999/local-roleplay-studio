"""Async client for ComfyUI's prompt/history API.

The workflow is a standard ComfyUI API-format JSON file. It is copied for every
request, the positive prompt node's ``text`` input is replaced, and the resulting
workflow is submitted to ``POST /prompt``.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://127.0.0.1:8188"
DEFAULT_WORKFLOW_PATH = (
    Path(__file__).resolve().parent / "workflows" / "default_workflow.json"
)
DEFAULT_PROMPT_NODE_ID = "6"
DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 512
DEFAULT_STEPS = 4
DEFAULT_RANDOM_SEED = True
SEED_MAX = 2_147_483_647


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


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %d", name, raw, default)
        return default
    if value < minimum:
        logger.warning(
            "Ignoring out-of-range %s=%r; using %d", name, raw, default
        )
        return default
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().casefold()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    logger.warning("Ignoring invalid %s=%r; using %s", name, raw, default)
    return default


class ComfyError(RuntimeError):
    code = "comfy_error"


class ComfyUnavailableError(ComfyError):
    code = "comfy_unavailable"


class ComfyTimeoutError(ComfyError):
    code = "comfy_timeout"


class ComfyAPIError(ComfyError):
    code = "comfy_api_error"

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ComfyWorkflowError(ComfyError):
    code = "comfy_workflow_error"


class ComfyExecutionError(ComfyError):
    code = "comfy_execution_error"


class ComfyResponseError(ComfyError):
    code = "comfy_bad_response"


def _response_detail(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("error", "detail", "message", "node_errors"):
            value = data.get(key)
            if value:
                return str(value)[:500]
    text = " ".join(response.text.split())
    return text[:500] or "no response body"


def _execution_error_detail(status: dict[str, Any]) -> str:
    messages = status.get("messages")
    if isinstance(messages, list):
        for item in reversed(messages):
            if (
                isinstance(item, (list, tuple))
                and len(item) >= 2
                and item[0] == "execution_error"
                and isinstance(item[1], dict)
            ):
                detail = item[1]
                node = detail.get("node_id", "?")
                message = detail.get("exception_message") or detail.get(
                    "exception_type", "unknown error"
                )
                return f"node {node}: {message}"
    return "ComfyUI reported an execution error."


def _is_local_absolute_or_uri(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    if text.casefold().startswith("file:"):
        return True
    normalized = text.replace("\\", "/")
    return (
        normalized.startswith("/")
        or normalized.startswith("//")
        or bool(re.match(r"^[A-Za-z]:/", normalized))
    )


def _local_basename(value: str) -> str:
    text = value.strip()
    if text.casefold().startswith("file:"):
        try:
            parsed = urlsplit(text)
        except ValueError:
            parsed = None
        text = unquote(parsed.path if parsed is not None else text)
    text = text.replace("\\", "/").rstrip("/")
    return text.rsplit("/", 1)[-1] if text else ""


def _relative_parts(value: str) -> list[str] | None:
    parts: list[str] = []
    for part in value.replace("\\", "/").split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            return None
        parts.append(part)
    return parts


def _normalize_image_reference(filename: str, subfolder: str = "") -> str | None:
    raw_name = str(filename or "").strip()
    if not raw_name:
        return None

    if raw_name.startswith("/images/"):
        parts = _relative_parts(unquote(raw_name[len("/images/") :]))
        return "/".join(parts) if parts else None

    if _is_local_absolute_or_uri(raw_name):
        name = _local_basename(raw_name)
        if not name:
            return None
        name_parts = [name]
    else:
        parts = _relative_parts(raw_name)
        if not parts:
            return None
        name_parts = parts

    raw_subfolder = str(subfolder or "").strip()
    subfolder_parts: list[str] = []
    if raw_subfolder and not _is_local_absolute_or_uri(raw_subfolder):
        parts = _relative_parts(raw_subfolder)
        if parts is None:
            return None
        subfolder_parts = parts

    return "/".join([*subfolder_parts, *name_parts])


def image_web_url(filename: str, subfolder: str = "") -> str | None:
    """Return a safe web URL under /images for a ComfyUI image reference."""
    reference = _normalize_image_reference(filename, subfolder)
    if not reference:
        return None
    return "/images/" + quote(reference, safe="/")


def _find_output_image(outputs: Any) -> str | None:
    """Find an output image and return its /images/... web URL."""
    if not isinstance(outputs, dict):
        return None
    for node_output in outputs.values():
        if not isinstance(node_output, dict):
            continue
        images = node_output.get("images")
        if not isinstance(images, list):
            continue
        for image in images:
            if not isinstance(image, dict):
                continue
            if image.get("type", "output") != "output":
                continue
            filename = str(image.get("filename", "")).strip()
            if not filename:
                continue
            subfolder = str(image.get("subfolder", "")).strip()
            web_url = image_web_url(filename, subfolder)
            if not web_url:
                continue
            return web_url
    return None


class ComfyClient:
    """Submit a saved workflow and wait for its output image."""

    def __init__(
        self,
        base_url: str | None = None,
        workflow_path: str | Path | None = None,
        prompt_node_id: str | None = None,
        *,
        timeout: float | None = None,
        poll_interval: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (
            base_url or os.getenv("COMFY_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        configured_workflow = (
            workflow_path
            or os.getenv("COMFY_WORKFLOW_PATH")
            or str(DEFAULT_WORKFLOW_PATH)
        )
        self.workflow_path = Path(configured_workflow).expanduser()
        self.prompt_node_id = str(
            prompt_node_id
            or os.getenv("COMFY_PROMPT_NODE_ID", DEFAULT_PROMPT_NODE_ID)
        )
        self.timeout = timeout if timeout is not None else _env_float(
            "COMFY_TIMEOUT_SECONDS", 300.0
        )
        self.poll_interval = (
            poll_interval
            if poll_interval is not None
            else _env_float("COMFY_POLL_INTERVAL_SECONDS", 1.0)
        )
        self.http_timeout = _env_float("COMFY_HTTP_TIMEOUT_SECONDS", 30.0)
        self.width = _env_int("COMFY_WIDTH", DEFAULT_WIDTH, minimum=64)
        self.height = _env_int("COMFY_HEIGHT", DEFAULT_HEIGHT, minimum=64)
        self.steps = _env_int("COMFY_STEPS", DEFAULT_STEPS, minimum=1)
        self.random_seed = _env_bool(
            "COMFY_RANDOM_SEED", DEFAULT_RANDOM_SEED
        )
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._workflow: dict[str, Any] | None = None
        self.client_id = uuid.uuid4().hex

    @property
    def is_started(self) -> bool:
        return self._client is not None and self._workflow is not None

    def _load_workflow(self) -> dict[str, Any]:
        try:
            raw = self.workflow_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ComfyWorkflowError(
                f"Could not read workflow {self.workflow_path}: {exc}"
            ) from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ComfyWorkflowError(
                f"Workflow {self.workflow_path} is not valid JSON: {exc}"
            ) from exc

        # Support both a raw API workflow and an exported {"prompt": {...}} file.
        if (
            isinstance(data, dict)
            and isinstance(data.get("prompt"), dict)
            and "class_type" not in data
        ):
            data = data["prompt"]
        if not isinstance(data, dict) or not data:
            raise ComfyWorkflowError("Workflow must be a non-empty JSON object.")

        node = data.get(self.prompt_node_id)
        if not isinstance(node, dict):
            raise ComfyWorkflowError(
                f"Positive prompt node {self.prompt_node_id!r} was not found in "
                f"{self.workflow_path}."
            )
        inputs = node.get("inputs")
        if not isinstance(inputs, dict) or "text" not in inputs:
            raise ComfyWorkflowError(
                f"Node {self.prompt_node_id!r} has no inputs.text field to replace."
            )

        return data

    async def start(self) -> None:
        if self.is_started:
            return
        workflow = self._load_workflow()
        try:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                trust_env=False,
                timeout=httpx.Timeout(
                    self.http_timeout,
                    connect=min(10.0, self.http_timeout),
                ),
                headers={"Content-Type": "application/json"},
                transport=self._transport,
            )
        except Exception as exc:
            raise ComfyUnavailableError(
                f"Could not initialize the ComfyUI HTTP client: {exc}"
            ) from exc
        self._workflow = workflow

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._workflow = None

    async def __aenter__(self) -> "ComfyClient":
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def _get_client(self) -> httpx.AsyncClient:
        if not self.is_started:
            await self.start()
        assert self._client is not None
        return self._client

    def _apply_generation_settings(self, workflow: dict[str, Any]) -> None:
        """Apply configurable dimensions, steps, and seed to matching nodes."""
        seed = random.randint(0, SEED_MAX) if self.random_seed else None
        for node in workflow.values():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            class_type = node.get("class_type")
            if class_type == "EmptyLatentImage":
                if "width" in inputs:
                    inputs["width"] = self.width
                if "height" in inputs:
                    inputs["height"] = self.height
            elif class_type == "KSampler":
                if "steps" in inputs:
                    inputs["steps"] = self.steps
                if seed is not None and "seed" in inputs:
                    inputs["seed"] = seed

    def _prepare_workflow(self, prompt: str) -> dict[str, Any]:
        assert self._workflow is not None
        workflow = copy.deepcopy(self._workflow)
        workflow[self.prompt_node_id]["inputs"]["text"] = prompt
        self._apply_generation_settings(workflow)
        return workflow

    async def generate_image(self, prompt: str) -> str:
        """Generate an image and return its /images/... web URL."""
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")

        client = await self._get_client()
        assert self._workflow is not None
        workflow = self._prepare_workflow(prompt)

        try:
            response = await client.post(
                "/prompt",
                json={"prompt": workflow, "client_id": self.client_id},
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ComfyTimeoutError("ComfyUI did not accept the prompt in time.") from exc
        except httpx.HTTPStatusError as exc:
            raise ComfyAPIError(
                f"ComfyUI rejected the workflow with HTTP "
                f"{exc.response.status_code}: {_response_detail(exc.response)}",
                status_code=exc.response.status_code,
            ) from exc
        except httpx.RequestError as exc:
            raise ComfyUnavailableError(
                f"ComfyUI is not reachable at {self.base_url}. "
                "Start ComfyUI on port 8188."
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise ComfyResponseError(
                "ComfyUI returned an invalid response to /prompt."
            ) from exc
        prompt_id = data.get("prompt_id") if isinstance(data, dict) else None
        if not prompt_id:
            raise ComfyResponseError("ComfyUI did not return a prompt_id.")

        return await self._wait_for_image(client, str(prompt_id))

    async def _wait_for_image(
        self, client: httpx.AsyncClient, prompt_id: str
    ) -> str:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            try:
                response = await client.get(f"/history/{prompt_id}")
                response.raise_for_status()
            except httpx.TimeoutException as exc:
                raise ComfyTimeoutError(
                    f"Timed out polling ComfyUI history for {prompt_id}."
                ) from exc
            except httpx.HTTPStatusError as exc:
                raise ComfyAPIError(
                    f"ComfyUI history request failed with HTTP "
                    f"{exc.response.status_code}: {_response_detail(exc.response)}",
                    status_code=exc.response.status_code,
                ) from exc
            except httpx.RequestError as exc:
                raise ComfyUnavailableError(
                    f"Lost connection to ComfyUI at {self.base_url}."
                ) from exc

            try:
                data = response.json()
            except ValueError as exc:
                raise ComfyResponseError(
                    "ComfyUI returned invalid JSON from its history endpoint."
                ) from exc

            entry = data.get(prompt_id) if isinstance(data, dict) else None
            if isinstance(entry, dict):
                status = entry.get("status")
                if isinstance(status, dict) and status.get("status_str") == "error":
                    raise ComfyExecutionError(_execution_error_detail(status))

                image = _find_output_image(entry.get("outputs"))
                if image:
                    return image

                if isinstance(status, dict) and status.get("completed"):
                    raise ComfyResponseError(
                        f"ComfyUI completed prompt {prompt_id} without an output image."
                    )

            await asyncio.sleep(self.poll_interval)

        raise ComfyTimeoutError(
            f"ComfyUI did not finish prompt {prompt_id} within "
            f"{self.timeout:.0f} seconds."
        )
