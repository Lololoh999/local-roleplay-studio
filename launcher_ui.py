"""ABA-inspired Edge WebView2 launcher host & local API server.

Serves ``static/launcher.html`` over an ephemeral loopback HTTP server and
embeds it inside a native Edge WebView2 desktop window via ``pywebview``.
Falls back cleanly to ``ModelManagerApp`` (Tkinter) if WebView2 is unavailable.
"""

from __future__ import annotations

import http.client
import json
import mimetypes
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import deque
from copy import deepcopy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import psutil

from bootstrap import Bootstrap, is_bootstrapped
from config_manager import (
    ENGINE_ORDER,
    PATH_KEYS,
    PROJECT_ROOT,
    ConfigError,
    ConfigManager,
    validate_config,
)
from engine_launcher import EngineError, EngineLauncher
from hardware import detect_hardware
from hf_client import HFClient, format_parameter_count


def ensure_writable_temp(root: Path | None = None) -> Path:
    """Guarantee ``TEMP`` / ``TMP`` point to a writable directory before WebView2."""
    base = root or PROJECT_ROOT
    fallback = base / "data" / "_tmp_runtime"
    fallback.mkdir(parents=True, exist_ok=True)
    current = os.environ.get("TEMP") or os.environ.get("TMP")
    if current:
        probe = Path(current)
        try:
            probe.mkdir(parents=True, exist_ok=True)
            test_file = probe / f".lrs_probe_{os.getpid()}"
            test_file.write_text("ok", encoding="utf-8")
            test_file.unlink(missing_ok=True)
            return probe
        except OSError:
            pass
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(fallback)
    tempfile.tempdir = str(fallback)
    return fallback


_NON_LLM_TAGS = {
    "automatic-speech-recognition",
    "text-to-speech",
    "audio",
    "audio-to-audio",
    "speech",
    "voice-cloning",
    "asr",
    "tts",
    "transcribe",
    "feature-extraction",
    "sentence-similarity",
    "embedding",
    "rerank",
    "image-to-text",
    "text-to-image",
    "text-to-video",
    "diffusion",
}
_NON_LLM_NAME_RE = re.compile(
    r"(?i)(?:^|[-_/\.])(asr|tts|whisper|parakeet|audio\.cpp|voice[-_]?clon|transcrib|embed|rerank|bge[-_]|e5[-_]|clip|mmproj|vieneu|kokoro|piper|bark|chatterbox)(?:$|[-_/\.])"
)
_REPO_PARAM_RE = re.compile(r"(?i)(?:^|[^a-z0-9])(\d+(?:\.\d+)?)([bm])(?:[^a-z0-9]|$)")


def _is_text_llm_candidate(repo_id: str, tags: tuple[str, ...] | list[str]) -> bool:
    if _NON_LLM_NAME_RE.search(repo_id):
        return False
    tag_set = {str(t).strip().casefold() for t in tags}
    if tag_set & _NON_LLM_TAGS:
        return False
    return True


def _effective_param_count(repo_id: str, raw_count: int | None) -> int | None:
    """Fix misleading HF GGUF shard/metadata counts (e.g. Qwen4-35B showing 26.8M)."""
    repo_match = None
    for m in _REPO_PARAM_RE.finditer(repo_id):
        val = float(m.group(1))
        unit = m.group(2).upper()
        if unit == "B" and 0.3 <= val <= 900:
            repo_match = int(val * 1e9)
            break
        if unit == "M" and 50 <= val <= 999 and repo_match is None:
            repo_match = int(val * 1e6)
    if repo_match is not None and (not raw_count or raw_count < repo_match * 0.2):
        return repo_match
    return raw_count


