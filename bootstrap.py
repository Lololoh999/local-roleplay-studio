"""First-run bootstrap for the Local Roleplay Studio desktop launcher.

The desktop manager runs this module in a worker thread. It keeps the
operation non-blocking and reports every stage through a callback so the UI
log can show progress.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from config_manager import (
    ConfigManager,
    app_root,
    default_config,
)


CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
USER_AGENT = "LocalRoleplayStudio/1.0"
MB = 1024 * 1024

# Pinned releases make first-run setup reproducible. The exact asset names and
# SHA-256 values were taken from the GitHub release APIs when this build was
# prepared. Direct asset URLs do not consume GitHub API rate limits.
UV_VERSION = "0.13.15"
UV_X64_NAME = "uv-x86_64-pc-windows-msvc.zip"
UV_X64_URL = (
    f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/"
    f"{UV_X64_NAME}"
)
UV_X64_SHA256 = (
    "acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c"
)

KOBOLDCPP_VERSION = "v1.126.2"
LLAMA_VERSION = "b12977"


@dataclass(frozen=True)
class DownloadAsset:
    name: str
    url: str
    sha256: str


KOBOLDCPP_ASSETS = {
    "cuda": DownloadAsset(
        "koboldcpp.exe",
        f"https://github.com/LostRuins/koboldcpp/releases/download/"
        f"{KOBOLDCPP_VERSION}/koboldcpp.exe",
        "2307290b5dd7d8a2c37975344627a10af892393c8dcf9a565ebe49b3e4406847",
    ),
    "vulkan": DownloadAsset(
        "koboldcpp-nocuda.exe",
        f"https://github.com/LostRuins/koboldcpp/releases/download/"
        f"{KOBOLDCPP_VERSION}/koboldcpp-nocuda.exe",
        "6943814a54ffdbf7b28d9097882cce866bbca237c35598ba91881932bf2234ac",
    ),
    "cpu": DownloadAsset(
        "koboldcpp-nocuda.exe",
        f"https://github.com/LostRuins/koboldcpp/releases/download/"
        f"{KOBOLDCPP_VERSION}/koboldcpp-nocuda.exe",
        "6943814a54ffdbf7b28d9097882cce866bbca237c35598ba91881932bf2234ac",
    ),
}
LLAMA_ASSETS = {
    "vulkan": [
        DownloadAsset(
            "llama-b12977-bin-win-vulkan-x64.zip",
            "https://github.com/ggml-org/llama.cpp/releases/download/"
            "b12977/llama-b12977-bin-win-vulkan-x64.zip",
            "7eb25d19b6279242eadcd6bca45a1ffb2660b7de7fe074014ae6e2dc739c511f",
        )
    ],
    "cpu": [
        DownloadAsset(
            "llama-b12977-bin-win-cpu-x64.zip",
            "https://github.com/ggml-org/llama.cpp/releases/download/"
            "b12977/llama-b12977-bin-win-cpu-x64.zip",
            "1c61e1b217253870cd32b1f8b066c8d9873776b30a3f26720f33468361dd78f8",
        )
    ],
    "cuda": [
        DownloadAsset(
            "llama-b12977-bin-win-cuda-12.4-x64.zip",
            "https://github.com/ggml-org/llama.cpp/releases/download/"
            "b12977/llama-b12977-bin-win-cuda-12.4-x64.zip",
            "0a95aeee1a1289fb88b982f40885d9a404a5d924d127c8f8b75e6242a24a9591",
        ),
        DownloadAsset(
            "cudart-llama-bin-win-cuda-12.4-x64.zip",
            "https://github.com/ggml-org/llama.cpp/releases/download/"
            "b12977/cudart-llama-bin-win-cuda-12.4-x64.zip",
            "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
        ),
    ],
}


class BootstrapError(RuntimeError):
    """A user-readable bootstrap failure."""


def _windows_machine() -> str:
    machine = platform.machine().casefold()
    if machine in {"amd64", "x86_64"}:
        return "x64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    return machine


def _fallback_backend() -> str:
    """Detect a backend without importing psutil/hardware."""
    if os.name == "nt":
        try:
            import winreg

            key_path = (
                r"SYSTEM\CurrentControlSet\Control\Class"
                r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
            )
            names: list[str] = []
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                index = 0
                while True:
                    try:
                        subkey_name = winreg.EnumKey(key, index)
                        index += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(key, subkey_name) as subkey:
                            value, _ = winreg.QueryValueEx(subkey, "DriverDesc")
                            names.append(str(value))
                    except OSError:
                        continue
            lowered = [name.casefold() for name in names]
            if any("nvidia" in name for name in lowered):
                return "cuda"
            if any(
                token in name
                for name in lowered
                for token in ("amd", "radeon", "intel")
            ):
                vulkan = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
                    "System32/vulkan-1.dll"
                )
                if vulkan.is_file():
                    return "vulkan"
        except Exception:
            pass
        if shutil.which("nvidia-smi"):
            return "cuda"
    return "cpu"


def detect_gpu_backend() -> str:
    """Return ``cuda``, ``vulkan`` or ``cpu`` for the engine downloads."""
    try:
        from hardware import collect_hardware

        info = collect_hardware()
        if any(gpu.accelerator == "cuda" for gpu in info.gpus):
            return "cuda"
        if info.gpus:
            return "vulkan"
        return "cpu"
    except Exception:
        return _fallback_backend()


def _bootstrapped_marker(root: Path) -> Path:
    return root / "tools" / ".bootstrap.json"


def is_bootstrapped(root: str | Path | None = None) -> bool:
    """Return True only after a complete successful bootstrap."""
    base = Path(root) if root is not None else app_root()
    marker = _bootstrapped_marker(base)
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(data.get("complete"))


def _windows_creation_flags() -> int:
    return CREATE_NO_WINDOW if os.name == "nt" else 0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(2 * MB)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract_zip(
    archive: Path,
    destination: Path,
    *,
    only_basename: str | None = None,
) -> list[Path]:
    """Extract a zip without allowing paths outside ``destination``."""
    import zipfile

    destination = destination.resolve()
    written: list[Path] = []
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_name = info.filename
            relative = Path(member_name)
            if relative.is_absolute() or ".." in relative.parts:
                raise BootstrapError(
                    f"Refusing unsafe archive member: {member_name!r}"
                )
            if only_basename and relative.name.casefold() != only_basename.casefold():
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            written.append(target)
    return written


class Bootstrap:
    """Install the project venv and the configured inference binaries."""

    def __init__(
        self,
        root: str | Path | None = None,
        *,
        config_path: str | Path | None = None,
        log: Callable[[str], None] | None = None,
        force: bool = False,
    ) -> None:
        self.root = (
            Path(root).expanduser().resolve() if root is not None else app_root()
        )
        self.tools = self.root / "tools"
        self.downloads = self.tools / ".downloads"
        self.config_path = (
            Path(config_path).expanduser().resolve()
            if config_path is not None
            else self.root / "config.json"
        )
        self._log = log or self._default_log
        self.force = force
        self.config: ConfigManager | None = None
        self.backend = "cpu"
        self._kobold_path: Path | None = None
        self._llama_path: Path | None = None
        self._uv_path: Path | None = None

    @staticmethod
    def _default_log(message: str) -> None:
        print(message, flush=True)

    def log(self, message: str) -> None:
        self._log(message)

    def _run(
        self,
        command: list[str],
        *,
        timeout: float = 600.0,
        echo: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        if echo:
            self.log("$ " + subprocess.list2cmdline(command))
        try:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=_windows_creation_flags(),
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BootstrapError(f"Command failed: {exc}") from exc
        output = result.stdout or ""
        if echo:
            for line in output.splitlines():
                if line.strip():
                    self.log("  " + line.rstrip())
        if result.returncode != 0:
            tail = "\n".join(output.splitlines()[-12:])
            raise BootstrapError(
                f"Command exited with code {result.returncode}:\n{tail}"
            )
        return result

    def _download(
        self,
        asset: DownloadAsset,
        destination: Path,
    ) -> Path:
        """Download one asset atomically and verify its pinned SHA-256."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file():
            try:
                if _sha256(destination) == asset.sha256:
                    self.log(f"Using cached {destination.name}")
                    return destination
            except OSError:
                pass
        temporary = destination.with_name(destination.name + ".part")
        temporary.unlink(missing_ok=True)
        self.log(f"Downloading {asset.name} ...")
        try:
            request = urllib.request.Request(
                asset.url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/octet-stream",
                },
            )
            last_report = -1
            done = 0
            total = 0
            with urllib.request.urlopen(request, timeout=60) as response:
                content_length = response.headers.get("Content-Length")
                total = int(content_length) if content_length else 0
                with temporary.open("wb") as output:
                    while True:
                        chunk = response.read(1 * MB)
                        if not chunk:
                            break
                        output.write(chunk)
                        done += len(chunk)
                        if total:
                            percent = int(done * 100 / total)
                            if percent >= last_report + 5 or done >= total:
                                last_report = percent
                                self.log(
                                    f"  {asset.name}: {percent}% "
                                    f"({done / MB:.1f}/{total / MB:.1f} MB)"
                                )
            if total and done != total:
                raise BootstrapError(
                    f"Incomplete download: {done} of {total} bytes."
                )
            actual = _sha256(temporary)
            if actual.casefold() != asset.sha256.casefold():
                raise BootstrapError(
                    f"Checksum mismatch for {asset.name}: got {actual}."
                )
            temporary.replace(destination)
            self.log(f"Downloaded {asset.name} ({destination.stat().st_size / MB:.1f} MB)")
            return destination
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, BootstrapError):
                raise
            raise BootstrapError(
                f"Could not download {asset.name}: {exc}"
            ) from exc

    def _find_uv(self) -> Path | None:
        local_uv = self.tools / "uv" / "uv.exe"
        if local_uv.is_file():
            return local_uv
        if os.name == "nt":
            found = shutil.which("uv") or shutil.which("uv.exe")
            if found:
                return Path(found)
        else:
            found = shutil.which("uv")
            if found:
                return Path(found)
        return None

    def _download_uv(self) -> Path | None:
        if os.name != "nt":
            return None
        if _windows_machine() != "x64":
            self.log("No pinned uv download is configured for this CPU architecture.")
            return None
        asset = DownloadAsset(UV_X64_NAME, UV_X64_URL, UV_X64_SHA256)
        archive = self.downloads / asset.name
        self._download(asset, archive)
        target = self.tools / "uv" / "uv.exe"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            staging = Path(tempfile.mkdtemp(prefix="lrs_uv_"))
        except OSError:
            staging = Path(
                tempfile.mkdtemp(prefix="lrs_uv_", dir=self.downloads)
            )
        try:
            written = _safe_extract_zip(
                archive,
                staging,
                only_basename="uv.exe",
            )
            if not written:
                raise BootstrapError("uv.exe was not found in the downloaded archive.")
            target.write_bytes(written[0].read_bytes())
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        try:
            self._run([str(target), "--version"], timeout=30)
        except BootstrapError:
            target.unlink(missing_ok=True)
            raise
        return target

    def ensure_uv(self) -> Path | None:
        found = self._find_uv()
        if found:
            self._uv_path = found
            self.log(f"uv: {found}")
            return found
        self.log("uv was not found; downloading a private copy into tools/uv/ ...")
        try:
            downloaded = self._download_uv()
        except BootstrapError as exc:
            self.log(f"Could not prepare uv: {exc}")
            return None
        if downloaded:
            self.log(f"uv ready: {downloaded}")
            self._uv_path = downloaded
        return downloaded

    def _python_version(self, python: Path) -> tuple[int, int] | None:
        try:
            result = subprocess.run(
                [
                    str(python),
                    "-c",
                    "import sys; print(sys.version_info[0], sys.version_info[1])",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=10,
                creationflags=_windows_creation_flags(),
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        try:
            major, minor = (int(part) for part in result.stdout.split()[:2])
        except (ValueError, IndexError):
            return None
        return major, minor

    def _find_system_python(self) -> Path | None:
        candidates: list[Path] = []
        if not getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable))
        for name in ("python.exe", "python"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
        if os.name == "nt":
            try:
                result = subprocess.run(
                    [
                        "py",
                        "-3",
                        "-c",
                        "import sys; print(sys.executable)",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=10,
                    creationflags=_windows_creation_flags(),
                    check=False,
                )
                if result.returncode == 0 and result.stdout.strip():
                    candidates.append(Path(result.stdout.strip()))
            except (OSError, subprocess.TimeoutExpired):
                pass
        for candidate in candidates:
            try:
                version = self._python_version(candidate)
            except Exception:
                version = None
            if version is not None and version >= (3, 11):
                return candidate
        return None

    @staticmethod
    def _venv_python(venv: Path) -> Path:
        if os.name == "nt":
            return venv / "Scripts" / "python.exe"
        return venv / "bin" / "python"

    def _install_requirements(self, uv: Path | None, python: Path) -> None:
        requirements = [self.root / "requirements.txt"]
        requirements.append(self.root / "requirements-model-manager.txt")
        for path in requirements:
            if not path.is_file():
                raise BootstrapError(f"Requirements file not found: {path}")
        if uv is not None:
            command = [str(uv), "pip", "install", "--python", str(python)]
            for path in requirements:
                command.extend(["-r", str(path)])
            self._run(command, timeout=1200)
        else:
            self._run([str(python), "-m", "ensurepip", "--upgrade"], timeout=300)
            command = [str(python), "-m", "pip", "install"]
            for path in requirements:
                command.extend(["-r", str(path)])
            self._run(command, timeout=1800)

    def ensure_venv(self, uv: Path | None) -> Path:
        """Create/update .venv and install both requirement files."""
        venv = self.root / ".venv"
        venv_python = self._venv_python(venv)
        if not venv_python.is_file():
            system_python = self._find_system_python()
            if uv is not None:
                self.log("Creating the project virtual environment with uv ...")
                try:
                    self._run(
                        [
                            str(uv),
                            "venv",
                            "--seed",
                            "--clear",
                            "--python",
                            "3.12",
                            str(venv),
                        ],
                        timeout=900,
                    )
                except BootstrapError:
                    if system_python is None:
                        raise
                    self.log(
                        "uv could not create the venv; falling back to the "
                        f"system interpreter {system_python}"
                    )
                    self._run(
                        [
                            str(system_python),
                            "-m",
                            "venv",
                            "--clear",
                            str(venv),
                        ],
                        timeout=300,
                    )
            elif system_python is not None:
                self.log(f"Creating the project virtual environment with {system_python} ...")
                self._run(
                    [
                        str(system_python),
                        "-m",
                        "venv",
                        "--clear",
                        str(venv),
                    ],
                    timeout=300,
                )
            else:
                raise BootstrapError(
                    "No usable Python 3.11+ interpreter was found. "
                    "Install Python or allow bootstrap to download uv."
                )
        venv_python = self._venv_python(venv)
        if not venv_python.is_file():
            raise BootstrapError(f"Virtual environment is missing {venv_python}")
        self.log("Installing Python dependencies into .venv ...")
        self._install_requirements(uv, venv_python)
        self._run(
            [
                str(venv_python),
                "-c",
                "import fastapi, uvicorn; print('FastAPI environment ready')",
            ],
            timeout=60,
        )
        return venv_python

    @staticmethod
    def _configured_file(root: Path, value: str) -> Path | None:
        text = str(value or "").strip()
        if not text:
            return None
        path = Path(os.path.expandvars(os.path.expanduser(text)))
        if not path.is_absolute():
            path = root / path
        return path.resolve() if path.is_file() else None

    def ensure_engine_binaries(self) -> None:
        """Install/select the KoboldCpp and llama.cpp binaries for the backend."""
        assert self.config is not None
        paths = self.config.data.setdefault("paths", {})
        previous_backend = ""
        try:
            marker_data = json.loads(
                _bootstrapped_marker(self.root).read_text(encoding="utf-8")
            )
            previous_backend = str(marker_data.get("backend", ""))
        except (OSError, json.JSONDecodeError):
            previous_backend = ""
        backend_changed = bool(previous_backend and previous_backend != self.backend)

        configured_kobold = self._configured_file(
            self.root, paths.get("koboldcpp_exe", "")
        )
        asset = KOBOLDCPP_ASSETS[self.backend]
        managed_kobold = (
            configured_kobold is not None
            and configured_kobold.parent.resolve()
            == (self.tools / "koboldcpp").resolve()
        )
        kobold_matches_backend = (
            configured_kobold is not None
            and configured_kobold.name.casefold() == asset.name.casefold()
        )
        if (
            configured_kobold
            and not self.force
            and (not managed_kobold or kobold_matches_backend)
        ):
            self._kobold_path = configured_kobold
            self.log(f"KoboldCpp: using configured {configured_kobold}")
        else:
            target = self.tools / "koboldcpp" / asset.name
            if target.is_file() and not self.force:
                self.log(f"KoboldCpp: using {target}")
            else:
                self._download(asset, target)
            self._kobold_path = target
            paths["koboldcpp_exe"] = str(target)

        configured_llama = self._configured_file(
            self.root, paths.get("llama_exe", "")
        )
        managed_llama = (
            configured_llama is not None
            and configured_llama.parent.resolve()
            == (self.tools / "llama").resolve()
        )
        if (
            configured_llama
            and not self.force
            and not (managed_llama and backend_changed)
        ):
            self._llama_path = configured_llama
            self.log(f"llama.cpp: using configured {configured_llama}")
        else:
            llama_dir = self.tools / "llama"
            existing = next(
                (
                    candidate
                    for candidate in (
                        llama_dir / "llama.exe",
                        llama_dir / "llama-server.exe",
                    )
                    if candidate.is_file()
                ),
                None,
            )
            if existing is None or self.force or backend_changed:
                self._install_llama(llama_dir)
                existing = next(
                    (
                        candidate
                        for candidate in (
                            llama_dir / "llama.exe",
                            llama_dir / "llama-server.exe",
                        )
                        if candidate.is_file()
                    ),
                    None,
                )
            if existing is None:
                raise BootstrapError(
                    "llama.cpp archive did not contain llama.exe or llama-server.exe."
                )
            self._llama_path = existing
            paths["llama_exe"] = str(existing)
            self.log(f"llama.cpp: {existing}")

    def _install_llama(self, llama_dir: Path) -> None:
        assets = LLAMA_ASSETS[self.backend]
        staging = self.tools / f".llama_staging_{int(time.time() * 1000)}"
        staging.mkdir(parents=True, exist_ok=True)
        try:
            for asset in assets:
                archive = self.downloads / asset.name
                self._download(asset, archive)
                _safe_extract_zip(archive, staging)
            if llama_dir.exists():
                shutil.rmtree(llama_dir)
            llama_dir.parent.mkdir(parents=True, exist_ok=True)
            staging.replace(llama_dir)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def update_config(self) -> dict[str, Any]:
        """Persist engine paths and optional ComfyUI auto-detection."""
        assert self.config is not None
        paths = self.config.data.setdefault("paths", {})
        if self._kobold_path is not None:
            paths["koboldcpp_exe"] = str(self._kobold_path)
        if self._llama_path is not None:
            paths["llama_exe"] = str(self._llama_path)
        current_comfy = self._configured_file(
            self.root, paths.get("comfyui_path", "")
        )
        if current_comfy is None:
            detected = default_config()["paths"].get("comfyui_path", "")
            if detected:
                paths["comfyui_path"] = detected
                self.log(f"ComfyUI: detected {detected}")
        self.config.save()
        return self.config.data

    def write_manifest(self) -> None:
        manifest = {
            "complete": True,
            "backend": self.backend,
            "uv_version": UV_VERSION,
            "koboldcpp_version": KOBOLDCPP_VERSION,
            "llama_cpp_version": LLAMA_VERSION,
            "koboldcpp_exe": str(self._kobold_path or ""),
            "llama_exe": str(self._llama_path or ""),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        marker = _bootstrapped_marker(self.root)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.log(f"Bootstrap manifest written: {marker}")

    def run(self) -> dict[str, Any]:
        """Run the complete idempotent first-run setup."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.tools.mkdir(parents=True, exist_ok=True)
        self.downloads.mkdir(parents=True, exist_ok=True)
        try:
            tempfile.gettempdir()
        except FileNotFoundError:
            fallback_tmp = self.tools / ".tmp"
            fallback_tmp.mkdir(parents=True, exist_ok=True)
            os.environ["TEMP"] = str(fallback_tmp)
            os.environ["TMP"] = str(fallback_tmp)
            os.environ["TMPDIR"] = str(fallback_tmp)
            tempfile.tempdir = str(fallback_tmp)
        self.log(f"Bootstrap root: {self.root}")
        self.config = ConfigManager(self.config_path)
        try:
            self.config.load()
        except Exception as exc:
            raise BootstrapError(f"Could not load config.json: {exc}") from exc

        preferred = str(self.config.data.get("gpu_backend", "auto"))
        detected = detect_gpu_backend()
        if preferred in {"cuda", "vulkan", "cpu"}:
            self.backend = preferred
            self.log(
                f"GPU backend: {self.backend} (configured override; detected {detected})"
            )
        else:
            self.backend = detected
            self.log(f"GPU backend: {self.backend} (detected)")

        uv = self.ensure_uv()
        self.ensure_venv(uv)
        self.ensure_engine_binaries()
        self.update_config()
        self.write_manifest()
        self.log("Auto-install complete.")
        return self.config.data


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Bootstrap Local Roleplay Studio launcher dependencies"
    )
    parser.add_argument("--root", default=None, help="Application root directory")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download engine binaries even if configured/tool copies exist",
    )
    args = parser.parse_args(argv)
    try:
        Bootstrap(args.root, force=args.force).run()
    except BootstrapError as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
