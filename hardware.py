"""Hardware discovery and local-engine placement recommendations.

This module is intentionally dependency-light:

* ``psutil`` provides CPU / RAM information.
* NVIDIA VRAM is read from ``nvidia-smi`` (CUDA).
* AMD VRAM is read from the Windows display-driver registry or Linux sysfs.
* No CUDA / ROCm Python package is required.

Run it directly to inspect this machine:

    python hardware.py
    python hardware.py --json
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Sequence

import psutil

logger = logging.getLogger(__name__)

MB = 1024 * 1024


def _env_int(name: str, default: int) -> int:
    """Read a non-negative integer setting, falling back to ``default``."""
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %d", name, raw, default)
        return default
    if value < 0:
        logger.warning("Ignoring negative %s=%r; using %d", name, raw, default)
        return default
    return value


def _env_choice(name: str, default: str, allowed: set[str]) -> str:
    """Read a lowercase choice setting, falling back to ``default``."""
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().casefold()
    if value not in allowed:
        logger.warning(
            "Ignoring invalid %s=%r; expected one of %s. Using %r.",
            name,
            raw,
            ", ".join(sorted(allowed)),
            default,
        )
        return default
    return value


# Planning estimates, not hard limits. They can be tuned without editing code.
# A 4B Q4 model with a 4K context, plus KoboldCpp runtime overhead:
LLM_VRAM_MB = _env_int("LRS_LLM_VRAM_MB", 4_096)
# Combined image-side budget: ComfyUI (Anima Turbo + its Qwen3 text encoder).
COMFY_VRAM_MB = _env_int("LRS_COMFY_VRAM_MB", 6_144)
# Safety margin left for the display/compositor and driver allocations.
VRAM_HEADROOM_MB = _env_int("LRS_VRAM_HEADROOM_MB", 768)
# Used when a driver exposes total VRAM but not current usage.
AMD_RESERVE_MB = _env_int("LRS_AMD_RESERVE_MB", 1_024)

# "image" keeps ComfyUI on the GPU; RP LLM and BooruNL tagger stay on CPU.
# "chat" prefers the LLM on the GPU when a card can host only one engine.
PLACEMENT_PRIORITY = _env_choice("LRS_PRIORITY", "image", {"image", "chat"})

CPU_LLM_MIN_AVAILABLE_RAM_MB = 8 * 1024
CPU_LLM_RECOMMENDED_RAM_MB = 16 * 1024


@dataclass(frozen=True, slots=True)
class GPUInfo:
    """One physical GPU as reported by a vendor-specific source."""

    index: int
    name: str
    vendor: str  # "nvidia" | "amd"
    vram_total_mb: int
    vram_free_mb: int
    accelerator: str  # "cuda" | "vulkan"
    source: str
    vram_free_is_estimate: bool = False


@dataclass(frozen=True, slots=True)
class HardwareInfo:
    os_name: str
    os_version: str
    architecture: str
    cpu_name: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_mb: int
    ram_available_mb: int
    gpus: list[GPUInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class EnginePlacement:
    device: str  # "gpu" | "cpu"
    gpu_index: int | None
    gpu_name: str | None
    backend: str  # "cuda" | "vulkan" | "rocm" | "directml" | "cpu"
    gpu_layers: int | None = None


@dataclass(frozen=True, slots=True)
class Recommendation:
    profile: str
    headline: str
    reason: str
    llm: EnginePlacement
    image: EnginePlacement
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class HardwareReport:
    hardware: HardwareInfo
    recommendation: Recommendation


def _run_text(args: Sequence[str], timeout: float = 5.0) -> str | None:
    """Run a read-only diagnostic command and return stdout, or ``None``."""
    creationflags = 0
    if platform.system() == "Windows":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("Command failed (%s): %s", args, exc)
        return None
    if completed.returncode != 0:
        logger.debug(
            "Command exited with %s (%s): %s",
            completed.returncode,
            args,
            completed.stderr.strip(),
        )
        return None
    return completed.stdout.strip()


def _as_int(value: object) -> int | None:
    """Extract an integer from nvidia-smi values such as ``8192`` or ``8192 MiB``."""
    digits = re.sub(r"[^0-9]", "", str(value))
    return int(digits) if digits else None


def _nvidia_smi_path() -> str | None:
    candidates = [shutil.which("nvidia-smi")]
    if platform.system() == "Windows":
        candidates.extend(
            [
                r"C:\Windows\System32\nvidia-smi.exe",
                r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
            ]
        )
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _query_nvidia_gpus() -> tuple[list[GPUInfo], list[str]]:
    """Read actual free VRAM from nvidia-smi."""
    exe = _nvidia_smi_path()
    if not exe:
        return [], []

    output = _run_text(
        [
            exe,
            "--query-gpu=index,name,memory.total,memory.free",
            "--format=csv,noheader,nounits",
        ],
        timeout=6.0,
    )
    if not output:
        return [], ["nvidia-smi was found but returned no GPU data; NVIDIA VRAM is unavailable."]

    gpus: list[GPUInfo] = []
    for line in output.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 4:
            continue
        index = _as_int(parts[0])
        total_mb = _as_int(parts[-2])
        free_mb = _as_int(parts[-1])
        name = ", ".join(parts[1:-2]).strip()
        if index is None or total_mb is None or total_mb <= 0:
            continue
        estimated = free_mb is None or free_mb <= 0 or free_mb > total_mb
        if estimated:
            free_mb = max(total_mb - VRAM_HEADROOM_MB, 0)
        gpus.append(
            GPUInfo(
                index=index,
                name=name or f"NVIDIA GPU {index}",
                vendor="nvidia",
                vram_total_mb=total_mb,
                vram_free_mb=free_mb,
                accelerator="cuda",
                source="nvidia-smi",
                vram_free_is_estimate=estimated,
            )
        )
    return gpus, []


def _vendor_from_name(name: str) -> str | None:
    lowered = name.casefold()
    if any(token in lowered for token in ("nvidia", "geforce", "quadro", "tesla")):
        return "nvidia"
    if any(token in lowered for token in ("amd", "radeon", "ati ", "firepro")):
        return "amd"
    return None


def _registry_value(key: object, name: str) -> object | None:
    import winreg

    try:
        value, _ = winreg.QueryValueEx(key, name)
        return value
    except OSError:
        return None


def _query_windows_registry_gpus() -> tuple[list[GPUInfo], list[str]]:
    """Read adapter descriptions and dedicated VRAM from the Windows registry.

    ``Win32_VideoController.AdapterRAM`` is capped at 4 GB on many systems, while
    ``HardwareInformation.qwMemorySize`` reports the full dedicated memory.
    Windows does not expose an easy per-process free-VRAM counter for AMD, so free
    memory is estimated using a reserve.
    """
    if platform.system() != "Windows":
        return [], []

    try:
        import winreg
    except ImportError:
        return [], []

    class_path = (
        r"SYSTEM\CurrentControlSet\Control\Class"
        r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
    )
    gpus: list[GPUInfo] = []
    try:
        class_key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, class_path)
    except OSError as exc:
        return [], [f"Windows GPU registry could not be read: {exc}"]

    with class_key:
        subkey_count = winreg.QueryInfoKey(class_key)[0]
        for position in range(subkey_count):
            try:
                subkey_name = winreg.EnumKey(class_key, position)
            except OSError:
                continue
            if not subkey_name.isdigit():
                continue
            try:
                subkey = winreg.OpenKey(class_key, subkey_name)
            except OSError:
                continue
            with subkey:
                description = _registry_value(subkey, "DriverDesc")
                if not isinstance(description, str):
                    continue
                vendor = _vendor_from_name(description)
                if vendor is None:
                    continue

                memory = _registry_value(subkey, "HardwareInformation.qwMemorySize")
                if isinstance(memory, bytes):
                    memory = int.from_bytes(memory, "little") if len(memory) in (4, 8) else None
                if not isinstance(memory, int) or memory < 256 * MB:
                    continue

                total_mb = memory // MB
                free_mb = max(total_mb - AMD_RESERVE_MB, 0)
                gpus.append(
                    GPUInfo(
                        index=0,  # reindexed after all sources are collected
                        name=description.strip(),
                        vendor=vendor,
                        vram_total_mb=total_mb,
                        vram_free_mb=free_mb,
                        accelerator="cuda" if vendor == "nvidia" else "vulkan",
                        source="windows-registry",
                        vram_free_is_estimate=True,
                    )
                )
    return gpus, []


def _read_text_file(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _read_int_file(path: Path) -> int | None:
    raw = _read_text_file(path)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _query_amd_linux_gpus() -> tuple[list[GPUInfo], list[str]]:
    """Read AMD VRAM totals and usage from the Linux amdgpu sysfs interface."""
    if platform.system() != "Linux":
        return [], []

    drm_root = Path("/sys/class/drm")
    if not drm_root.is_dir():
        return [], []

    cards = sorted(
        (path for path in drm_root.glob("card[0-9]*") if path.is_dir()),
        key=lambda path: path.name,
    )
    gpus: list[GPUInfo] = []
    for card in cards:
        device = card / "device"
        vendor_id = (_read_text_file(device / "vendor") or "").casefold()
        if vendor_id not in {"0x1002", "1002"}:
            continue
        total_bytes = _read_int_file(device / "mem_info_vram_total")
        if total_bytes is None or total_bytes <= 0:
            continue
        used_bytes = _read_int_file(device / "mem_info_vram_used")
        total_mb = total_bytes // MB
        if used_bytes is None:
            free_mb = max(total_mb - AMD_RESERVE_MB, 0)
            estimated = True
        else:
            free_mb = max(total_bytes - used_bytes, 0) // MB
            estimated = False

        product_name = _read_text_file(device / "product_name")
        gpus.append(
            GPUInfo(
                index=0,
                name=product_name or f"AMD GPU ({card.name})",
                vendor="amd",
                vram_total_mb=total_mb,
                vram_free_mb=free_mb,
                accelerator="vulkan",
                source="linux-sysfs",
                vram_free_is_estimate=estimated,
            )
        )
    return gpus, []


def _cpu_name() -> str:
    system = platform.system()
    if system == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if isinstance(value, str) and value.strip():
                    return " ".join(value.split())
        except (OSError, ImportError):
            pass
    elif system == "Linux":
        cpuinfo = _read_text_file(Path("/proc/cpuinfo")) or ""
        for line in cpuinfo.splitlines():
            if line.casefold().startswith("model name"):
                _, _, value = line.partition(":")
                if value.strip():
                    return " ".join(value.split())
    return platform.processor() or platform.machine() or "Unknown CPU"


def _collect_gpus() -> tuple[list[GPUInfo], list[str]]:
    gpus: list[GPUInfo] = []
    warnings: list[str] = []

    nvidia_gpus, nvidia_warnings = _query_nvidia_gpus()
    gpus.extend(nvidia_gpus)
    warnings.extend(nvidia_warnings)

    if platform.system() == "Windows":
        registry_gpus, registry_warnings = _query_windows_registry_gpus()
        warnings.extend(registry_warnings)
        for gpu in registry_gpus:
            # nvidia-smi has real free-VRAM numbers; do not duplicate those GPUs.
            if gpu.vendor == "nvidia" and nvidia_gpus:
                continue
            gpus.append(gpu)
        if (
            any(gpu.vendor == "nvidia" for gpu in registry_gpus)
            and not nvidia_gpus
        ):
            warnings.append(
                "NVIDIA VRAM is estimated because nvidia-smi was unavailable; "
                "install/update the NVIDIA driver for accurate readings."
            )
    elif platform.system() == "Linux":
        amd_gpus, amd_warnings = _query_amd_linux_gpus()
        gpus.extend(amd_gpus)
        warnings.extend(amd_warnings)
    else:
        warnings.append(
            f"GPU detection is not implemented for {platform.system()}; "
            "both engines will be planned for CPU."
        )

    # Largest cards first; index is application-local and stable for this report.
    ordered = sorted(gpus, key=lambda gpu: (-gpu.vram_total_mb, gpu.name.casefold()))
    indexed = [replace(gpu, index=position) for position, gpu in enumerate(ordered)]

    if not indexed and platform.system() in {"Windows", "Linux"}:
        warnings.append(
            "No NVIDIA or AMD GPU was detected. If one is installed, update its "
            "driver and confirm nvidia-smi (NVIDIA) or the display registry/sysfs "
            "(AMD) is readable."
        )
    if any(gpu.vram_free_is_estimate for gpu in indexed):
        warnings.append(
            "At least one free-VRAM value is an estimate. Close games, browsers, "
            "and other GPU applications for a more reliable recommendation."
        )

    return indexed, list(dict.fromkeys(warnings))


def collect_hardware() -> HardwareInfo:
    """Collect CPU, RAM, and GPU information without changing system state."""
    memory = psutil.virtual_memory()
    gpus, warnings = _collect_gpus()

    return HardwareInfo(
        os_name=platform.system() or "Unknown",
        os_version=platform.release() or "Unknown",
        architecture=platform.machine() or "Unknown",
        cpu_name=_cpu_name(),
        cpu_cores_physical=psutil.cpu_count(logical=False) or 0,
        cpu_cores_logical=psutil.cpu_count(logical=True) or 0,
        ram_total_mb=round(memory.total / MB),
        ram_available_mb=round(memory.available / MB),
        gpus=gpus,
        warnings=warnings,
    )


def _llm_on_gpu(gpu: GPUInfo) -> EnginePlacement:
    return EnginePlacement(
        device="gpu",
        gpu_index=gpu.index,
        gpu_name=gpu.name,
        backend=gpu.accelerator,
        gpu_layers=999,  # KoboldCpp: offload all layers.
    )


def _llm_on_cpu() -> EnginePlacement:
    return EnginePlacement(
        device="cpu",
        gpu_index=None,
        gpu_name=None,
        backend="cpu",
        gpu_layers=0,
    )


def _image_backend(gpu: GPUInfo) -> str:
    if gpu.vendor == "nvidia":
        return "cuda"
    return "rocm"


def _image_on_gpu(gpu: GPUInfo) -> EnginePlacement:
    return EnginePlacement(
        device="gpu",
        gpu_index=gpu.index,
        gpu_name=gpu.name,
        backend=_image_backend(gpu),
        gpu_layers=None,
    )


def _image_on_cpu() -> EnginePlacement:
    return EnginePlacement(
        device="cpu",
        gpu_index=None,
        gpu_name=None,
        backend="cpu",
        gpu_layers=None,
    )


def _placement_label(placement: EnginePlacement) -> str:
    if placement.device == "cpu":
        return "CPU"
    return f"GPU {placement.gpu_index} ({placement.gpu_name}) via {placement.backend}"


def _base_notes(hardware: HardwareInfo) -> list[str]:
    notes: list[str] = []
    if hardware.ram_total_mb < CPU_LLM_RECOMMENDED_RAM_MB:
        notes.append(
            "16 GB of system RAM is recommended; 8 GB is the practical minimum "
            "for a 4B CPU model."
        )
    if any(gpu.vendor == "amd" for gpu in hardware.gpus):
        notes.append(
            "ComfyUI on AMD uses ROCm (or DirectML on older builds); "
            "KoboldCpp uses Vulkan only if the LLM is moved to the GPU."
        )
    return notes


def _low_ram_warning(hardware: HardwareInfo) -> str | None:
    if hardware.ram_available_mb < CPU_LLM_MIN_AVAILABLE_RAM_MB:
        return (
            f"Only {hardware.ram_available_mb / 1024:.1f} GB RAM is currently "
            "available; a 4B CPU model may fail to load. Close other applications."
        )
    return None


def _best_split(
    gpus: list[GPUInfo],
) -> tuple[GPUInfo, GPUInfo] | None:
    """Find two distinct GPUs that can each host one engine."""
    best: tuple[GPUInfo, GPUInfo] | None = None
    best_score = -1

    for llm_gpu in gpus:
        if llm_gpu.vram_free_mb < LLM_VRAM_MB + VRAM_HEADROOM_MB:
            continue
        for image_gpu in gpus:
            if image_gpu.index == llm_gpu.index:
                continue
            if image_gpu.vram_free_mb < COMFY_VRAM_MB + VRAM_HEADROOM_MB:
                continue
            llm_slack = llm_gpu.vram_free_mb - LLM_VRAM_MB
            image_slack = image_gpu.vram_free_mb - COMFY_VRAM_MB
            # Prefer CUDA for ComfyUI and NVIDIA for the LLM, then maximize slack.
            score = min(llm_slack, image_slack)
            if image_gpu.vendor == "nvidia":
                score += 512
            if llm_gpu.vendor == "nvidia":
                score += 512
            if score > best_score:
                best_score = score
                best = (llm_gpu, image_gpu)
    return best


def recommend_config(hardware: HardwareInfo) -> Recommendation:
    """Choose engine placements from available (not total) VRAM and RAM."""
    notes = _base_notes(hardware)
    ram_warning = _low_ram_warning(hardware)

    if not hardware.gpus:
        if ram_warning:
            notes.append(ram_warning)
        notes.append(
            "CPU-only ComfyUI rendering is very slow (often minutes per image); "
            "treat image generation as optional on this machine."
        )
        return Recommendation(
            profile="cpu-only",
            headline="Run both the LLM and ComfyUI on the CPU.",
            reason="No supported NVIDIA or AMD GPU was detected.",
            llm=_llm_on_cpu(),
            image=_image_on_cpu(),
            notes=notes,
        )

    both_required_mb = LLM_VRAM_MB + COMFY_VRAM_MB + VRAM_HEADROOM_MB
    best_gpu = max(hardware.gpus, key=lambda gpu: gpu.vram_free_mb)

    if best_gpu.vram_free_mb >= both_required_mb:
        notes.append(
            f"Both engines share {best_gpu.name}. ComfyUI rendering may temporarily "
            "slow the LLM while both are using the GPU."
        )
        return Recommendation(
            profile="gpu-both",
            headline=f"Run both the LLM and ComfyUI on {best_gpu.name}.",
            reason=(
                f"{best_gpu.vram_free_mb} MB VRAM is available; both engines need "
                f"about {LLM_VRAM_MB} + {COMFY_VRAM_MB} MB plus "
                f"{VRAM_HEADROOM_MB} MB headroom ({both_required_mb} MB)."
            ),
            llm=_llm_on_gpu(best_gpu),
            image=_image_on_gpu(best_gpu),
            notes=notes,
        )

    split = _best_split(hardware.gpus)
    if split is not None:
        llm_gpu, image_gpu = split
        notes.append(
            "Use separate GPUs to avoid VRAM contention. Start ComfyUI first so it "
            "reserves its device, then KoboldCpp."
        )
        return Recommendation(
            profile="gpu-split",
            headline="Run the LLM and ComfyUI on separate GPUs.",
            reason=(
                "No single GPU fits both engines, but two GPUs have enough available "
                "VRAM to host one engine each."
            ),
            llm=_llm_on_gpu(llm_gpu),
            image=_image_on_gpu(image_gpu),
            notes=notes,
        )

    fits_llm = best_gpu.vram_free_mb >= LLM_VRAM_MB + VRAM_HEADROOM_MB
    fits_image = best_gpu.vram_free_mb >= COMFY_VRAM_MB + VRAM_HEADROOM_MB

    # Image-first is the default for this build: an 8 GB AMD card runs ComfyUI
    # well but cannot hold both engines. A 4B LLM remains responsive on CPU.
    prefer_image = fits_image and (
        PLACEMENT_PRIORITY == "image" or not fits_llm
    )

    if prefer_image:
        if ram_warning:
            notes.append(ram_warning)
        notes.append(
            "ComfyUI (with its Qwen3 text encoder) uses the GPU; the 4B LLM and "
            "the BooruNL tagger stay on CPU. Use the Anima Turbo workflow at "
            "512-1024 px to preserve ComfyUI headroom."
        )
        return Recommendation(
            profile="image-gpu",
            headline=(
                "Run ComfyUI on the GPU and the RP LLM on the CPU."
            ),
            reason=(
                f"{best_gpu.vram_free_mb} MB VRAM fits the combined image stack "
                f"({COMFY_VRAM_MB} MB + {VRAM_HEADROOM_MB} MB headroom) but not the "
                "LLM and ComfyUI together."
            ),
            llm=_llm_on_cpu(),
            image=_image_on_gpu(best_gpu),
            notes=notes,
        )

    if fits_llm:
        notes.append(
            "ComfyUI on CPU is very slow. Set LRS_PRIORITY=image to place ComfyUI "
            "on the GPU and the LLM on the CPU instead."
        )
        return Recommendation(
            profile="llm-gpu",
            headline="Run the LLM on the GPU and ComfyUI on the CPU.",
            reason=(
                f"{best_gpu.vram_free_mb} MB VRAM fits the LLM "
                f"({LLM_VRAM_MB} MB + {VRAM_HEADROOM_MB} MB headroom) but not both "
                f"engines ({both_required_mb} MB)."
            ),
            llm=_llm_on_gpu(best_gpu),
            image=_image_on_cpu(),
            notes=notes,
        )

    if ram_warning:
        notes.append(ram_warning)
    notes.append(
        "Neither engine's VRAM estimate is met on the available GPU; close other "
        "GPU applications or reduce model/image resolution before forcing GPU use."
    )
    return Recommendation(
        profile="cpu-only",
        headline="Run both engines on the CPU.",
        reason=(
            f"The best GPU has {best_gpu.vram_free_mb} MB available, below the "
            f"{LLM_VRAM_MB} MB LLM and {COMFY_VRAM_MB} MB ComfyUI estimates."
        ),
        llm=_llm_on_cpu(),
        image=_image_on_cpu(),
        notes=notes,
    )


def detect_hardware() -> HardwareReport:
    """Collect hardware and produce the recommended engine placement."""
    hardware = collect_hardware()
    return HardwareReport(hardware=hardware, recommendation=recommend_config(hardware))


def format_report(report: HardwareReport) -> str:
    """Render a compact, human-readable CLI report."""
    hardware = report.hardware
    recommendation = report.recommendation
    lines = [
        "=" * 68,
        " Local Roleplay Studio - Hardware Report",
        "=" * 68,
        f"OS           : {hardware.os_name} {hardware.os_version} ({hardware.architecture})",
        f"CPU          : {hardware.cpu_name}",
        f"CPU cores    : {hardware.cpu_cores_physical} physical / "
        f"{hardware.cpu_cores_logical} logical",
        f"RAM          : {hardware.ram_total_mb / 1024:.1f} GB total / "
        f"{hardware.ram_available_mb / 1024:.1f} GB available",
    ]
    if hardware.gpus:
        lines.append("GPUs         :")
        for gpu in hardware.gpus:
            estimate = " (estimated)" if gpu.vram_free_is_estimate else ""
            lines.append(
                f"  [{gpu.index}] {gpu.name} | {gpu.vram_total_mb / 1024:.1f} GB VRAM | "
                f"{gpu.vram_free_mb / 1024:.1f} GB available{estimate} | "
                f"{gpu.accelerator} | {gpu.source}"
            )
    else:
        lines.append("GPUs         : none detected")

    lines.extend(
        [
            "",
            f"Recommendation: {recommendation.headline}",
            f"Profile       : {recommendation.profile}",
            f"LLM           : {_placement_label(recommendation.llm)}",
            f"Image         : {_placement_label(recommendation.image)}",
            f"Why           : {recommendation.reason}",
        ]
    )
    if recommendation.notes:
        lines.append("Notes         :")
        lines.extend(f"  - {note}" for note in recommendation.notes)
    if hardware.warnings:
        lines.append("Warnings      :")
        lines.extend(f"  - {warning}" for warning in hardware.warnings)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    report = detect_hardware()
    arguments = list(argv if argv is not None else sys.argv[1:])
    if "--json" in arguments:
        print(json.dumps(asdict(report), indent=2))
    else:
        print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
