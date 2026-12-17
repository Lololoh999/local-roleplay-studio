"""Start and stop local inference engines on configured ports."""

from __future__ import annotations

import os
import queue
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from config_manager import (
    ENGINE_ORDER,
    PROJECT_ROOT,
    ConfigError,
    find_next_free_port,
    is_port_free,
)

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class EngineError(RuntimeError):
    """An engine launch/stop error with a UI-friendly code and suggestion."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        suggestion: int | None = None,
        port: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.suggestion = suggestion
        self.port = port


class EngineLauncher:
    """Manage four local processes using ports supplied by the config."""

    def __init__(
        self,
        config_provider: Callable[[], dict[str, Any]],
        project_root: str | Path | None = None,
    ) -> None:
        self._config_provider = config_provider
        self.project_root = (
            Path(project_root).resolve() if project_root else PROJECT_ROOT
        )
        self._processes: dict[str, subprocess.Popen[str]] = {}
        self._engine_temp_dirs: dict[str, Path] = {}
        self._log_queue: queue.Queue[str] = queue.Queue()

    @property
    def log_queue(self) -> queue.Queue[str]:
        return self._log_queue

    def _config(self) -> dict[str, Any]:
        return self._config_provider()

    def _log(self, message: str) -> None:
        self._log_queue.put(message)

    def is_running(self, engine: str) -> bool:
        process = self._processes.get(engine)
        return process is not None and process.poll() is None

    def running_engines(self) -> list[str]:
        return [engine for engine in ENGINE_ORDER if self.is_running(engine)]

    def _resolve_path(self, value: str, label: str) -> Path:
        text = str(value or "").strip()
        if not text:
            raise EngineError("missing_path", f"{label} is not configured.")
        path = Path(os.path.expandvars(os.path.expanduser(text)))
        if not path.is_absolute():
            path = self.project_root / path
        path = path.resolve()
        if not path.is_file():
            raise EngineError("missing_path", f"{label} not found: {path}")
        return path

    def _resolve_executable(self, value: str, label: str) -> Path:
        text = str(value or "").strip()
        if not text:
            raise EngineError("missing_path", f"{label} is not configured.")
        path = Path(os.path.expandvars(os.path.expanduser(text)))
        if not path.is_absolute():
            candidate = self.project_root / path
            if candidate.is_file():
                return candidate.resolve()
        elif path.is_file():
            return path.resolve()
        found = shutil.which(text)
        if found:
            return Path(found).resolve()
        raise EngineError("missing_path", f"{label} not found: {text}")

    @staticmethod
    def _python_has_fastapi(python: Path) -> bool:
        if not python.is_file():
            return False
        try:
            result = subprocess.run(
                [str(python), "-c", "import fastapi, uvicorn"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def _project_python(self) -> Path | None:
        candidates = [
            self.project_root / ".venv" / "Scripts" / "python.exe",
            self.project_root / ".venv" / "bin" / "python",
        ]
        if not getattr(sys, "frozen", False):
            # In a packaged launcher sys.executable is LocalRoleplayLauncher.exe,
            # not a Python interpreter.
            candidates.append(Path(sys.executable))
        for name in ("python.exe", "python"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
        for candidate in candidates:
            if self._python_has_fastapi(candidate):
                return candidate
        return None

    def _comfy_python(self, comfy_path: Path) -> Path:
        candidates = [
            comfy_path.parent / ".venv" / "Scripts" / "python.exe",
            comfy_path.parent / ".venv" / "bin" / "python",
            comfy_path.parent / "python_embeded" / "python.exe",
            comfy_path.parent.parent / "python_embeded" / "python.exe",
            comfy_path.parent.parent / ".venv" / "Scripts" / "python.exe",
            comfy_path.parent.parent / ".venv" / "bin" / "python",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        if not getattr(sys, "frozen", False):
            current = Path(sys.executable)
            if current.is_file():
                return current
        found = shutil.which("python.exe") or shutil.which("python")
        if found:
            return Path(found)
        raise EngineError(
            "missing_path",
            "No Python interpreter is available to run ComfyUI.",
        )

    def _sanitize_comfy_environment(self, env: dict[str, str]) -> None:
        """Keep the project's own comfy_api.py out of ComfyUI's import path."""
        raw_path = env.get("PYTHONPATH", "")
        if not raw_path:
            return
        project_root = str(self.project_root.resolve()).casefold()
        kept: list[str] = []
        for entry in raw_path.split(os.pathsep):
            if not entry:
                continue
            try:
                resolved = str(Path(entry).expanduser().resolve()).casefold()
            except OSError:
                resolved = entry.casefold()
            if resolved != project_root:
                kept.append(entry)
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            env.pop("PYTHONPATH", None)

    @staticmethod
    def _kobold_runtime_flags(config: dict[str, Any]) -> list[str]:
        """Choose CPU/GPU placement and thread flags matching hardware limits."""
        flags: list[str] = ["--contextsize", "4096"]
        try:
            import psutil

            physical_cores = psutil.cpu_count(logical=False) or 4
        except Exception:
            physical_cores = (os.cpu_count() or 4) // 2 or 4
        threads = max(1, min(physical_cores - 1 if physical_cores > 1 else 1, 8))
        flags.extend(["--threads", str(threads)])

        gpu_backend = str(config.get("gpu_backend", "auto")).strip().casefold()
        if gpu_backend == "cpu":
            return [*flags, "--usecpu", "--gpulayers", "0"]
        if gpu_backend == "vulkan":
            return [*flags, "--usevulkan", "--gpulayers", "999"]
        if gpu_backend == "cuda":
            return [*flags, "--gpulayers", "999"]

        try:
            from hardware import detect_hardware

            llm = detect_hardware().recommendation.llm
            if llm.device == "cpu":
                return [*flags, "--usecpu", "--gpulayers", "0"]
            if llm.backend == "vulkan":
                return [*flags, "--usevulkan", "--gpulayers", "999"]
            return [*flags, "--gpulayers", "999"]
        except Exception:
            return [*flags, "--usecpu", "--gpulayers", "0"]

    def _port_for(self, engine: str) -> int:
        ports = self._config().get("ports", {})
        try:
            return int(ports[engine])
        except (KeyError, TypeError, ValueError) as exc:
            raise EngineError(
                "invalid_port", f"Invalid port configuration for {engine}."
            ) from exc

    def _cleanup_engine_temp(self, engine: str) -> None:
        temp_dir = self._engine_temp_dirs.pop(engine, None)
        if temp_dir is None:
            return
        # Windows can keep extracted DLLs mapped for a short time after a
        # forced stop; retry so the per-engine temp directory does not leak.
        for _ in range(10):
            shutil.rmtree(temp_dir, ignore_errors=True)
            if not temp_dir.exists():
                return
            time.sleep(0.2)

    def build_command(
        self, engine: str
    ) -> tuple[list[str], dict[str, str], Path]:
        """Build the command, environment, and working directory for an engine."""
        config = self._config()
        ports = config.get("ports", {})
        paths = config.get("paths", {})
        port = self._port_for(engine)
        env = os.environ.copy()

        if engine == "koboldcpp":
            executable = self._resolve_executable(
                paths.get("koboldcpp_exe", ""), "KoboldCpp executable"
            )
            model = self._resolve_path(
                paths.get("rp_model", ""), "RP LLM model"
            )
            command = [
                str(executable),
                "--model",
                str(model),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                *self._kobold_runtime_flags(config),
            ]
            return command, env, self.project_root

        if engine == "llama_server":
            executable = self._resolve_executable(
                paths.get("llama_exe", ""), "llama.cpp executable"
            )
            model = self._resolve_path(
                paths.get("boorunl_model", ""), "BooruNL model"
            )
            ngl = os.getenv("BOORUNL_NGL", "0").strip() or "0"
            if ngl.casefold() not in {"auto", "all"} and not ngl.isdigit():
                ngl = "0"
            command = [
                str(executable),
                *([] if executable.stem.casefold().startswith("llama-server") else ["serve"]),
                "-m",
                str(model),
                "-c",
                "2048",
                "-ngl",
                ngl,
                "--port",
                str(port),
                "--reasoning-budget",
                "0",
            ]
            return command, env, self.project_root

        if engine == "comfyui":
            self._sanitize_comfy_environment(env)
            entry = self._resolve_path(
                paths.get("comfyui_path", ""), "ComfyUI main.py/.bat"
            )
            suffix = entry.suffix.casefold()
            if suffix in {".bat", ".cmd"}:
                command = [
                    os.environ.get("COMSPEC", "cmd.exe"),
                    "/c",
                    str(entry),
                    "--listen",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ]
            elif suffix == ".py":
                python = self._comfy_python(entry)
                command = [
                    str(python),
                    str(entry),
                    "--listen",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ]
            else:
                raise EngineError(
                    "unsupported_comfyui",
                    f"Unsupported ComfyUI entry point: {entry}",
                )
            return command, env, entry.parent

        if engine == "fastapi":
            app_path = self.project_root / "main.py"
            if not app_path.is_file():
                raise EngineError(
                    "missing_path",
                    f"Local Roleplay Studio main.py not found: {app_path}",
                )
            python = self._project_python()
            if python is None or not self._python_has_fastapi(python):
                raise EngineError(
                    "fastapi_dependencies",
                    "FastAPI and Uvicorn are not installed in the selected "
                    "Python environment. Run Auto-install or install "
                    "requirements.txt there.",
                )
            command = [str(python), str(app_path)]
            try:
                env["KOBOLD_BASE_URL"] = f"http://127.0.0.1:{int(ports['koboldcpp'])}"
                env["BOORUNL_BASE_URL"] = (
                    f"http://127.0.0.1:{int(ports['llama_server'])}"
                )
                env["COMFY_BASE_URL"] = f"http://127.0.0.1:{int(ports['comfyui'])}"
            except (KeyError, TypeError, ValueError) as exc:
                raise EngineError(
                    "invalid_port", "Invalid port configuration for FastAPI."
                ) from exc
            env["LRS_HOST"] = "127.0.0.1"
            env["LRS_PORT"] = str(port)
            env["PYTHONUNBUFFERED"] = "1"
            return command, env, self.project_root

        raise EngineError("unknown_engine", f"Unknown engine: {engine}")

    def _port_busy_error(self, engine: str, port: int) -> EngineError:
        used = {
            int(value)
            for key, value in self._config().get("ports", {}).items()
            if key != engine
        }
        suggestion: int | None = None
        try:
            suggestion = find_next_free_port(port, used)
        except ConfigError:
            pass
        return EngineError(
            "port_busy",
            f"Port {port} is already in use.",
            suggestion=suggestion,
            port=port,
        )

    def _reader(self, engine: str, process: subprocess.Popen[str]) -> None:
        stream = process.stdout
        try:
            if stream is not None:
                for line in iter(stream.readline, ""):
                    self._log(f"[{engine}] {line.rstrip()}")
        except Exception as exc:
            self._log(f"[{engine}] log reader failed: {exc}")
        finally:
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        try:
            exit_code = process.wait()
            self._log(f"[{engine}] process exited with code {exit_code}")
        except Exception:
            pass
        finally:
            self._cleanup_engine_temp(engine)

    def start(self, engine: str) -> subprocess.Popen[str]:
        """Start one engine. Raises EngineError instead of crashing the UI."""
        if engine not in ENGINE_ORDER:
            raise EngineError("unknown_engine", f"Unknown engine: {engine}")
        if self.is_running(engine):
            raise EngineError(
                "already_running", f"{engine} is already running."
            )

        port = self._port_for(engine)
        if not is_port_free(port):
            raise self._port_busy_error(engine, port)

        command, env, cwd = self.build_command(engine)
        # Every engine gets its own temporary directory. KoboldCpp is a
        # PyInstaller one-file executable and must unpack itself before
        # starting; ComfyUI/FastAPI are Python processes that may need a
        # usable tempfile.gettempdir(). Some Windows setups deny the default
        # temp path, so isolate each child and let Python's tempfile fall
        # back to a writable location if necessary.
        try:
            temp_dir = Path(tempfile.mkdtemp(prefix=f"lrs_{engine}_"))
        except OSError:
            fallback_root = self.project_root / "logs" / ".engine_tmp"
            try:
                fallback_root.mkdir(parents=True, exist_ok=True)
                temp_dir = Path(
                    tempfile.mkdtemp(prefix=f"lrs_{engine}_", dir=fallback_root)
                )
            except OSError as exc:
                raise EngineError(
                    "start_failed",
                    f"Could not create a temporary directory for {engine}: {exc}",
                ) from exc
        env["TEMP"] = str(temp_dir)
        env["TMP"] = str(temp_dir)
        env["TMPDIR"] = str(temp_dir)
        self._engine_temp_dirs[engine] = temp_dir
        kwargs: dict[str, Any] = {
            "cwd": str(cwd),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }
        if os.name == "nt":
            kwargs["creationflags"] = CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True

        try:
            if os.name == "nt":
                rendered = subprocess.list2cmdline(command)
            else:
                rendered = shlex.join(command)
            self._log(f"Starting {engine}: {rendered}")
            process = subprocess.Popen(command, **kwargs)
        except (OSError, ValueError) as exc:
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)
                self._engine_temp_dirs.pop(engine, None)
            raise EngineError(
                "start_failed", f"Could not start {engine}: {exc}"
            ) from exc

        self._processes[engine] = process
        threading.Thread(
            target=self._reader,
            args=(engine, process),
            name=f"engine-log-{engine}",
            daemon=True,
        ).start()
        return process

    def start_all(self) -> list[tuple[str, EngineError]]:
        errors: list[tuple[str, EngineError]] = []
        for engine in ENGINE_ORDER:
            if self.is_running(engine):
                continue
            try:
                self.start(engine)
            except EngineError as exc:
                errors.append((engine, exc))
            except Exception as exc:
                errors.append(
                    (engine, EngineError("start_failed", str(exc)))
                )
        return errors

    def _stop_process(self, engine: str, process: subprocess.Popen[str]) -> None:
        if process.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(
                        [
                            "taskkill",
                            "/PID",
                            str(process.pid),
                            "/T",
                            "/F",
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=CREATE_NO_WINDOW,
                        timeout=15,
                        check=False,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    process.terminate()
            else:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:
                    pass
        self._processes.pop(engine, None)
        self._cleanup_engine_temp(engine)
        self._log(f"Stopped {engine} (PID {process.pid}).")

    def stop(self, engine: str) -> None:
        process = self._processes.get(engine)
        if process is None:
            return
        try:
            self._stop_process(engine, process)
        except OSError as exc:
            raise EngineError(
                "stop_failed", f"Could not stop {engine}: {exc}"
            ) from exc

    def stop_all(self) -> list[tuple[str, EngineError]]:
        errors: list[tuple[str, EngineError]] = []
        for engine in reversed(ENGINE_ORDER):
            try:
                self.stop(engine)
            except EngineError as exc:
                errors.append((engine, exc))
            except Exception as exc:
                errors.append(
                    (engine, EngineError("stop_failed", str(exc)))
                )
        return errors
