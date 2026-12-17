"""Load, validate, and persist the desktop manager configuration."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

def app_root() -> Path:
    """Directory that owns config, tools, .venv, and the FastAPI sources.

    In a PyInstaller bundle ``__file__`` points inside the extracted runtime,
    while user-facing files live next to LocalRoleplayLauncher.exe.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


PROJECT_ROOT = app_root()
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"
HOST = "127.0.0.1"

ENGINE_ORDER = ("koboldcpp", "llama_server", "comfyui", "fastapi")
DEFAULT_PORTS = {
    "koboldcpp": 5001,
    "llama_server": 5002,
    "comfyui": 8188,
    "fastapi": 8000,
}
PATH_KEYS = (
    "koboldcpp_exe",
    "llama_exe",
    "comfyui_path",
    "rp_model",
    "boorunl_model",
)
GPU_BACKENDS = {"auto", "cuda", "vulkan", "cpu"}
BOOLEAN_KEYS = ("stop_engines_on_studio_close", "minimize_to_tray")


class ConfigError(RuntimeError):
    """Raised when the configuration file cannot be read or written."""


@dataclass(frozen=True)
class PortChange:
    engine: str
    old_port: int
    new_port: int


def _existing_path(*candidates: Path | str | None) -> str:
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path)
    return ""


def _detect_comfyui_path() -> str:
    candidates: list[Path | str | None] = [os.getenv("COMFYUI_PATH")]
    if os.name == "nt":
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            candidates.extend(
                [
                    Path(local_appdata)
                    / "Comfy-Desktop"
                    / "ComfyUI-Installs"
                    / "ComfyUI"
                    / "ComfyUI"
                    / "main.py",
                    Path(local_appdata)
                    / "Comfy-Desktop"
                    / "ComfyUI-Installs"
                    / "ComfyUI"
                    / "main.py",
                ]
            )
        candidates.extend(
            [
                Path.home() / "ComfyUI" / "main.py",
                Path("C:/ComfyUI/main.py"),
                Path("C:/ComfyUI_windows_portable/ComfyUI/main.py"),
            ]
        )
    else:
        candidates.extend(
            [
                Path.home() / "ComfyUI" / "main.py",
                Path.home() / "comfyui" / "main.py",
                Path("/opt/ComfyUI/main.py"),
            ]
        )
    return _existing_path(*candidates)


def _detect_koboldcpp_exe() -> str:
    found = _existing_path(
        PROJECT_ROOT / "tools" / "koboldcpp" / "koboldcpp.exe",
        PROJECT_ROOT / "tools" / "koboldcpp" / "koboldcpp-nocuda.exe",
        PROJECT_ROOT / "koboldcpp.exe",
        PROJECT_ROOT / "koboldcpp-nocuda.exe",
    )
    if found:
        return found
    return shutil.which("koboldcpp.exe") or "koboldcpp.exe"


def _detect_llama_exe() -> str:
    found = _existing_path(
        PROJECT_ROOT / "tools" / "llama" / "llama.exe",
        PROJECT_ROOT / "tools" / "llama" / "llama-server.exe",
        PROJECT_ROOT / "llama.exe",
    )
    if found:
        return found
    return shutil.which("llama.exe") or "llama.exe"


def _detect_model(filename: str) -> str:
    return _existing_path(PROJECT_ROOT / filename) or str(PROJECT_ROOT / filename)


def default_config() -> dict[str, Any]:
    """Return fresh defaults, auto-detecting local assets when possible."""
    return {
        "ui_language": "ru",
        "gpu_backend": "auto",
        "stop_engines_on_studio_close": False,
        "minimize_to_tray": True,
        "ports": deepcopy(DEFAULT_PORTS),
        "paths": {
            "koboldcpp_exe": _detect_koboldcpp_exe(),
            "llama_exe": _detect_llama_exe(),
            "comfyui_path": _detect_comfyui_path(),
            "rp_model": _detect_model(
                "huihui-ai.Huihui-Qwen3-4B-Instruct-2507-abliterated.Q5_K_M.gguf"
            ),
            "boorunl_model": _detect_model("BooruNL-0.8B-Q4_K_M.gguf"),
        },
    }


