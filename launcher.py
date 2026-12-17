"""One-command launcher for Local Roleplay Studio.

The launcher starts two local services in hidden console windows:

* BooruNL 0.8B tagger (llama.cpp server, port 5002)
  ``llama.exe serve -m ...BooruNL-0.8B-Q4_K_M.gguf -c 2048 -ngl ${BOORUNL_NGL} --port 5002 --reasoning-budget 0``
* The FastAPI application (port 8000)

KoboldCpp (RP model, port 5001) and ComfyUI (port 8188) are external services;
the launcher detects them and prints hints instead of guessing their paths.
Output from services started here is written to ``logs/boorunl.log`` and
``logs/app.log`` because their console windows stay hidden.

Environment overrides:
  LLAMA_EXE                   path/name of the llama.cpp executable (default: llama.exe)
  BOORUNL_MODEL               path to BooruNL-0.8B-Q4_K_M.gguf
  BOORUNL_PORT                default 5002
  BOORUNL_CONTEXT             default 2048
  BOORUNL_REASONING_BUDGET    default 0
  BOORUNL_NGL                 GPU layers for llama.cpp (`0` = CPU, default)
  LRS_HOST / LRS_PORT         FastAPI bind address (default 127.0.0.1:8000)
  KOBOLD_PORT / COMFY_PORT    ports checked for hints (default 5001 / 8188)
  LAUNCHER_STARTUP_TIMEOUT    seconds to wait for each service (default 120)

Usage:
  python launcher.py
  python launcher.py --no-browser
  python launcher.py --no-boorunl      # use an existing server on 5002
  python launcher.py --no-app          # start only the BooruNL server
  python launcher.py --print-config
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

PROJECT_ROOT = Path(__file__).resolve().parent
LOG_DIR = PROJECT_ROOT / "logs"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        print(f"[launcher] Ignoring invalid {name}={raw!r}; using {default}.")
        return default
    if value < minimum:
        print(f"[launcher] Ignoring out-of-range {name}={raw!r}; using {default}.")
        return default
    return value


def _env_ngl(name: str, default: str = "0") -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip()
    if value.casefold() in {"auto", "all"} or value.isdigit():
        return value
    print(
        f"[launcher] Ignoring invalid {name}={raw!r}; using {default}. "
        "Use a non-negative layer count, 'auto', or 'all'."
    )
    return default


APP_HOST = os.getenv("LRS_HOST", "127.0.0.1")
APP_PORT = _env_int("LRS_PORT", 8000, minimum=1)
APP_URL = f"http://{'127.0.0.1' if APP_HOST in {'0.0.0.0', '::'} else APP_HOST}:{APP_PORT}"

BOORUNL_PORT = _env_int("BOORUNL_PORT", 5002, minimum=1)
BOORUNL_CONTEXT = _env_int("BOORUNL_CONTEXT", 2048, minimum=256)
BOORUNL_REASONING_BUDGET = _env_int("BOORUNL_REASONING_BUDGET", 0, minimum=0)
BOORUNL_NGL = _env_ngl("BOORUNL_NGL", "0")
BOORUNL_MODEL = Path(
    os.getenv(
        "BOORUNL_MODEL",
        str(PROJECT_ROOT / "BooruNL-0.8B-Q4_K_M.gguf"),
    )
).expanduser()
LLAMA_EXE = os.getenv("LLAMA_EXE", "llama.exe")
BOORUNL_BASE_URL = f"http://127.0.0.1:{BOORUNL_PORT}"
BOORUNL_HEALTH_URL = f"{BOORUNL_BASE_URL}/health"

KOBOLD_PORT = _env_int("KOBOLD_PORT", 5001, minimum=1)
COMFY_PORT = _env_int("COMFY_PORT", 8188, minimum=1)
STARTUP_TIMEOUT = _env_int("LAUNCHER_STARTUP_TIMEOUT", 120, minimum=5)


class LauncherError(RuntimeError):
    pass


@dataclass
class ManagedProcess:
    label: str
    process: subprocess.Popen[bytes]
    log_handle: TextIO
    log_path: Path


def _resolve_llama() -> str:
    candidate = Path(LLAMA_EXE).expanduser()
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(LLAMA_EXE)
    if found:
        return found
    raise LauncherError(
        f"Could not find {LLAMA_EXE!r}. Put llama.exe on PATH or set LLAMA_EXE."
    )


def _port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ready(url: str, timeout: float = 1.5) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as response:
            return 200 <= response.status < 300
    except Exception:
        return False


def _wait_ready(label: str, url: str, process: ManagedProcess | None) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if _http_ready(url):
            return
        if process is not None and process.process.poll() is not None:
            raise LauncherError(
                f"{label} exited before becoming ready (code {process.process.returncode}). "
                f"See {process.log_path}."
            )
        time.sleep(0.5)
    raise LauncherError(f"{label} did not become ready at {url} within {STARTUP_TIMEOUT}s.")


def _command_line(command: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(command)
    return shlex.join(command)


def _start_process(
    label: str,
    command: list[str],
    log_name: str,
    env: dict[str, str] | None = None,
) -> ManagedProcess:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / log_name
    log_handle = log_path.open("w", encoding="utf-8", errors="replace")
    print(f"[launcher] Starting {label}:")
    print(f"  {_command_line(command)}")
    try:
        process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            env=env,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        log_handle.close()
        raise
    print(f"[launcher] {label} PID {process.pid}; log: {log_path}")
    return ManagedProcess(label, process, log_handle, log_path)


def _stop_process(managed: ManagedProcess) -> None:
    process = managed.process
    if process.poll() is None:
        try:
            process.terminate()
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        except OSError:
            pass
    try:
        managed.log_handle.close()
    except OSError:
        pass


def _stop_all(processes: list[ManagedProcess]) -> None:
    for managed in reversed(processes):
        _stop_process(managed)


def _tail(path: Path, lines: int = 12) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "(log unavailable)"
    return "\n".join(content[-lines:]) or "(log is empty)"


def _print_external_hints() -> None:
    print()
    if _port_open("127.0.0.1", KOBOLD_PORT):
        print(f"[launcher] KoboldCpp detected on port {KOBOLD_PORT}.")
    else:
        print(
            f"[launcher] WARNING: KoboldCpp is not listening on port {KOBOLD_PORT}. "
            "Start the Russian RP 4B model there before chatting."
        )
    if _port_open("127.0.0.1", COMFY_PORT):
        print(f"[launcher] ComfyUI detected on port {COMFY_PORT}.")
    else:
        print(
            f"[launcher] WARNING: ComfyUI is not listening on port {COMFY_PORT}. "
            "Start ComfyUI before requesting scene images."
        )
    print("[launcher] BooruNL is the tagger; the tagger runs English prose -> Danbooru tags.")
    print("[launcher] RP chat remains Russian and continues to use KoboldCpp on port 5001.")


def _print_config() -> None:
    model = BOORUNL_MODEL
    llama = _resolve_llama()
    command = [
        llama,
        "serve",
        "-m",
        str(model),
        "-c",
        str(BOORUNL_CONTEXT),
        "-ngl",
        BOORUNL_NGL,
        "--port",
        str(BOORUNL_PORT),
        "--reasoning-budget",
        str(BOORUNL_REASONING_BUDGET),
    ]
    print(f"BooruNL model      : {model} (exists={model.is_file()})")
    print(f"BooruNL health     : {BOORUNL_HEALTH_URL}")
    print(f"BooruNL command    : {_command_line(command)}")
    print(f"FastAPI            : {APP_URL}")
    print(f"KoboldCpp hint     : 127.0.0.1:{KOBOLD_PORT}")
    print(f"ComfyUI hint       : 127.0.0.1:{COMFY_PORT}")
    print(f"Logs               : {LOG_DIR}")
    print(f"Hidden console flag: {CREATE_NO_WINDOW} (CREATE_NO_WINDOW)")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Start BooruNL (5002) and Local Roleplay Studio (8000).",
        epilog=(
            "KoboldCpp (5001) and ComfyUI (8188) are detected but not started. "
            "Set env vars LLAMA_EXE, BOORUNL_MODEL, BOORUNL_PORT, LRS_PORT, etc. to override defaults."
        ),
    )
    parser.add_argument("--no-browser", action="store_true", help="Do not open the UI in a browser.")
    parser.add_argument("--no-boorunl", action="store_true", help="Reuse an existing BooruNL server.")
    parser.add_argument("--no-app", action="store_true", help="Start only BooruNL, not FastAPI.")
    parser.add_argument("--print-config", action="store_true", help="Print resolved commands and exit.")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if args.print_config:
        try:
            _print_config()
        except LauncherError as exc:
            print(f"[launcher] ERROR: {exc}")
            return 1
        return 0

    managed: list[ManagedProcess] = []
    try:
        if not args.no_boorunl:
            if _port_open("127.0.0.1", BOORUNL_PORT):
                print(
                    f"[launcher] Port {BOORUNL_PORT} is already in use; "
                    "reusing the existing BooruNL server."
                )
                if not _http_ready(BOORUNL_HEALTH_URL):
                    print(
                        f"[launcher] WARNING: {BOORUNL_HEALTH_URL} is not healthy yet. "
                        "The app will fall back to its base prompt if the tagger is unavailable."
                    )
            else:
                if not BOORUNL_MODEL.is_file():
                    raise LauncherError(
                        f"BooruNL model not found: {BOORUNL_MODEL}. "
                        "Set BOORUNL_MODEL or place BooruNL-0.8B-Q4_K_M.gguf in the project folder."
                    )
                llama = _resolve_llama()
                command = [
                    llama,
                    "serve",
                    "-m",
                    str(BOORUNL_MODEL),
                    "-c",
                    str(BOORUNL_CONTEXT),
                    "-ngl",
                    BOORUNL_NGL,
                    "--port",
                    str(BOORUNL_PORT),
                    "--reasoning-budget",
                    str(BOORUNL_REASONING_BUDGET),
                ]
                managed.append(
                    _start_process("BooruNL", command, "boorunl.log", env=os.environ.copy())
                )
                try:
                    _wait_ready("BooruNL", BOORUNL_HEALTH_URL, managed[-1])
                except LauncherError:
                    print(f"[launcher] BooruNL log tail:\n{_tail(managed[-1].log_path)}")
                    raise
                print(f"[launcher] BooruNL ready at {BOORUNL_BASE_URL}.")

        app_started = False
        if not args.no_app:
            if _port_open("127.0.0.1", APP_PORT):
                print(
                    f"[launcher] Port {APP_PORT} is already in use; reusing the existing app."
                )
            else:
                env = os.environ.copy()
                env["LRS_HOST"] = APP_HOST
                env["LRS_PORT"] = str(APP_PORT)
                env["BOORUNL_BASE_URL"] = BOORUNL_BASE_URL
                env["PYTHONUNBUFFERED"] = "1"
                app_command = [sys.executable, str(PROJECT_ROOT / "main.py")]
                managed.append(
                    _start_process("FastAPI", app_command, "app.log", env=env)
                )
                app_started = True
                try:
                    _wait_ready("FastAPI", f"{APP_URL}/health", managed[-1])
                except LauncherError:
                    print(f"[launcher] App log tail:\n{_tail(managed[-1].log_path)}")
                    raise
                print(f"[launcher] App ready at {APP_URL}.")

            if not args.no_browser:
                webbrowser.open(APP_URL)

        _print_external_hints()
        print()
        print(f"[launcher] Open the UI: {APP_URL}")
        print(f"[launcher] BooruNL endpoint: {BOORUNL_BASE_URL}/completion")
        print(f"[launcher] Logs: {LOG_DIR / 'boorunl.log'} and {LOG_DIR / 'app.log'}")
        if not managed:
            print("[launcher] All requested services were already running; nothing to supervise.")
            return 0
        print("[launcher] Press Ctrl+C to stop services started by this launcher.")

        while True:
            time.sleep(1)
            for item in list(managed):
                code = item.process.poll()
                if code is not None:
                    print(f"[launcher] {item.label} exited with code {code}. See {item.log_path}.")
                    print(f"[launcher] {item.label} log tail:\n{_tail(item.log_path)}")
                    if item.label == "BooruNL" and app_started:
                        print(
                            "[launcher] The app is still running and will use its "
                            "fallback image prompt when tagging fails."
                        )
                        _stop_process(item)
                        managed.remove(item)
                        if managed:
                            continue
                    return 1
    except KeyboardInterrupt:
        print("\n[launcher] Stopping services started by this launcher...")
        return 0
    except LauncherError as exc:
        print(f"[launcher] ERROR: {exc}")
        return 1
    finally:
        _stop_all(managed)


if __name__ == "__main__":
    raise SystemExit(main())