def _estimate_fit(param_count: int | None, hw_summary: dict[str, Any]) -> str:
    """Return 'great' | 'tight' | 'heavy' | 'unknown' based on Q4_K_M memory."""
    if not param_count or param_count <= 0:
        return "unknown"
    # Approximate Q4_K_M footprint: ~0.62 GB per 1B parameters + ~1.2 GB overhead
    est_gb = (param_count / 1e9) * 0.62 + 1.0
    vram_gb = float(hw_summary.get("best_vram_gb") or 0.0)
    ram_gb = float(hw_summary.get("ram_total_gb") or 0.0)
    budget_gb = vram_gb if vram_gb >= 3.0 else max(4.0, ram_gb * 0.6)
    if est_gb <= budget_gb * 0.85:
        return "great"
    if est_gb <= budget_gb * 1.15:
        return "tight"
    return "heavy"


def _recommended_max_params_b(hw_summary: dict[str, Any]) -> str:
    vram_gb = float(hw_summary.get("best_vram_gb") or 0.0)
    ram_gb = float(hw_summary.get("ram_total_gb") or 0.0)
    if vram_gb >= 20:
        return "24B"
    if vram_gb >= 12:
        return "14B"
    if vram_gb >= 7.5:
        return "9B"
    if vram_gb >= 5.5:
        return "4B"
    if ram_gb >= 24:
        return "8B"
    return "3B"


def _quant_rank(quant: str) -> tuple[int, str]:
    q = (quant or "").upper()
    preferred = {
        "Q4_K_M": 0,
        "Q5_K_M": 1,
        "Q4_K_S": 2,
        "Q6_K": 3,
        "Q5_K_S": 4,
        "Q8_0": 5,
        "IQ4_XS": 6,
    }
    return (preferred.get(q, 20), q)


