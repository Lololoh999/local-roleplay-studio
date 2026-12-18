"""Build the one-click Windows launcher with PyInstaller (onedir).

Usage::

    py -m pip install -r requirements-build.txt
    py build_launcher.py

The built folder is ``dist/LocalRoleplayLauncher``.  PyInstaller bundles the
manager and its GUI libraries; the FastAPI source, static UI, workflows, and a
clean config are copied alongside the exe so first-run bootstrap can use them.
User data, logs, models, and avatars are never placed in the release folder.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from config_manager import (
    DEFAULT_PORTS,
    PATH_KEYS,
    PROJECT_ROOT,
    default_config,
)


APP_NAME = "LocalRoleplayLauncher"
ROOT = PROJECT_ROOT
DIST_ROOT = ROOT / "dist"
APP_DIR = DIST_ROOT / APP_NAME
BUILD_DIR = ROOT / "build"
SPEC_DIR = BUILD_DIR
WORK_DIR = BUILD_DIR / "work"

COLLECT_ALL_PACKAGES = [
    "customtkinter",
    "webview",
    "huggingface_hub",
    "pystray",
    "pythonnet",
    "clr_loader",
    "psutil",
    "PIL",
]

HIDDEN_IMPORTS = [
    "customtkinter",
    "webview",
    "huggingface_hub",
    "pystray",
    "bootstrap",
    "config_manager",
    "engine_launcher",
    "hf_client",
    "hardware",
    "launcher_ui",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "clr",
    "clr_loader",
]

EXTERNAL_PROJECT_MODULES = [
    "main.py",
    "database.py",
    "comfy_api.py",
    "kobold_api.py",
    "tagger_api.py",
    "hardware.py",
    "qwen_api.py",
    "launcher.py",
    "config_manager.py",
    "engine_launcher.py",
    "hf_client.py",
    "bootstrap.py",
    "launcher_ui.py",
    "model_manager.py",
]

EXTERNAL_REQUIREMENT_FILES = [
    "requirements.txt",
    "requirements-model-manager.txt",
]


def _release_config() -> dict:
    """A clean, machine-independent first-run config."""
    config = default_config()
    config["ui_language"] = "ru"
    config["gpu_backend"] = "auto"
    config["stop_engines_on_studio_close"] = False
    config["minimize_to_tray"] = True
    config["ports"] = dict(DEFAULT_PORTS)
    config["paths"] = {key: "" for key in PATH_KEYS}
    return config


def _write_icon(path: Path) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (8, 8, 248, 248),
        radius=56,
        fill=(30, 64, 175, 255),
    )
    draw.ellipse((72, 52, 184, 164), fill=(255, 255, 255, 255))
    draw.rectangle((96, 144, 160, 208), fill=(255, 255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(
        path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def _pyinstaller_command(
    icon_path: Path | None,
    dist_root: Path = DIST_ROOT,
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        APP_NAME,
        "--distpath",
        str(dist_root),
        "--workpath",
        str(WORK_DIR),
        "--specpath",
        str(SPEC_DIR),
    ]
    if icon_path is not None and icon_path.is_file():
        command.extend(["--icon", str(icon_path)])
    for package in COLLECT_ALL_PACKAGES:
        command.extend(["--collect-all", package])
    for module in HIDDEN_IMPORTS:
        command.extend(["--hidden-import", module])
    command.append(str(ROOT / "model_manager.py"))
    return command


def _copy_external_assets(app_dir: Path = APP_DIR) -> None:
    for name in EXTERNAL_PROJECT_MODULES:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(f"Required project module missing: {source}")
        shutil.copy2(source, app_dir / name)

    for name in EXTERNAL_REQUIREMENT_FILES:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(f"Required requirements file missing: {source}")
        shutil.copy2(source, app_dir / name)

    readme = ROOT / "README.md"
    if readme.is_file():
        shutil.copy2(readme, app_dir / "README.md")

    license_file = ROOT / "LICENSE"
    if license_file.is_file():
        shutil.copy2(license_file, app_dir / "LICENSE")

    workflows = ROOT / "workflows"
    if not (workflows / "default_workflow.json").is_file():
        raise FileNotFoundError("workflows/default_workflow.json is missing")
    shutil.copytree(workflows, app_dir / "workflows", dirs_exist_ok=True)

    static = ROOT / "static"
    if not (static / "index.html").is_file():
        raise FileNotFoundError("static/index.html is missing")
    shutil.copytree(
        static,
        app_dir / "static",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("avatars"),
    )

    config_path = app_dir / "config.json"
    config_path.write_text(
        json.dumps(_release_config(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _verify_release(app_dir: Path = APP_DIR) -> None:
    expected = [
        app_dir / "LocalRoleplayLauncher.exe",
        app_dir / "config.json",
        app_dir / "workflows" / "default_workflow.json",
        app_dir / "static" / "index.html",
        app_dir / "main.py",
        app_dir / "requirements.txt",
        app_dir / "requirements-model-manager.txt",
    ]
    missing = [str(path) for path in expected if not path.exists()]
    if missing:
        raise RuntimeError(
            "Release verification failed; missing:\n  " + "\n  ".join(missing)
        )

    config = json.loads(
        (app_dir / "config.json").read_text(encoding="utf-8")
    )
    if any(str(value).strip() for value in config.get("paths", {}).values()):
        raise RuntimeError("Release config.json must not contain machine paths.")

    forbidden: list[str] = []
    for path in app_dir.rglob("*"):
        if path.is_dir():
            continue
        if path.suffix.casefold() in {".gguf", ".safetensors"}:
            forbidden.append(str(path))
            continue
        relative = path.relative_to(app_dir).as_posix().casefold()
        if (
            relative.startswith("data/")
            or relative.startswith("logs/")
            or relative.startswith("static/avatars/")
        ):
            forbidden.append(str(path))
    for name in ("data", "logs"):
        if (app_dir / name).exists():
            forbidden.append(str(app_dir / name))
    if (app_dir / "static" / "avatars").exists():
        forbidden.append(str(app_dir / "static" / "avatars"))
    if forbidden:
        raise RuntimeError(
            "Release contains forbidden user/binary data:\n  "
            + "\n  ".join(forbidden[:20])
        )


def main(dist_root: Path | None = None) -> int:
    target_dist = dist_root or DIST_ROOT
    app_dir = target_dist / APP_NAME
    try:
        import PyInstaller
    except ImportError:
        print(
            "PyInstaller is not installed. Run:\n"
            "  py -m pip install -r requirements-build.txt",
            file=sys.stderr,
        )
        return 1
    print(f"PyInstaller {getattr(PyInstaller, '__version__', '?')}")

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    target_dist.mkdir(parents=True, exist_ok=True)
    try:
        tempfile.gettempdir()
    except FileNotFoundError:
        fallback_tmp = BUILD_DIR / "tmp"
        fallback_tmp.mkdir(parents=True, exist_ok=True)
        os.environ["TEMP"] = str(fallback_tmp)
        os.environ["TMP"] = str(fallback_tmp)
        os.environ["TMPDIR"] = str(fallback_tmp)
        tempfile.tempdir = str(fallback_tmp)
    # Remove only our own output folder; other dist artifacts are left alone.
    if app_dir.exists():
        shutil.rmtree(app_dir)

    icon_path = BUILD_DIR / "local_roleplay_launcher.ico"
    _write_icon(icon_path)
    print("Building LocalRoleplayLauncher (onedir) ...")
    result = subprocess.run(_pyinstaller_command(icon_path, target_dist), check=False)
    if result.returncode != 0:
        print(
            f"PyInstaller failed with exit code {result.returncode}.",
            file=sys.stderr,
        )
        return result.returncode

    if not app_dir.is_dir():
        print(f"PyInstaller did not create {app_dir}.", file=sys.stderr)
        return 1

    _copy_external_assets(app_dir)
    _verify_release(app_dir)
    total = sum(
        path.stat().st_size for path in app_dir.rglob("*") if path.is_file()
    )
    print("Release ready:")
    print(f"  {app_dir / 'LocalRoleplayLauncher.exe'}")
    print(f"  {app_dir}")
    print(f"  {total / (1024 * 1024):.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
