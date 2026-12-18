"""Build a single-file Windows installer: dist/LocalRoleplayStudioSetup.exe.

Uses Windows's built-in .NET C# compiler (``csc.exe``) when available so the
resulting Setup EXE extracts directly from embedded resources in memory without
requiring a writable ``%TEMP%`` folder at startup.

Usage::

    py -m pip install -r requirements-build.txt
    py build_installer.py
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from build_launcher import APP_NAME, BUILD_DIR, DIST_ROOT, ROOT
from build_launcher import main as build_launcher_main

SETUP_NAME = "LocalRoleplayStudioSetup"
STAGE_DIST = BUILD_DIR / "stage_dist"
STAGE_APP_DIR = STAGE_DIST / APP_NAME
PAYLOAD_ZIP = BUILD_DIR / "installer_payload.zip"


def _ensure_temp() -> Path:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    fallback = BUILD_DIR / "tmp"
    fallback.mkdir(parents=True, exist_ok=True)
    current = os.environ.get("TEMP") or os.environ.get("TMP")
    if current:
        probe = Path(current)
        try:
            probe.mkdir(parents=True, exist_ok=True)
            marker = probe / f".lrs_probe_{os.getpid()}"
            marker.write_text("ok", encoding="utf-8")
            marker.unlink(missing_ok=True)
            return probe
        except OSError:
            pass
    os.environ["TEMP"] = str(fallback)
    os.environ["TMP"] = str(fallback)
    os.environ["TMPDIR"] = str(fallback)
    tempfile.tempdir = str(fallback)
    return fallback


def _pack_payload(app_dir: Path) -> Path:
    if not (app_dir / "LocalRoleplayLauncher.exe").is_file():
        raise FileNotFoundError(
            f"{app_dir / 'LocalRoleplayLauncher.exe'} not found. Build launcher first."
        )
    print(f"Packing {app_dir} -> {PAYLOAD_ZIP} ...")
    with zipfile.ZipFile(
        PAYLOAD_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        for path in sorted(app_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(app_dir).as_posix())
    size_mb = PAYLOAD_ZIP.stat().st_size / (1024 * 1024)
    print(f"Payload packed: {size_mb:.1f} MB")
    return PAYLOAD_ZIP


def _find_csc() -> Path | None:
    if os.name != "nt":
        return None
    candidates = [
        Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which("csc.exe")
    return Path(found) if found else None


def _build_native_csc_installer(csc: Path, setup_exe: Path, icon_path: Path) -> int:
    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    staged_exe = BUILD_DIR / f"{SETUP_NAME}.exe"
    if staged_exe.exists():
        staged_exe.unlink()
    cmd = [
        str(csc),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        f"/out:{staged_exe}",
        "/reference:System.dll",
        "/reference:System.Core.dll",
        "/reference:System.Drawing.dll",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.IO.Compression.dll",
        "/reference:System.IO.Compression.FileSystem.dll",
        "/reference:Microsoft.CSharp.dll",
        f"/resource:{PAYLOAD_ZIP},installer_payload.zip",
    ]
    if icon_path.is_file():
        cmd.append(f"/win32icon:{icon_path}")
    cmd.append(str(ROOT / "installer_wizard.cs"))
    print(f"Compiling native Windows Setup EXE with {csc.name} ...")
    result = subprocess.run(cmd, check=False)
    if result.returncode == 0 and staged_exe.is_file():
        shutil.move(str(staged_exe), str(setup_exe))
    return result.returncode


def _build_pyinstaller_fallback(icon_path: Path) -> int:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--runtime-tmpdir",
        ".",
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
    print("Building PyInstaller fallback Windows installer ...")
    return subprocess.run(cmd, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Windows Setup EXE")
    parser.add_argument(
        "--skip-launcher-build",
        action="store_true",
        help="Reuse existing staged launcher build instead of rebuilding it",
    )
    args = parser.parse_args(argv)

    _ensure_temp()
    if not args.skip_launcher_build or not (STAGE_APP_DIR / "LocalRoleplayLauncher.exe").is_file():
        code = build_launcher_main(dist_root=STAGE_DIST)
        if code != 0:
            return code

    _pack_payload(STAGE_APP_DIR)

    icon_path = BUILD_DIR / "local_roleplay_launcher.ico"
    setup_exe = DIST_ROOT / f"{SETUP_NAME}.exe"
    csc = _find_csc()
    if csc is not None and (ROOT / "installer_wizard.cs").is_file():
        code = _build_native_csc_installer(csc, setup_exe, icon_path)
    else:
        code = _build_pyinstaller_fallback(icon_path)

    if code != 0:
        return code
    if not setup_exe.is_file():
        print(f"Expected installer not found: {setup_exe}", file=sys.stderr)
        return 1
    size_mb = setup_exe.stat().st_size / (1024 * 1024)
    print(f"Installer ready: {setup_exe} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