class LauncherBackend:
    """Thread-safe state coordinator exposed to the WebView2 ABA UI."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config_manager = ConfigManager(config_path)
        self.config_manager.load()
        self.config_manager.reconcile_ports()
        self.engine_launcher = EngineLauncher(self.config_manager)
        self.hf_client = HFClient()
        self.window: Any = None
        self.tray_icon: Any = None
        self._lock = threading.Lock()
        self._logs: deque[str] = deque(maxlen=250)
        self._hw_summary: dict[str, Any] = {
            "gpu_name": "",
            "best_vram_gb": 0.0,
            "ram_total_gb": round(psutil.virtual_memory().total / (1024**3), 1),
            "backend": "cpu",
            "recommended_max_b": "4B",
            "label_ru": "Определение железа...",
            "label_en": "Detecting hardware...",
        }
        self._cpu_history: deque[float] = deque([0.0] * 28, maxlen=28)
        self._ram_history: deque[float] = deque([0.0] * 28, maxlen=28)
        self._download: dict[str, Any] = {
            "active": False,
            "repo_id": "",
            "filename": "",
            "percent": 0,
            "done_mb": 0.0,
            "total_mb": 0.0,
            "target_key": "rp_model",
            "saved_path": "",
            "error": "",
        }
        self._bootstrap: dict[str, Any] = {
            "active": False,
            "bootstrapped": is_bootstrapped(),
            "message": "",
            "error": "",
        }
        self._studio_busy = False
        self._studio_process: subprocess.Popen[bytes] | None = None
        self._quitting = False
        self._toast: dict[str, Any] = {"id": 0, "kind": "info", "text": ""}
        self._toast_seq = 0

        self._stop_bg = threading.Event()
        threading.Thread(
            target=self._hardware_worker, name="lrs-hw-probe", daemon=True
        ).start()
        threading.Thread(
            target=self._telemetry_worker, name="lrs-telemetry", daemon=True
        ).start()

    def stop(self) -> None:
        self._quitting = True
        self._stop_bg.set()
        if self._studio_process is not None and self._studio_process.poll() is None:
            try:
                self._studio_process.terminate()
            except OSError:
                pass
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass

    def _emit_toast(self, text: str, kind: str = "info") -> None:
        with self._lock:
            self._toast_seq += 1
            self._toast = {"id": self._toast_seq, "kind": kind, "text": text}

    def _append_log(self, line: str) -> None:
        text = str(line or "").strip()
        if text:
            with self._lock:
                self._logs.append(text)

    def _hardware_worker(self) -> None:
        try:
            report = detect_hardware()
            hw = getattr(report, "hardware", report)
            ram_gb = round(hw.ram_total_mb / 1024.0, 1)
            if hw.gpus:
                best_gpu = max(hw.gpus, key=lambda g: g.vram_total_mb)
                vram_gb = round(best_gpu.vram_total_mb / 1024.0, 1)
                summary = {
                    "gpu_name": best_gpu.name,
                    "best_vram_gb": vram_gb,
                    "ram_total_gb": ram_gb,
                    "backend": best_gpu.accelerator,
                    "label_ru": (
                        f"{best_gpu.name} ({vram_gb:.1f} ГБ VRAM · {best_gpu.accelerator.upper()}) "
                        f"· RAM {ram_gb:.0f} ГБ"
                    ),
                    "label_en": (
                        f"{best_gpu.name} ({vram_gb:.1f} GB VRAM · {best_gpu.accelerator.upper()}) "
                        f"· RAM {ram_gb:.0f} GB"
                    ),
                }
            else:
                summary = {
                    "gpu_name": "",
                    "best_vram_gb": 0.0,
                    "ram_total_gb": ram_gb,
                    "backend": "cpu",
                    "label_ru": f"GPU не найдена · CPU-режим · RAM {ram_gb:.0f} ГБ",
                    "label_en": f"No dedicated GPU · CPU mode · RAM {ram_gb:.0f} GB",
                }
            summary["recommended_max_b"] = _recommended_max_params_b(summary)
            with self._lock:
                self._hw_summary = summary
        except Exception as exc:
            self._append_log(f"Hardware probe warning: {exc}")
            with self._lock:
                self._hw_summary["label_ru"] = "Определение железа недоступно"
                self._hw_summary["label_en"] = "Hardware detection unavailable"

    def _telemetry_worker(self) -> None:
        psutil.cpu_percent(interval=None)
        while not self._stop_bg.is_set():
            try:
                cpu = float(psutil.cpu_percent(interval=None))
                ram = float(psutil.virtual_memory().percent)
                with self._lock:
                    self._cpu_history.append(round(cpu, 1))
                    self._ram_history.append(round(ram, 1))
                while True:
                    try:
                        line = self.engine_launcher.log_queue.get_nowait()
                    except queue.Empty:
                        break
                    self._logs.append(str(line))
            except Exception:
                pass
            self._stop_bg.wait(0.9)

    def get_state(self) -> dict[str, Any]:
        cfg = self.config_manager.data
        paths = cfg.get("paths", {})
        path_status: dict[str, bool] = {}
        for key in PATH_KEYS:
            val = str(paths.get(key, "") or "").strip()
            path_status[key] = bool(val and Path(val).exists())
        engines = {
            name: self.engine_launcher.is_running(name) for name in ENGINE_ORDER
        }
        with self._lock:
            hw = dict(self._hw_summary)
            cpu_hist = list(self._cpu_history)
            ram_hist = list(self._ram_history)
            download = dict(self._download)
            bootstrap = dict(self._bootstrap)
            logs = list(self._logs)[-80:]
            toast = dict(self._toast)
        bootstrap["bootstrapped"] = is_bootstrapped()
        return {
            "language": str(cfg.get("ui_language", "ru")),
            "gpu_backend": str(cfg.get("gpu_backend", "auto")),
            "ports": dict(cfg.get("ports", {})),
            "paths": dict(paths),
            "path_status": path_status,
            "minimize_to_tray": bool(cfg.get("minimize_to_tray", True)),
            "stop_engines_on_studio_close": bool(
                cfg.get("stop_engines_on_studio_close", False)
            ),
            "engines": engines,
            "hardware": hw,
            "telemetry": {
                "cpu_now": cpu_hist[-1] if cpu_hist else 0.0,
                "ram_now": ram_hist[-1] if ram_hist else 0.0,
                "cpu_history": cpu_hist,
                "ram_history": ram_hist,
            },
            "download": download,
            "bootstrap": bootstrap,
            "studio_busy": self._studio_busy,
            "logs": logs,
            "toast": toast,
            "models_dir": str(PROJECT_ROOT / "models"),
        }

    def set_gpu_backend(self, backend: str) -> dict[str, Any]:
        mode = str(backend or "auto").strip().casefold()
        if mode not in {"auto", "cuda", "vulkan", "cpu"}:
            raise ValueError(f"Unsupported backend: {mode}")
        self.config_manager.data["gpu_backend"] = mode
        self.config_manager.save()
        return self.get_state()

    def set_language(self, lang: str) -> dict[str, Any]:
        code = str(lang or "ru").strip().casefold()
        if code not in {"ru", "en"}:
            raise ValueError(f"Unsupported language: {code}")
        self.config_manager.data["ui_language"] = code
        self.config_manager.save()
        return self.get_state()

    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        candidate = deepcopy(self.config_manager.data)
        ports_in = payload.get("ports") or {}
        paths_in = payload.get("paths") or {}
        ports = candidate.setdefault("ports", {})
        for engine in ENGINE_ORDER:
            if engine in ports_in:
                try:
                    val = int(str(ports_in[engine]).strip())
                except ValueError as exc:
                    raise ValueError(f"Invalid port for {engine}") from exc
                if not 1 <= val <= 65535:
                    raise ValueError(f"Port out of range for {engine}: {val}")
                ports[engine] = val
        paths = candidate.setdefault("paths", {})
        for key in PATH_KEYS:
            if key in paths_in:
                paths[key] = str(paths_in[key] or "").strip()
        if "gpu_backend" in payload:
            gb = str(payload["gpu_backend"]).strip().casefold()
            if gb in {"auto", "cuda", "vulkan", "cpu"}:
                candidate["gpu_backend"] = gb
        if "minimize_to_tray" in payload:
            candidate["minimize_to_tray"] = bool(payload["minimize_to_tray"])
        if "stop_engines_on_studio_close" in payload:
            candidate["stop_engines_on_studio_close"] = bool(
                payload["stop_engines_on_studio_close"]
            )
        issues = validate_config(candidate)
        if issues:
            raise ValueError("; ".join(issues))
        self.config_manager.data = candidate
        self.config_manager.save()
        lang = str(candidate.get("ui_language", "ru"))
        self._emit_toast(
            "Настройки сохранены." if lang == "ru" else "Settings saved.",
            "success",
        )
        return self.get_state()

    def engine_action(self, action: str, engine: str = "") -> dict[str, Any]:
        def run() -> None:
            try:
                if action == "start":
                    self.engine_launcher.start(engine)
                elif action == "stop":
                    self.engine_launcher.stop(engine)
                elif action == "toggle":
                    if self.engine_launcher.is_running(engine):
                        self.engine_launcher.stop(engine)
                    else:
                        self.engine_launcher.start(engine)
                elif action == "start_all":
                    self.engine_launcher.start_all()
                elif action == "stop_all":
                    self.engine_launcher.stop_all()
            except EngineError as exc:
                self._append_log(str(exc))
                self._emit_toast(str(exc), "error")
            except Exception as exc:
                self._append_log(f"Engine error: {exc}")
                self._emit_toast(str(exc), "error")

        threading.Thread(target=run, name=f"lrs-eng-{action}", daemon=True).start()
        return {"ok": True}

    def open_studio(self) -> dict[str, Any]:
        if self._studio_busy:
            return {"ok": True, "busy": True}
        if self._studio_process is not None and self._studio_process.poll() is None:
            lang = str(self.config_manager.data.get("ui_language", "ru"))
            self._emit_toast(
                "Окно студии уже открыто."
                if lang == "ru"
                else "Studio window is already open.",
                "info",
            )
            return {"ok": True, "already_open": True}

        self._studio_busy = True

        def worker() -> None:
            try:
                port = int(self.config_manager.data["ports"]["fastapi"])
                if not self._fastapi_health(port):
                    if not self.engine_launcher.is_running("fastapi"):
                        self.engine_launcher.start("fastapi")
                    deadline = time.monotonic() + 75.0
                    while time.monotonic() < deadline:
                        if self._fastapi_health(port):
                            break
                        time.sleep(0.25)
                    else:
                        raise TimeoutError(
                            f"FastAPI did not become ready on port {port}"
                        )
                self._spawn_studio_window(port)
            except Exception as exc:
                self._append_log(f"Studio error: {exc}")
                self._emit_toast(str(exc), "error")
            finally:
                self._studio_busy = False

        threading.Thread(target=worker, name="lrs-open-studio", daemon=True).start()
        return {"ok": True}

    @staticmethod
    def _fastapi_health(port: int, timeout: float = 1.2) -> bool:
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            return resp.status == 200
        except OSError:
            return False
        finally:
            if conn is not None:
                conn.close()

    def _spawn_studio_window(self, port: int) -> None:
        url = f"http://127.0.0.1:{port}/"
        storage = (PROJECT_ROOT / "data" / "webview_studio").resolve()
        storage.mkdir(parents=True, exist_ok=True)
        logs_dir = PROJECT_ROOT / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = logs_dir / "studio_window.log"

        if getattr(sys, "frozen", False):
            cmd = [
                sys.executable,
                "--studio-window",
                "--url",
                url,
                "--storage-path",
                str(storage),
            ]
        else:
            cmd = [
                sys.executable,
                str(Path(__file__).resolve().with_name("model_manager.py")),
                "--studio-window",
                "--url",
                url,
                "--storage-path",
                str(storage),
            ]
        try:
            with log_path.open("wb") as log_f:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(PROJECT_ROOT),
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                )
            self._studio_process = proc
            time.sleep(0.9)
            rc = proc.poll()
            if rc is not None and rc != 0:
                webbrowser.open(url)
                self._append_log(f"Opened Studio in browser fallback: {url}")
            else:
                self._append_log(f"Studio window opened (PID {proc.pid})")
                threading.Thread(
                    target=self._watch_studio_exit,
                    args=(proc,),
                    daemon=True,
                ).start()
        except Exception:
            webbrowser.open(url)

    def _watch_studio_exit(self, proc: subprocess.Popen[bytes]) -> None:
        proc.wait()
        if (
            not self._quitting
            and self.config_manager.data.get("stop_engines_on_studio_close", False)
        ):
            self.engine_launcher.stop_launched()

    def run_bootstrap(self) -> dict[str, Any]:
        with self._lock:
            if self._bootstrap["active"]:
                return {"ok": True, "busy": True}
            self._bootstrap["active"] = True
            self._bootstrap["error"] = ""
            self._bootstrap["message"] = "Installing dependencies & engines..."

        def worker() -> None:
            try:
                boot = Bootstrap(
                    config_path=self.config_manager.path,
                    log=lambda msg: self._append_log(msg),
                )
                boot.run()
                self.config_manager.load()
                with self._lock:
                    self._bootstrap["bootstrapped"] = True
                    self._bootstrap["message"] = "Done"
                lang = str(self.config_manager.data.get("ui_language", "ru"))
                self._emit_toast(
                    "Авто-установка завершена!"
                    if lang == "ru"
                    else "Auto-install complete!",
                    "success",
                )
            except Exception as exc:
                with self._lock:
                    self._bootstrap["error"] = str(exc)
                self._append_log(f"Auto-install error: {exc}")
                self._emit_toast(str(exc), "error")
            finally:
                with self._lock:
                    self._bootstrap["active"] = False

        threading.Thread(target=worker, name="lrs-bootstrap", daemon=True).start()
        return {"ok": True}

    def search_models(
        self,
        query: str = "",
        parameter_range: str = "",
        language: str = "any",
        sort: str = "downloads",
        preset: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            hw = dict(self._hw_summary)
        effective_q = query.strip()
        effective_params = parameter_range.strip()
        effective_lang = language.strip() or "any"
        sort_key = sort if sort in {"downloads", "likes"} else "downloads"

        if preset == "tagger" and not effective_q:
            merged: list[Any] = []
            seen: set[str] = set()
            for q_item in ("BooruNL", "tagger", "danbooru"):
                for m in self.hf_client.search_models(
                    query=q_item,
                    parameter_range=effective_params,
                    language=effective_lang,
                    sort=sort_key,
                    limit=15,
                ):
                    if m.repo_id not in seen:
                        seen.add(m.repo_id)
                        merged.append(m)
            results = merged[:36]
            effective_q = "Booru / Tagger"
        elif preset == "rp" and not effective_q:
            merged = []
            seen = set()
            for q_item in ("Stheno GGUF", "roleplay GGUF"):
                for m in self.hf_client.search_models(
                    query=q_item,
                    parameter_range=effective_params,
                    language=effective_lang,
                    sort=sort_key,
                    limit=20,
                ):
                    if m.repo_id not in seen:
                        seen.add(m.repo_id)
                        merged.append(m)
            results = merged[:36]
            effective_q = "roleplay GGUF"
        elif preset == "ru" and not effective_q:
            merged = []
            seen = set()
            for q_item, q_lang in (("Vikhr GGUF", "any"), ("Qwen2.5 GGUF", "ru")):
                for m in self.hf_client.search_models(
                    query=q_item,
                    parameter_range=effective_params,
                    language=q_lang,
                    sort=sort_key,
                    limit=20,
                ):
                    if m.repo_id not in seen:
                        seen.add(m.repo_id)
                        merged.append(m)
            results = merged[:36]
            effective_q = "Vikhr / Qwen2.5 RU"
        else:
            if preset == "recommended" and not effective_q:
                effective_q = "Qwen2.5 Instruct GGUF"
            results = self.hf_client.search_models(
                query=effective_q,
                parameter_range=effective_params,
                language=effective_lang,
                sort=sort_key,
                limit=36,
            )

        items = []
        fit_rank = {"great": 0, "tight": 1, "unknown": 2, "heavy": 3}
        for r in results:
            if not _is_text_llm_candidate(r.repo_id, r.tags):
                continue
            eff_params = _effective_param_count(r.repo_id, r.parameter_count)
            fit = _estimate_fit(eff_params, hw)
            items.append(
                {
                    "repo_id": r.repo_id,
                    "downloads": r.downloads,
                    "likes": r.likes,
                    "parameter_count": eff_params,
                    "params_label": format_parameter_count(eff_params),
                    "fit": fit,
                    "tags": list(r.tags[:8]),
                }
            )
        if preset == "recommended":
            items.sort(key=lambda it: (fit_rank.get(it["fit"], 2), -it["downloads"]))
        return {"items": items, "query": effective_q, "params": effective_params}

    def list_files(self, repo_id: str) -> dict[str, Any]:
        files = self.hf_client.list_gguf_files(repo_id)
        sorted_files = sorted(
            files, key=lambda f: (_quant_rank(f.quantization), f.filename)
        )
        items = []
        for idx, f in enumerate(sorted_files):
            q = (f.quantization or "").upper()
            items.append(
                {
                    "filename": f.filename,
                    "quantization": q or "GGUF",
                    "recommended": q == "Q4_K_M"
                    or (idx == 0 and not any(x.quantization.upper() == "Q4_K_M" for x in sorted_files)),
                }
            )
        return {"repo_id": repo_id, "files": items}

    def start_download(
        self,
        repo_id: str,
        filename: str,
        folder: str,
        target_key: str,
        auto_assign: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self._download["active"]:
                raise RuntimeError("A download is already in progress.")
            safe_target = (
                "boorunl_model" if target_key == "boorunl_model" else "rp_model"
            )
            dest_dir = folder.strip() or str(PROJECT_ROOT / "models")
            self._download.update(
                {
                    "active": True,
                    "repo_id": repo_id,
                    "filename": filename,
                    "percent": 0,
                    "done_mb": 0.0,
                    "total_mb": 0.0,
                    "target_key": safe_target,
                    "saved_path": "",
                    "error": "",
                }
            )

        def on_progress(done: int, total: int | None) -> None:
            pct = max(0, min(100, int(done * 100 / total))) if total else 0
            with self._lock:
                self._download["percent"] = pct
                self._download["done_mb"] = round(done / (1024 * 1024), 1)
                self._download["total_mb"] = (
                    round(total / (1024 * 1024), 1) if total else 0.0
                )

        def worker() -> None:
            try:
                saved = self.hf_client.download_file(
                    repo_id, filename, dest_dir, progress_callback=on_progress
                )
                saved_str = str(saved)
                if auto_assign:
                    self.config_manager.data.setdefault("paths", {})[
                        safe_target
                    ] = saved_str
                    self.config_manager.save()
                with self._lock:
                    self._download["percent"] = 100
                    self._download["saved_path"] = saved_str
                lang = str(self.config_manager.data.get("ui_language", "ru"))
                role_name = (
                    ("Тэггер промптов" if lang == "ru" else "Prompt Tagger")
                    if safe_target == "boorunl_model"
                    else "RP LLM"
                )
                self._append_log(f"Downloaded {filename} -> {saved_str}")
                self._emit_toast(
                    (
                        f"Модель скачана и подключена к «{role_name}»."
                        if auto_assign
                        else f"Модель сохранена: {Path(saved_str).name}"
                    )
                    if lang == "ru"
                    else (
                        f"Model downloaded and assigned to {role_name}."
                        if auto_assign
                        else f"Model saved: {Path(saved_str).name}"
                    ),
                    "success",
                )
            except Exception as exc:
                with self._lock:
                    self._download["error"] = str(exc)
                self._append_log(f"Download failed: {exc}")
                self._emit_toast(str(exc), "error")
            finally:
                with self._lock:
                    self._download["active"] = False

        threading.Thread(target=worker, name="lrs-hf-download", daemon=True).start()
        return {"ok": True}


class _WebViewJsApi:
    """Exposed as ``window.pywebview.api`` inside Edge WebView2 for native dialogs."""

    def __init__(self, backend: LauncherBackend) -> None:
        self._backend = backend

    def browse(self, kind: str = "file", initial_dir: str = "") -> str:
        window = self._backend.window
        if window is None:
            return ""
        try:
            import webview
        except Exception:
            return ""
        start_dir = initial_dir or str(PROJECT_ROOT)
        if not Path(start_dir).exists():
            start_dir = str(PROJECT_ROOT)
        if kind == "folder":
            res = window.create_file_dialog(
                webview.FOLDER_DIALOG, directory=start_dir
            )
        elif kind == "gguf":
            res = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=start_dir,
                file_types=("GGUF Models (*.gguf)", "All files (*.*)"),
            )
        elif kind == "comfy":
            res = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=start_dir,
                file_types=(
                    "ComfyUI Entry (*.py;*.bat;*.cmd)",
                    "All files (*.*)",
                ),
            )
        else:
            res = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=start_dir,
                file_types=("Executables (*.exe)", "All files (*.*)"),
            )
        if isinstance(res, (list, tuple)) and res:
            return str(res[0])
        return str(res or "")


def _make_handler(backend: LauncherBackend) -> type[BaseHTTPRequestHandler]:
    static_dir = PROJECT_ROOT / "static"

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, data: Any) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_file(self, path: Path) -> None:
            try:
                resolved = path.resolve()
                if not str(resolved).startswith(str(static_dir.resolve())):
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return
                if not resolved.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                data = resolved.read_bytes()
                ctype, _ = mimetypes.guess_type(str(resolved))
                self.send_response(HTTPStatus.OK)
                self.send_header(
                    "Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            if path in {"/", "/launcher.html"}:
                self._serve_file(static_dir / "launcher.html")
                return
            if path.startswith("/static/"):
                rel = path[len("/static/") :].lstrip("/")
                self._serve_file(static_dir / rel)
                return
            try:
                if path == "/api/state":
                    self._send_json(200, backend.get_state())
                elif path == "/api/hf/search":
                    res = backend.search_models(
                        query=qs.get("q", [""])[0],
                        parameter_range=qs.get("params", [""])[0],
                        language=qs.get("lang", ["any"])[0],
                        sort=qs.get("sort", ["downloads"])[0],
                        preset=qs.get("preset", [""])[0],
                    )
                    self._send_json(200, res)
                elif path == "/api/hf/files":
                    repo_id = qs.get("repo", [""])[0]
                    if not repo_id:
                        self._send_json(400, {"error": "Missing repo parameter"})
                        return
                    self._send_json(200, backend.list_files(repo_id))
                else:
                    self._send_json(404, {"error": "Not found"})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                payload = self._read_json()
                if path == "/api/gpu":
                    self._send_json(
                        200, backend.set_gpu_backend(payload.get("backend", "auto"))
                    )
                elif path == "/api/language":
                    self._send_json(
                        200, backend.set_language(payload.get("language", "ru"))
                    )
                elif path == "/api/settings":
                    self._send_json(200, backend.save_settings(payload))
                elif path == "/api/engine":
                    self._send_json(
                        200,
                        backend.engine_action(
                            str(payload.get("action", "")),
                            str(payload.get("engine", "")),
                        ),
                    )
                elif path == "/api/studio/open":
                    self._send_json(200, backend.open_studio())
                elif path == "/api/bootstrap/run":
                    self._send_json(200, backend.run_bootstrap())
                elif path == "/api/hf/download":
                    self._send_json(
                        200,
                        backend.start_download(
                            repo_id=str(payload.get("repo_id", "")),
                            filename=str(payload.get("filename", "")),
                            folder=str(payload.get("folder", "")),
                            target_key=str(payload.get("target_key", "rp_model")),
                            auto_assign=bool(payload.get("auto_assign", True)),
                        ),
                    )
                else:
                    self._send_json(404, {"error": "Not found"})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

    return Handler


def run_webview_launcher(config_path: str | Path | None = None) -> int:
    """Launch the ABA-inspired WebView2 desktop launcher. Returns exit code."""
    ensure_writable_temp()
    storage = (PROJECT_ROOT / "data" / "webview_launcher").resolve()
    storage.mkdir(parents=True, exist_ok=True)
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(storage)

    launcher_html = PROJECT_ROOT / "static" / "launcher.html"
    if not launcher_html.is_file():
        return 1

    import webview

    backend = LauncherBackend(config_path=config_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(backend))
    port = server.server_address[1]
    srv_thread = threading.Thread(
        target=server.serve_forever, name="lrs-launcher-http", daemon=True
    )
    srv_thread.start()

    js_api = _WebViewJsApi(backend)
    title = (
        "KoboldRP — Менеджер"
        if backend.config_manager.data.get("ui_language", "ru") == "ru"
        else "KoboldRP — Manager"
    )
    window = webview.create_window(
        title,
        f"http://127.0.0.1:{port}/",
        js_api=js_api,
        width=1320,
        height=810,
        min_size=(1080, 680),
        background_color="#090a14",
        text_select=True,
    )
    backend.window = window

    try:
        webview.start(
            gui="edgechromium",
            private_mode=False,
            storage_path=str(storage),
        )
    finally:
        backend.stop()
        server.shutdown()
        server.server_close()
    return 0
