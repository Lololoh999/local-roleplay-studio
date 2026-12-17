"""Build a single-file Windows installer: dist/LocalRoleplayStudioSetup.exe.

Usage::

    py -m pip install -r requirements-build.txt
    py build_installer.py
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from build_launcher import APP_DIR, BUILD_DIR, DIST_ROOT, ROOT
from build_launcher import main as build_launcher_main

SETUP_NAME = "LocalRoleplayStudioSetup"
PAYLOAD_ZIP = BUILD_DIR / "installer_payload.zip"


def _ensure_temp() -> None:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        tempfile.gettempdir()
    except FileNotFoundError:
        fallback = BUILD_DIR / "tmp"
        fallback.mkdir(parents=True, exist_ok=True)
        os.environ["TEMP"] = str(fallback)
        os.environ["TMP"] = str(fallback)
        os.environ["TMPDIR"] = str(fallback)
        tempfile.tempdir = str(fallback)


def _pack_payload() -> Path:
    if not (APP_DIR / "LocalRoleplayLauncher.exe").is_file():
        raise FileNotFoundError(
            f"{APP_DIR / 'LocalRoleplayLauncher.exe'} not found. Build launcher first."
        )
    print(f"Packing {APP_DIR} -> {PAYLOAD_ZIP} ...")
    with zipfile.ZipFile(
        PAYLOAD_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        for path in sorted(APP_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(APP_DIR).as_posix())
    size_mb = PAYLOAD_ZIP.stat().st_size / (1024 * 1024)
    print(f"Payload packed: {size_mb:.1f} MB")
    return PAYLOAD_ZIP


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Windows Setup EXE")
    parser.add_argument(
        "--skip-launcher-build",
        action="store_true",
        help="Reuse existing dist/LocalRoleplayLauncher instead of rebuilding it",
    )
    args = parser.parse_args(argv)

    _ensure_temp()
    if not args.skip_launcher_build or not (APP_DIR / "LocalRoleplayLauncher.exe").is_file():
        code = build_launcher_main()
        if code != 0:
            return code

    _pack_payload()

    icon_path = BUILD_DIR / "local_roleplay_launcher.ico"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        SETUP_NAME,
        "--distpath",
        str(DIST_ROOT),
        "--workpath",
        str(BUILD_DIR / "setup_work"),
        "--specpath",
        str(BUILD_DIR),
        "--collect-all",
        "customtkinter",
        "--add-data",
        f"{PAYLOAD_ZIP};.",
    ]
    if icon_path.is_file():
        cmd.extend(["--icon", str(icon_path)])
    cmd.append(str(ROOT / "installer_wizard.py"))

    print("Building single-file Windows installer ...")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        return result.returncode

    setup_exe = DIST_ROOT / f"{SETUP_NAME}.exe"
    if not setup_exe.is_file():
        print(f"Expected installer not found: {setup_exe}", file=sys.stderr)
        return 1
    size_mb = setup_exe.stat().st_size / (1024 * 1024)
    print(f"Installer ready: {setup_exe} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
