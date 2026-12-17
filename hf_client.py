"""Small synchronous wrapper around Hugging Face Hub model discovery/download.

The desktop app calls these methods from worker threads, so this module keeps
the Hugging Face calls simple and reports progress through callbacks.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from huggingface_hub import HfApi, hf_hub_download
from tqdm.auto import tqdm


class HFClientError(RuntimeError):
    """User-facing Hugging Face error."""


@dataclass(frozen=True)
class ModelSearchResult:
    repo_id: str
    downloads: int
    likes: int
    parameter_count: int | None
    tags: tuple[str, ...]


@dataclass(frozen=True)
class RepoGGUFFile:
    filename: str
    quantization: str


_PARAMETER_RANGE_RE = re.compile(
    r"^(?:(?:min|max):\d+(?:\.\d+)?[KMBT]?)"
    r"(?:,(?:(?:min|max):\d+(?:\.\d+)?[KMBT]?))*$",
    re.IGNORECASE,
)
_QUANTIZATION_RE = re.compile(
    r"(?i)(IQ\d+_[A-Z0-9_]+|Q\d+_K(?:_[A-Z0-9]+)?|Q\d+_\d+|"
    r"Q\d+|FP16|FP32|BF16|F16|F32)"
)


def format_parameter_count(count: int | None) -> str:
    """Return a compact human-readable parameter count."""
    if not count:
        return "?"
    value = float(count)
    for suffix in ("T", "B", "M", "K"):
        threshold = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}[suffix]
        if value >= threshold:
            return f"{value / threshold:.1f}{suffix}".rstrip("0").rstrip(".")
    return str(count)


def extract_quantization(filename: str) -> str:
    """Extract a likely quantization label from a GGUF filename."""
    name = Path(filename).name
    matches = _QUANTIZATION_RE.findall(name)
    return matches[-1].upper() if matches else ""


def _parameter_count(model: object) -> int | None:
    for attribute in ("gguf", "safetensors"):
        payload = getattr(model, attribute, None)
        if isinstance(payload, dict):
            total = payload.get("total")
            if isinstance(total, int):
                return total
        total = getattr(payload, "total", None)
        if isinstance(total, int):
            return total
    return None


class HFClient:
    """Hugging Face search and GGUF download helper."""

    def __init__(self, api: HfApi | None = None) -> None:
        self.api = api or HfApi()

    @staticmethod
    def _clean_parameter_range(value: str) -> str | None:
        text = "".join(str(value or "").split())
        if not text or text.casefold() == "any":
            return None
        if not _PARAMETER_RANGE_RE.fullmatch(text):
            raise HFClientError(
                "Parameter range must look like 'min:0,max:8B' or 'min:4B,max:12B'."
            )
        return text

    def search_models(
        self,
        query: str = "",
        parameter_range: str = "",
        language: str = "any",
        sort: str = "downloads",
        limit: int = 50,
    ) -> list[ModelSearchResult]:
        """Search GGUF repositories using the Hub model-list API."""
        query = str(query or "").strip()
        parameter_filter = self._clean_parameter_range(parameter_range)
        language_tag = str(language or "any").strip().casefold()
        if language_tag in {"", "any"}:
            language_tag = ""
        if sort not in {"downloads", "likes"}:
            raise HFClientError(f"Unsupported sort option: {sort!r}.")
        limit = max(1, min(int(limit), 100))

        filters = ["gguf"]
        if language_tag:
            # HfApi.list_models filters languages through Hub tags in the
            # current client API (there is no separate language keyword).
            filters.append(language_tag)

        try:
            models = list(
                self.api.list_models(
                    search=query or None,
                    filter=filters,
                    num_parameters=parameter_filter,
                    sort=sort,
                    limit=limit,
                    expand=["gguf", "safetensors", "tags", "downloads", "likes"],
                )
            )
        except Exception as exc:
            raise HFClientError(f"Hugging Face search failed: {exc}") from exc

        results: list[ModelSearchResult] = []
        for model in models:
            results.append(
                ModelSearchResult(
                    repo_id=str(getattr(model, "id", "")),
                    downloads=int(getattr(model, "downloads", 0) or 0),
                    likes=int(getattr(model, "likes", 0) or 0),
                    parameter_count=_parameter_count(model),
                    tags=tuple(
                        str(tag) for tag in (getattr(model, "tags", None) or ())
                    ),
                )
            )
        return results

    def list_gguf_files(self, repo_id: str) -> list[RepoGGUFFile]:
        """List only .gguf files in a model repository."""
        try:
            files = self.api.list_repo_files(repo_id)
        except Exception as exc:
            raise HFClientError(f"Could not list repository files: {exc}") from exc

        gguf_files = [
            RepoGGUFFile(
                filename=str(filename),
                quantization=extract_quantization(str(filename)),
            )
            for filename in files
            if str(filename).lower().endswith(".gguf")
        ]
        gguf_files.sort(key=lambda item: item.filename.casefold())
        return gguf_files

    @staticmethod
    def _make_progress_tqdm(
        callback: Callable[[int, int | None], None] | None,
    ) -> type[tqdm]:
        """Create a silent tqdm class that reports byte progress."""

        class DownloadTqdm(tqdm):
            def __init__(self, *args: object, **kwargs: object) -> None:
                # Hugging Face may pass disable=True; we still want progress
                # events in our own GUI instead of console output.
                kwargs["disable"] = False
                super().__init__(*args, **kwargs)
                self._last_report = 0.0

            def display(self, msg: str | None = None, pos: int | None = None) -> None:
                return

            def _report(self, final: bool = False) -> None:
                if callback is None:
                    return
                total = int(self.total) if self.total else None
                now = time.monotonic()
                if final or now - self._last_report >= 0.1 or (
                    total and int(self.n) >= total
                ):
                    self._last_report = now
                    try:
                        callback(int(self.n), total)
                    except Exception:
                        pass

            def update(self, n: int = 1) -> bool | None:
                result = super().update(n)
                self._report()
                return result

            def close(self) -> None:
                self._report(final=True)
                super().close()

        return DownloadTqdm

    def download_file(
        self,
        repo_id: str,
        filename: str,
        target_dir: str | Path,
        progress_callback: Callable[[int, int | None], None] | None = None,
    ) -> Path:
        """Download one repository file into target_dir and return its path."""
        target = Path(target_dir).expanduser().resolve()
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HFClientError(f"Could not create download folder: {exc}") from exc

        progress_class = self._make_progress_tqdm(progress_callback)
        try:
            downloaded = hf_hub_download(
                repo_id=repo_id,
                filename=filename,
                local_dir=str(target),
                tqdm_class=progress_class,
            )
        except Exception as exc:
            raise HFClientError(f"Download failed: {exc}") from exc
        return Path(downloaded)
