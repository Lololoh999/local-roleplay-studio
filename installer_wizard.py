"""Standalone Windows Setup Wizard for Local Roleplay Studio.

Compiled by ``build_installer.py`` into ``LocalRoleplayStudioSetup.exe`` with
the ``LocalRoleplayLauncher`` distribution bundled as ``installer_payload.zip``.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

APP_NAME = "Local Roleplay Studio"
APP_VERSION = "0.9.1"
EXE_NAME = "LocalRoleplayLauncher.exe"
UNINSTALL_REG_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LocalRoleplayStudio"
)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

TEXTS = {
    "ru": {
        "title": "Установка Local Roleplay Studio",
        "subtitle": "Локальный ролевой чат с персонажами и генерацией сцен",
        "lang": "Язык",
        "install_dir": "Папка установки",
        "browse": "Обзор",
        "gpu_backend": "Режим GPU (движки KoboldCpp и llama.cpp)",
        "gpu_auto": "auto — определить автоматически (RTX CUDA / AMD Vulkan / CPU)",
        "gpu_cuda": "cuda — NVIDIA GeForce RTX (CUDA 12.4)",
        "gpu_vulkan": "vulkan — AMD Radeon / Intel Arc (Vulkan)",
        "gpu_cpu": "cpu — только процессор (без GPU)",
        "desktop_shortcut": "Создать ярлык на Рабочем столе",
        "start_menu": "Добавить в меню Пуск",
        "launch_after": "Запустить после установки (скачает Python/движки при первом старте)",
        "install_btn": "Установить",
        "installing": "Установка...",
        "close_btn": "Закрыть",
        "ready": "Готово к установке.",
        "extracting": "Распаковка файлов ({done}/{total})...",
        "configuring": "Настройка config.json и деинсталлятора...",
        "shortcuts": "Создание ярлыков...",
        "done": "Установка завершена!",
        "done_msg": "Local Roleplay Studio успешно установлена в:\n{path}",
        "err_title": "Ошибка установки",
        "err_payload": "Пакет установки (installer_payload.zip) не найден.",
        "err_dir": "Выберите доступную папку для установки.",
        "note": "После запуска выберите модели в «Поиск моделей» или укажите свои .gguf в «Настройках». ComfyUI устанавливается отдельно.",
    },
    "en": {
        "title": "Local Roleplay Studio Setup",
        "subtitle": "Local character roleplay chat with scene image generation",
        "lang": "Language",
        "install_dir": "Install folder",
        "browse": "Browse",
        "gpu_backend": "GPU backend (KoboldCpp & llama.cpp engines)",
        "gpu_auto": "auto — auto-detect (RTX CUDA / AMD Vulkan / CPU)",
        "gpu_cuda": "cuda — NVIDIA GeForce RTX (CUDA 12.4)",
        "gpu_vulkan": "vulkan — AMD Radeon / Intel Arc (Vulkan)",
        "gpu_cpu": "cpu — CPU only",
        "desktop_shortcut": "Create Desktop shortcut",
        "start_menu": "Create Start Menu shortcut",
        "launch_after": "Launch after install (downloads Python/engines on first run)",
        "install_btn": "Install",
        "installing": "Installing...",
        "close_btn": "Close",
        "ready": "Ready to install.",
        "extracting": "Extracting files ({done}/{total})...",
        "configuring": "Writing config.json and uninstaller...",
        "shortcuts": "Creating shortcuts...",
        "done": "Installation complete!",
        "done_msg": "Local Roleplay Studio was installed to:\n{path}",
        "err_title": "Installation error",
        "err_payload": "Installer payload (installer_payload.zip) was not found.",
        "err_dir": "Choose a valid installation folder.",
        "note": "After launch, download GGUF models in Model Search or pick existing files in Settings. ComfyUI is installed separately.",
    },
}


def _resource_path(filename: str) -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / filename
    return Path(__file__).resolve().parent / "build" / filename


def _default_install_dir() -> Path:
    local = os.getenv("LOCALAPPDATA")
    if local:
        return Path(local) / "LocalRoleplayStudio"
    return Path.home() / "LocalRoleplayStudio"


def _create_shortcut(target: Path, shortcut_path: Path, work_dir: Path) -> None:
    if os.name != "nt":
        return
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(shortcut_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{str(target).replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(target).replace(chr(39), chr(39)*2)},0'; "
        "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
        check=False,
        timeout=15,
    )


def _write_uninstaller(install_dir: Path, shortcut_paths: list[Path]) -> None:
    uninstaller = install_dir / "uninstall.ps1"
    removed_links = "\n".join(
        f'Remove-Item -LiteralPath "{p}" -Force -ErrorAction SilentlyContinue'
        for p in shortcut_paths
    )
    script = (
        f"$ErrorActionPreference = 'SilentlyContinue'\n"
        f"{removed_links}\n"
        f"Remove-Item -Path 'HKCU:\\{UNINSTALL_REG_KEY}' -Force -ErrorAction SilentlyContinue\n"
        f"Start-Sleep -Milliseconds 300\n"
        f"Remove-Item -LiteralPath '{install_dir}' -Recurse -Force -ErrorAction SilentlyContinue\n"
    )
    uninstaller.write_text(script, encoding="utf-8")

    if os.name == "nt":
        try:
            import winreg

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
                winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
                winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
                winreg.SetValueEx(
                    key,
                    "DisplayIcon",
                    0,
                    winreg.REG_SZ,
                    f"{install_dir / EXE_NAME},0",
                )
                winreg.SetValueEx(
                    key,
                    "UninstallString",
                    0,
                    winreg.REG_SZ,
                    f'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{uninstaller}"',
                )
                winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        except OSError:
            pass


class InstallerApp(ctk.CTk):
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.lang = "ru"
        self.geometry("680x560")
        self.minsize(620, 520)
        self.configure(fg_color="#0f1116")
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._installing = False
        self._widgets: list[tuple[object, str]] = []

        self._build_ui()
        self._apply_lang()
        self.after(100, self._poll_events)

    def _tr(self, key: str, **kwargs: object) -> str:
        text = TEXTS[self.lang].get(key, TEXTS["en"].get(key, key))
        return text.format(**kwargs) if kwargs else text

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 6))
        head.grid_columnconfigure(0, weight=1)

        title_lbl = ctk.CTkLabel(
            head, text="", font=ctk.CTkFont(size=22, weight="bold"), anchor="w"
        )
        title_lbl.grid(row=0, column=0, sticky="w")
        self._widgets.append((title_lbl, "title"))

        sub_lbl = ctk.CTkLabel(head, text="", text_color="#9ea7b8", anchor="w")
        sub_lbl.grid(row=1, column=0, sticky="w")
        self._widgets.append((sub_lbl, "subtitle"))

        self.lang_combo = ctk.CTkComboBox(
            head,
            values=["ru", "en"],
            width=75,
            state="readonly",
            command=self._on_lang,
        )
        self.lang_combo.set(self.lang)
        self.lang_combo.grid(row=0, column=1, sticky="e")

        body = ctk.CTkFrame(self)
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=8)
        body.grid_columnconfigure(0, weight=1)

        dir_lbl = ctk.CTkLabel(body, text="", anchor="w", font=ctk.CTkFont(weight="bold"))
        dir_lbl.grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 4))
        self._widgets.append((dir_lbl, "install_dir"))

        self.dir_entry = ctk.CTkEntry(body)
        self.dir_entry.insert(0, str(_default_install_dir()))
        self.dir_entry.grid(row=1, column=0, sticky="ew", padx=(14, 8), pady=(0, 10))

        self.browse_btn = ctk.CTkButton(body, text="", width=95, command=self._browse)
        self.browse_btn.grid(row=1, column=1, padx=(0, 14), pady=(0, 10))
        self._widgets.append((self.browse_btn, "browse"))

        gpu_lbl = ctk.CTkLabel(body, text="", anchor="w", font=ctk.CTkFont(weight="bold"))
        gpu_lbl.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(4, 4))
        self._widgets.append((gpu_lbl, "gpu_backend"))

        self.gpu_combo = ctk.CTkComboBox(body, values=[], state="readonly")
        self.gpu_combo.grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))

        self.desktop_var = tk.BooleanVar(value=True)
        self.desktop_cb = ctk.CTkCheckBox(body, text="", variable=self.desktop_var)
        self.desktop_cb.grid(row=4, column=0, columnspan=2, sticky="w", padx=14, pady=4)
        self._widgets.append((self.desktop_cb, "desktop_shortcut"))

        self.start_var = tk.BooleanVar(value=True)
        self.start_cb = ctk.CTkCheckBox(body, text="", variable=self.start_var)
        self.start_cb.grid(row=5, column=0, columnspan=2, sticky="w", padx=14, pady=4)
        self._widgets.append((self.start_cb, "start_menu"))

        self.launch_var = tk.BooleanVar(value=True)
        self.launch_cb = ctk.CTkCheckBox(body, text="", variable=self.launch_var)
        self.launch_cb.grid(row=6, column=0, columnspan=2, sticky="w", padx=14, pady=(4, 12))
        self._widgets.append((self.launch_cb, "launch_after"))

        note_lbl = ctk.CTkLabel(
            body,
            text="",
            text_color="#9ea7b8",
            wraplength=590,
            justify="left",
            anchor="w",
        )
        note_lbl.grid(row=7, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))
        self._widgets.append((note_lbl, "note"))

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=20, pady=(6, 18))
        foot.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(foot, text="", text_color="#9ea7b8", anchor="w")
        self.status_lbl.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        self.progress = ctk.CTkProgressBar(foot)
        self.progress.set(0)
        self.progress.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        btns = ctk.CTkFrame(foot, fg_color="transparent")
        btns.grid(row=2, column=0, sticky="e")

        self.close_btn = ctk.CTkButton(
            btns, text="", width=110, fg_color="#2a2f3b", command=self.destroy
        )
        self.close_btn.pack(side="left", padx=(0, 10))
        self._widgets.append((self.close_btn, "close_btn"))

        self.install_btn = ctk.CTkButton(
            btns,
            text="",
            width=160,
            font=ctk.CTkFont(weight="bold"),
            command=self._start_install,
        )
        self.install_btn.pack(side="left")
        self._widgets.append((self.install_btn, "install_btn"))

    def _gpu_options(self) -> list[tuple[str, str]]:
        return [
            ("auto", self._tr("gpu_auto")),
            ("cuda", self._tr("gpu_cuda")),
            ("vulkan", self._tr("gpu_vulkan")),
            ("cpu", self._tr("gpu_cpu")),
        ]

    def _selected_gpu_backend(self) -> str:
        val = self.gpu_combo.get()
        for code, label in self._gpu_options():
            if val == label or val.startswith(f"{code} "):
                return code
        return "auto"

    def _apply_lang(self) -> None:
        self.title(self._tr("title"))
        for w, key in self._widgets:
            w.configure(text=self._tr(key))
        opts = self._gpu_options()
        current_code = self._selected_gpu_backend() if self.gpu_combo.get() else "auto"
        self.gpu_combo.configure(values=[label for _, label in opts])
        for code, label in opts:
            if code == current_code:
                self.gpu_combo.set(label)
                break
        if not self._installing:
            self.status_lbl.configure(text=self._tr("ready"))

    def _on_lang(self, value: str) -> None:
        if value in {"ru", "en"}:
            self.lang = value
            self._apply_lang()

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(
            parent=self,
            title=self._tr("install_dir"),
            initialdir=self.dir_entry.get() or str(_default_install_dir()),
        )
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, chosen)

    def _start_install(self) -> None:
        if self._installing:
            return
        raw_dir = self.dir_entry.get().strip()
        if not raw_dir:
            messagebox.showerror(self._tr("err_title"), self._tr("err_dir"), parent=self)
            return
        payload = _resource_path("installer_payload.zip")
        if not payload.is_file():
            messagebox.showerror(self._tr("err_title"), self._tr("err_payload"), parent=self)
            return

        install_dir = Path(os.path.expandvars(os.path.expanduser(raw_dir))).resolve()
        backend = self._selected_gpu_backend()
        make_desktop = bool(self.desktop_var.get())
        make_start = bool(self.start_var.get())
        launch_after = bool(self.launch_var.get())

        self._installing = True
        self.install_btn.configure(state="disabled", text=self._tr("installing"))
        self.browse_btn.configure(state="disabled")
        self.close_btn.configure(state="disabled")

        def worker() -> None:
            try:
                install_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(payload, "r") as zf:
                    members = [m for m in zf.infolist() if not m.is_dir()]
                    total = max(len(members), 1)
                    for idx, info in enumerate(members, start=1):
                        rel = Path(info.filename)
                        if rel.is_absolute() or ".." in rel.parts:
                            raise RuntimeError(f"Unsafe archive entry: {info.filename}")
                        target = install_dir / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info) as src, target.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        if idx == total or idx % 15 == 0:
                            self.events.put(("progress", (idx, total)))

                self.events.put(("status", "configuring"))
                cfg_path = install_dir / "config.json"
                if cfg_path.is_file():
                    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                else:
                    cfg = {}
                cfg["ui_language"] = self.lang
                cfg["gpu_backend"] = backend
                cfg_path.write_text(
                    json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )

                self.events.put(("status", "shortcuts"))
                exe_path = install_dir / EXE_NAME
                shortcuts: list[Path] = []
                if make_desktop:
                    desktop_lnk = Path.home() / "Desktop" / f"{APP_NAME}.lnk"
                    _create_shortcut(exe_path, desktop_lnk, install_dir)
                    shortcuts.append(desktop_lnk)
                if make_start:
                    appdata = os.getenv("APPDATA")
                    if appdata:
                        start_lnk = (
                            Path(appdata)
                            / "Microsoft"
                            / "Windows"
                            / "Start Menu"
                            / "Programs"
                            / f"{APP_NAME}.lnk"
                        )
                        _create_shortcut(exe_path, start_lnk, install_dir)
                        shortcuts.append(start_lnk)

                _write_uninstaller(install_dir, shortcuts)
                self.events.put(("done", (str(install_dir), str(exe_path), launch_after)))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_events(self) -> None:
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "progress":
                    done, total = data  # type: ignore[misc]
                    self.progress.set(done / total)
                    self.status_lbl.configure(
                        text=self._tr("extracting", done=done, total=total)
                    )
                elif kind == "status":
                    self.status_lbl.configure(text=self._tr(str(data)))
                elif kind == "error":
                    self._installing = False
                    self.install_btn.configure(state="normal", text=self._tr("install_btn"))
                    self.browse_btn.configure(state="normal")
                    self.close_btn.configure(state="normal")
                    messagebox.showerror(self._tr("err_title"), str(data), parent=self)
                elif kind == "done":
                    install_dir, exe_path, launch_after = data  # type: ignore[misc]
                    self._installing = False
                    self.progress.set(1.0)
                    self.status_lbl.configure(text=self._tr("done"))
                    self.close_btn.configure(state="normal")
                    if launch_after and Path(exe_path).is_file():
                        subprocess.Popen([exe_path], cwd=install_dir)
                        self.destroy()
                        return
                    messagebox.showinfo(
                        self._tr("done"),
                        self._tr("done_msg", path=install_dir),
                        parent=self,
                    )
                    self.install_btn.configure(state="normal", text=self._tr("install_btn"))
                    self.browse_btn.configure(state="normal")
        except queue.Empty:
            pass
        self.after(100, self._poll_events)


def main() -> None:
    try:
        tempfile.gettempdir()
    except FileNotFoundError:
        fallback = Path.home() / ".lrs_setup_tmp"
        fallback.mkdir(parents=True, exist_ok=True)
        os.environ["TEMP"] = str(fallback)
        os.environ["TMP"] = str(fallback)
        tempfile.tempdir = str(fallback)
    app = InstallerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