def sanitize_config(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Merge defaults, coerce types, and return non-fatal warnings."""
    defaults = default_config()
    warnings: list[str] = []

    language = str(raw.get("ui_language", defaults["ui_language"])).strip().casefold()
    if language not in {"ru", "en"}:
        warnings.append("ui_language must be 'ru' or 'en'; using default.")
        language = defaults["ui_language"]

    gpu_backend = str(
        raw.get("gpu_backend", defaults["gpu_backend"])
    ).strip().casefold()
    if gpu_backend not in GPU_BACKENDS:
        warnings.append(
            "gpu_backend must be auto, cuda, vulkan, or cpu; using auto."
        )
        gpu_backend = "auto"

    boolean_values: dict[str, bool] = {}
    for key in BOOLEAN_KEYS:
        value = raw.get(key, defaults[key])
        if not isinstance(value, bool):
            warnings.append(f"{key} must be true or false; using default.")
            value = defaults[key]
        boolean_values[key] = value

    raw_ports = raw.get("ports") if isinstance(raw.get("ports"), dict) else {}
    ports: dict[str, int] = {}
    for engine in ENGINE_ORDER:
        default_port = defaults["ports"][engine]
        value = raw_ports.get(engine, default_port)
        try:
            if isinstance(value, bool):
                raise ValueError
            port = int(value)
            if not 1 <= port <= 65_535:
                raise ValueError
        except (TypeError, ValueError):
            warnings.append(
                f"Invalid port for {engine}: {value!r}; using {default_port}."
            )
            port = default_port
        ports[engine] = port

    raw_paths = raw.get("paths") if isinstance(raw.get("paths"), dict) else {}
    paths: dict[str, str] = {}
    for key in PATH_KEYS:
        default_path = defaults["paths"][key]
        value = raw_paths.get(key, default_path)
        if isinstance(value, str):
            paths[key] = value.strip()
        else:
            warnings.append(f"Invalid path value for {key}; using default.")
            paths[key] = default_path

    return {
        "ui_language": language,
        "gpu_backend": gpu_backend,
        **boolean_values,
        "ports": ports,
        "paths": paths,
    }, warnings


def validate_config(config: dict[str, Any]) -> list[str]:
    """Return structural validation issues (empty means valid)."""
    issues: list[str] = []
    language = config.get("ui_language")
    if language not in {"ru", "en"}:
        issues.append("ui_language must be 'ru' or 'en'.")

    gpu_backend = config.get("gpu_backend")
    if gpu_backend not in GPU_BACKENDS:
        issues.append("gpu_backend must be auto, cuda, vulkan, or cpu.")

    for key in BOOLEAN_KEYS:
        if not isinstance(config.get(key), bool):
            issues.append(f"{key} must be true or false.")

    ports = config.get("ports")
    if not isinstance(ports, dict):
        issues.append("ports must be an object.")
    else:
        seen: dict[int, str] = {}
        for engine in ENGINE_ORDER:
            port = ports.get(engine)
            if (
                not isinstance(port, int)
                or isinstance(port, bool)
                or not 1 <= port <= 65_535
            ):
                issues.append(f"Invalid TCP port for {engine}: {port!r}.")
                continue
            if port in seen:
                issues.append(
                    f"Port {port} is used by both {seen[port]} and {engine}."
                )
            else:
                seen[port] = engine

    paths = config.get("paths")
    if not isinstance(paths, dict):
        issues.append("paths must be an object.")
    else:
        for key in PATH_KEYS:
            if not isinstance(paths.get(key), str):
                issues.append(f"Path for {key} must be a string.")
    return issues


def is_port_free(port: int, host: str = HOST) -> bool:
    """Use a socket bind test to check whether a TCP port is available."""
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65_535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def find_next_free_port(start: int, used: set[int] | None = None) -> int:
    """Find the next free TCP port after ``start`` (wrapping at 65535)."""
    reserved = set(used or set())
    start = int(start)
    for candidate in range(start + 1, 65_536):
        if candidate in reserved or not is_port_free(candidate):
            continue
        return candidate
    for candidate in range(1, start):
        if candidate in reserved or not is_port_free(candidate):
            continue
        return candidate
    raise ConfigError("No free TCP port could be found.")


class ConfigManager:
    """Holds config.json data and provides load/save/validate operations."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = (
            Path(path).expanduser().resolve()
            if path is not None
            else DEFAULT_CONFIG_PATH
        )
        self.data: dict[str, Any] = default_config()
        self.warnings: list[str] = []

    def load(self) -> dict[str, Any]:
        """Load and sanitize config; create a default file when missing."""
        self.warnings = []
        if not self.path.exists():
            self.data = default_config()
            self.save()
            return self.data

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"Could not read {self.path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError("config.json must contain a JSON object.")
        self.data, warnings = sanitize_config(raw)
        self.warnings = warnings
        return self.data

    def save(self) -> None:
        """Write config.json atomically."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_name(f"{self.path.name}.tmp")
            temporary.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, self.path)
        except OSError as exc:
            raise ConfigError(f"Could not save {self.path}: {exc}") from exc

    def validate(self) -> list[str]:
        return validate_config(self.data)

    def reconcile_ports(self) -> list[PortChange]:
        """Move busy or duplicate ports to the next free ports, in place."""
        ports = self.data.setdefault("ports", {})
        configured: dict[str, int] = {}
        for engine in ENGINE_ORDER:
            value = ports.get(engine, DEFAULT_PORTS[engine])
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not 1 <= value <= 65_535
            ):
                value = DEFAULT_PORTS[engine]
                ports[engine] = value
            configured[engine] = value

        used: set[int] = set()
        changes: list[PortChange] = []
        processed: set[str] = set()
        for engine in ENGINE_ORDER:
            old_port = configured[engine]
            chosen = old_port
            if chosen in used or not is_port_free(chosen):
                # Do not steal a port that another engine is configured to
                # use later in this same loop.
                reserved = set(used)
                for other in ENGINE_ORDER:
                    if other not in processed:
                        reserved.add(configured[other])
                chosen = find_next_free_port(chosen, reserved)
                changes.append(PortChange(engine, old_port, chosen))
                ports[engine] = chosen
            used.add(chosen)
            processed.add(engine)
        return changes
