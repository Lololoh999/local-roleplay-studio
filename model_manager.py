"""Local AI Model & Engine Manager.

Run with::

    python model_manager.py

The app discovers/downloads GGUF models from Hugging Face and launches the
local inference engines configured in config.json.  It is intentionally
separate from the Local Roleplay Studio modules; only main.py is started as
the FastAPI engine.
"""

from __future__ import annotations

import argparse
import http.client
import importlib.util
import math
import queue
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from config_manager import (
    ENGINE_ORDER,
    PATH_KEYS,
    PROJECT_ROOT,
    ConfigError,
    ConfigManager,
    default_config,
    validate_config,
)
from bootstrap import Bootstrap, is_bootstrapped
from engine_launcher import EngineError, EngineLauncher
from hf_client import (
    HFClient,
    ModelSearchResult,
    RepoGGUFFile,
    format_parameter_count,
)


TARGET_ENGINE_KEYS = {
    "RP LLM": "rp_model",
    "Тэггер промптов": "boorunl_model",
    "Prompt Tagger": "boorunl_model",
    "BooruNL": "boorunl_model",
}
TARGET_ENGINE_LABELS = {
    "rp_model": "RP LLM",
    "boorunl_model": "Prompt Tagger",
}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _install_pystray_compat() -> None:
    """Allow pystray to continue when UIPI blocks its optional filter call."""
    if sys.platform != "win32":
        return
    try:
        from pystray._util import win32 as tray_win32
    except Exception:
        return
    original = tray_win32.ChangeWindowMessageFilterEx
    if getattr(original, "_lrs_compat", False):
        return

    def safe_change_filter(*args: Any, **kwargs: Any) -> Any:
        try:
            return original(*args, **kwargs)
        except OSError:
            # The only use is WM_TASKBARCREATED. Some UIPI/sandboxed
            # environments reject it; the icon still works normally.
            return 0

    safe_change_filter._lrs_compat = True
    tray_win32.ChangeWindowMessageFilterEx = safe_change_filter


TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "Local AI Model & Engine Manager",
        "language_label": "Language",
        "config_error_title": "Configuration error",
        "config_load_error": (
            "Could not load config.json: {error}\n"
            "Defaults will be used. Backup: {backup}"
        ),
        "config_warning": "Configuration warning: {warning}",
        "config_save_error": "Could not save config.json: {error}",
        "port_reassigned": (
            "Port {old} for {engine} is busy; using free port {new}."
        ),
        "port_resolve_error": "Could not check ports: {error}",
        "startup_warning_title": "Startup check",
        "open_studio": "Open Studio",
        "auto_install": "Auto-install",
        "auto_install_running": "Auto-install running...",
        "auto_install_complete": "Auto-install complete.",
        "auto_install_failed_title": "Auto-install error",
        "auto_install_failed": "Auto-install failed: {error}",
        "auto_install_requires_idle": (
            "Stop running engines and close the Studio window before "
            "auto-install."
        ),
        "auto_install_busy_title": "Auto-install",
        "auto_install_busy": "Auto-install is already running.",
        "bootstrap_started": "Auto-install started.",
        "bootstrap_first_run": (
            "First run: installing dependencies and engines..."
        ),
        "auto_install_opening_studio": (
            "Setup complete. Opening Local Roleplay Studio..."
        ),
        "studio_starting": "Starting Studio...",
        "studio_opened": "Studio opened.",
        "studio_error_title": "Studio error",
        "studio_error": "Could not open Local Roleplay Studio: {error}",
        "studio_already_open_title": "Studio",
        "studio_already_open": "The Studio window is already open.",
        "studio_closed": "Studio window closed.",
        "studio_stop_engines": (
            "Studio closed; stopping engines started by the launcher."
        ),
        "studio_fastapi_timeout": (
            "FastAPI did not become ready on port {port}. Check the engine log."
        ),
        "studio_not_installed": (
            "pywebview is not installed. Run Auto-install first."
        ),
        "studio_failed": (
            "The Studio window exited with code {code}. Log: {log}"
        ),
        "studio_launch_failed": (
            "Could not launch the Studio process: {error}"
        ),
        "studio_log_opened": "Studio window opened (PID {pid}).",
        "studio_browser_fallback": (
            "Native WebView failed to start; opened Studio in your browser ({url})."
        ),
        "manager_hidden_to_tray": "Manager minimized to tray.",
        "tray_show_manager": "Show Manager",
        "tray_open_studio": "Open Studio",
        "tray_stop_all": "Stop All",
        "tray_quit": "Quit",
        "tray_unavailable": "Tray icon is unavailable: {error}",
        "stop_engines_on_studio_close": (
            "Stop engines started by the launcher when Studio closes"
        ),
        "minimize_to_tray": "Minimize to tray when closing",
        "tab_search": "Model Search",
        "tab_engines": "Engines",
        "tab_settings": "Settings",
        "nav_home": "Home",
        "nav_engines": "Engines",
        "nav_search": "Models",
        "nav_settings": "Settings",
        "hero_ready": "Studio Ready",
        "hero_running": "Engines Active",
        "hero_summary_idle": "{count} engines configured · Port {port}",
        "hero_summary_active": "{running} of {total} engines running · Port {port}",
        "hero_telemetry": "System load · live",
        "hero_see_engines": "See engines >",
        "dial_title": "GPU placement",
        "dial_desc_auto": "Auto-detects RTX CUDA / AMD Vulkan / CPU",
        "dial_desc_cuda": "Forced NVIDIA RTX (CUDA 12.4)",
        "dial_desc_vulkan": "Forced AMD / Intel (Vulkan)",
        "dial_desc_cpu": "CPU-only inference mode",
        "tiles_title": "Quick engines",
        "tile_on": "ON",
        "tile_off": "OFF",
        "launch_card_title": "Open Studio",
        "launch_card_desc": "Start FastAPI server & open the chat interface.",
        "hw_detecting": "Detecting hardware...",
        "engine_koboldcpp": "KoboldCpp",
        "engine_llama_server": "Prompt Tagger (llama-server)",
        "engine_comfyui": "ComfyUI",
        "engine_fastapi": "FastAPI",
        "engine_rp": "RP LLM",
        "engine_boorunl": "Prompt Tagger",
        "search_header": "Search GGUF models on Hugging Face",
        "search_query": "Search query",
        "search_params": "Parameter range",
        "search_params_placeholder": "e.g. min:0,max:8B",
        "search_language": "Language",
        "search_sort": "Sort",
        "search_button": "Search",
        "search_idle": "Enter a query and click Search.",
        "searching": "Searching Hugging Face...",
        "search_found": "Found {count} model(s).",
        "search_no_results": "No models found.",
        "search_error": "Search failed: {error}",
        "results_header": "Results",
        "col_repo": "Repository",
        "col_downloads": "Downloads",
        "col_likes": "Likes",
        "col_params": "Parameters",
        "col_tags": "Tags",
        "files_header": "GGUF files in repository",
        "files_select_repo": "Select a model to list its GGUF files.",
        "files_loading": "Loading GGUF files...",
        "files_found": "Found {count} GGUF file(s).",
        "files_none": "No .gguf files found.",
        "files_error": "Could not list files: {error}",
        "col_quantization": "Quantization",
        "col_file": "File",
        "target_engine": "Target engine",
        "download_folder": "Download folder",
        "browse": "Browse",
        "download": "Download",
        "download_idle": "Select a .gguf file, then click Download.",
        "download_select_file": "Select a .gguf file first.",
        "downloading_percent": "Downloading: {percent}%",
        "downloading_unknown": "Downloading...",
        "downloaded_to": "Downloaded: {path}",
        "download_error": "Download failed: {error}",
        "assign_title": "Use model",
        "assign_prompt": (
            "Model downloaded:\n{path}\n\nUse it for {engine}?"
        ),
        "assigned_model": "Model path updated for {engine}.",
        "restart_engine_hint": (
            "{engine} is running. Restart it to use the new model."
        ),
        "search_error_title": "Search error",
        "download_error_title": "Download error",
        "engines_header": "Engine control",
        "engine_col_engine": "Engine",
        "engine_col_port": "Port",
        "engine_col_status": "Status",
        "engine_col_actions": "Actions",
        "engine_start": "Start",
        "engine_stop": "Stop",
        "start_all": "Start All",
        "stop_all": "Stop All",
        "status_running": "Running",
        "status_stopped": "Stopped",
        "logs_header": "Log",
        "engine_error_title": "Engine error",
        "engine_error_port_busy": (
            "Port {port} for {engine} is already in use. Free port: {suggestion}."
        ),
        "engine_error_port_busy_no_suggestion": (
            "Port {port} for {engine} is already in use and no free port was "
            "found: {error}"
        ),
        "engine_error_missing_path": (
            "Could not start {engine}: {error}"
        ),
        "engine_error_unsupported": (
            "Unsupported ComfyUI entry point: {error}"
        ),
        "engine_error_fastapi_dependencies": (
            "FastAPI dependency check failed: {error}"
        ),
        "engine_error_start_failed": "Could not start {engine}: {error}",
        "engine_error_stop_failed": "Could not stop {engine}: {error}",
        "engine_error_invalid_port": "Invalid port for {engine}.",
        "engine_error_unknown": "Unknown engine: {engine}.",
        "engine_error_generic": "Engine {engine} error: {error}",
        "engine_action_busy": "Wait for the current engine operation to finish.",
        "engine_busy_title": "Engines busy",
        "exit_title": "Exit",
        "exit_stop_prompt": "Stop running engines before exiting?",
        "exit_download_prompt": "A download is still running. Exit anyway?",
        "exit_bootstrap_prompt": (
            "Auto-install is still running. Exit anyway?"
        ),
        "settings_header": "Configuration",
        "ports_header": "Ports",
        "paths_header": "Executables and models",
        "port_koboldcpp": "KoboldCpp",
        "port_llama_server": "Prompt Tagger (llama-server)",
        "port_comfyui": "ComfyUI",
        "port_fastapi": "FastAPI",
        "gpu_backend_label": "GPU backend",
        "path_koboldcpp_exe": "KoboldCpp (koboldcpp.exe)",
        "path_llama_exe": "llama.cpp (llama.exe)",
        "path_comfyui_path": "ComfyUI (main.py or .bat)",
        "path_rp_model": "RP LLM model (.gguf)",
        "path_boorunl_model": "Prompt Tagger model (.gguf)",
        "save_settings": "Save",
        "settings_saved_title": "Settings",
        "settings_saved": "Settings saved.",
        "settings_save_error": "Could not save config.json: {error}",
        "settings_invalid_title": "Invalid settings",
        "settings_invalid_message": "Check the settings:\n{issues}",
        "settings_invalid_port": (
            "Ports must be integers between 1 and 65535."
        ),
        "settings_note": (
            "Port/path changes apply to engines started after saving. "
            "Restart running engines to apply them."
        ),
        "browse_title": "Select file",
    },
    "ru": {
        "app_title": "Локальный менеджер моделей и движков ИИ",
        "language_label": "Язык",
        "config_error_title": "Ошибка конфигурации",
        "config_load_error": (
            "Не удалось загрузить config.json: {error}\n"
            "Будут использованы настройки по умолчанию. Резервная копия: {backup}"
        ),
        "config_warning": "Предупреждение конфигурации: {warning}",
        "config_save_error": "Не удалось сохранить config.json: {error}",
        "port_reassigned": (
            "Порт {old} для {engine} занят; выбран свободный порт {new}."
        ),
        "port_resolve_error": "Не удалось проверить порты: {error}",
        "startup_warning_title": "Проверка при запуске",
        "open_studio": "Открыть студию",
        "auto_install": "Авто-установка",
        "auto_install_running": "Авто-установка...",
        "auto_install_complete": "Авто-установка завершена.",
        "auto_install_failed_title": "Ошибка авто-установки",
        "auto_install_failed": "Авто-установка не удалась: {error}",
        "auto_install_requires_idle": (
            "Остановите движки и закройте окно студии перед авто-установкой."
        ),
        "auto_install_busy_title": "Авто-установка",
        "auto_install_busy": "Авто-установка уже выполняется.",
        "bootstrap_started": "Авто-установка запущена.",
        "bootstrap_first_run": (
            "Первый запуск: установка зависимостей и движков..."
        ),
        "auto_install_opening_studio": (
            "Установка завершена. Открываю Local Roleplay Studio..."
        ),
        "studio_starting": "Запуск студии...",
        "studio_opened": "Студия открыта.",
        "studio_error_title": "Ошибка студии",
        "studio_error": "Не удалось открыть Local Roleplay Studio: {error}",
        "studio_already_open_title": "Студия",
        "studio_already_open": "Окно студии уже открыто.",
        "studio_closed": "Окно студии закрыто.",
        "studio_stop_engines": (
            "Студия закрыта; движки, запущенные лаунчером, останавливаются."
        ),
        "studio_fastapi_timeout": (
            "FastAPI не запустился на порту {port}. Проверьте журнал движков."
        ),
        "studio_not_installed": (
            "pywebview не установлен. Сначала выполните авто-установку."
        ),
        "studio_failed": (
            "Окно студии завершилось с ошибкой (код {code}). Журнал: {log}"
        ),
        "studio_launch_failed": (
            "Не удалось запустить процесс студии: {error}"
        ),
        "studio_log_opened": "Окно студии открыто (PID {pid}).",
        "studio_browser_fallback": (
            "Встроенный WebView не запустился; студия открыта в браузере ({url})."
        ),
        "manager_hidden_to_tray": "Менеджер свёрнут в трей.",
        "tray_show_manager": "Показать менеджер",
        "tray_open_studio": "Открыть студию",
        "tray_stop_all": "Остановить все",
        "tray_quit": "Выход",
        "tray_unavailable": "Трей недоступен: {error}",
        "stop_engines_on_studio_close": (
            "Останавливать движки лаунчера при закрытии студии"
        ),
        "minimize_to_tray": "Сворачивать в трей при закрытии",
        "tab_search": "Поиск моделей",
        "tab_engines": "Движки",
        "tab_settings": "Настройки",
        "nav_home": "Главная",
        "nav_engines": "Движки",
        "nav_search": "Модели",
        "nav_settings": "Настройки",
        "hero_ready": "Студия готова",
        "hero_running": "Движки активны",
        "hero_summary_idle": "Настроено движков: {count} · Порт {port}",
        "hero_summary_active": "Работает {running} из {total} движков · Порт {port}",
        "hero_telemetry": "Нагрузка системы · live",
        "hero_see_engines": "К движкам >",
        "dial_title": "Режим GPU",
        "dial_desc_auto": "Автовыбор: RTX CUDA / AMD Vulkan / CPU",
        "dial_desc_cuda": "Принудительно NVIDIA RTX (CUDA 12.4)",
        "dial_desc_vulkan": "Принудительно AMD / Intel (Vulkan)",
        "dial_desc_cpu": "Только процессор (без GPU)",
        "tiles_title": "Движки",
        "tile_on": "ВКЛ",
        "tile_off": "ВЫКЛ",
        "launch_card_title": "Открыть студию",
        "launch_card_desc": "Запустить FastAPI и открыть веб-чат.",
        "hw_detecting": "Определение железа...",
        "engine_koboldcpp": "KoboldCpp",
        "engine_llama_server": "Тэггер промптов (llama-server)",
        "engine_comfyui": "ComfyUI",
        "engine_fastapi": "FastAPI",
        "engine_rp": "RP LLM",
        "engine_boorunl": "Тэггер промптов",
        "search_header": "Поиск GGUF-моделей на Hugging Face",
        "search_query": "Поисковый запрос",
        "search_params": "Диапазон параметров",
        "search_params_placeholder": "например, min:0,max:8B",
        "search_language": "Язык",
        "search_sort": "Сортировка",
        "search_button": "Искать",
        "search_idle": "Введите запрос и нажмите «Искать».",
        "searching": "Идёт поиск на Hugging Face...",
        "search_found": "Найдено моделей: {count}.",
        "search_no_results": "Модели не найдены.",
        "search_error": "Ошибка поиска: {error}",
        "results_header": "Результаты",
        "col_repo": "Репозиторий",
        "col_downloads": "Скачивания",
        "col_likes": "Лайки",
        "col_params": "Параметры",
        "col_tags": "Теги",
        "files_header": "GGUF-файлы репозитория",
        "files_select_repo": "Выберите модель, чтобы увидеть GGUF-файлы.",
        "files_loading": "Загрузка списка GGUF-файлов...",
        "files_found": "Найдено GGUF-файлов: {count}.",
        "files_none": "GGUF-файлы не найдены.",
        "files_error": "Не удалось получить список файлов: {error}",
        "col_quantization": "Квантизация",
        "col_file": "Файл",
        "target_engine": "Целевой движок",
        "download_folder": "Папка загрузки",
        "browse": "Обзор",
        "download": "Скачать",
        "download_idle": "Выберите .gguf-файл и нажмите «Скачать».",
        "download_select_file": "Сначала выберите .gguf-файл.",
        "downloading_percent": "Загрузка: {percent}%",
        "downloading_unknown": "Загрузка...",
        "downloaded_to": "Сохранено: {path}",
        "download_error": "Ошибка загрузки: {error}",
        "assign_title": "Назначить модель",
        "assign_prompt": (
            "Модель скачана:\n{path}\n\nНазначить её для {engine}?"
        ),
        "assigned_model": "Путь модели для {engine} обновлён.",
        "restart_engine_hint": (
            "{engine} уже запущен. Перезапустите его, чтобы использовать "
            "новую модель."
        ),
        "search_error_title": "Ошибка поиска",
        "download_error_title": "Ошибка загрузки",
        "engines_header": "Управление движками",
        "engine_col_engine": "Движок",
        "engine_col_port": "Порт",
        "engine_col_status": "Статус",
        "engine_col_actions": "Управление",
        "engine_start": "Запустить",
        "engine_stop": "Остановить",
        "start_all": "Запустить все",
        "stop_all": "Остановить все",
        "status_running": "Запущен",
        "status_stopped": "Остановлен",
        "logs_header": "Журнал",
        "engine_error_title": "Ошибка движка",
        "engine_error_port_busy": (
            "Порт {port} для {engine} занят. Свободный порт: {suggestion}."
        ),
        "engine_error_port_busy_no_suggestion": (
            "Порт {port} для {engine} занят, свободный порт найти не удалось: "
            "{error}"
        ),
        "engine_error_missing_path": (
            "Не удалось запустить {engine}: {error}"
        ),
        "engine_error_unsupported": (
            "Неподдерживаемая точка входа ComfyUI: {error}"
        ),
        "engine_error_fastapi_dependencies": (
            "Проверка зависимостей FastAPI не пройдена: {error}"
        ),
        "engine_error_start_failed": "Не удалось запустить {engine}: {error}",
        "engine_error_stop_failed": "Не удалось остановить {engine}: {error}",
        "engine_error_invalid_port": "Некорректный порт для {engine}.",
        "engine_error_unknown": "Неизвестный движок: {engine}.",
        "engine_error_generic": "Ошибка {engine}: {error}",
        "engine_action_busy": (
            "Дождитесь завершения текущей операции с движками."
        ),
        "engine_busy_title": "Движки заняты",
        "exit_title": "Выход",
        "exit_stop_prompt": "Остановить запущенные движки перед выходом?",
        "exit_download_prompt": "Загрузка ещё выполняется. Выйти всё равно?",
        "exit_bootstrap_prompt": (
            "Авто-установка ещё выполняется. Выйти всё равно?"
        ),
        "settings_header": "Конфигурация",
        "ports_header": "Порты",
        "paths_header": "Исполняемые файлы и модели",
        "port_koboldcpp": "KoboldCpp",
        "port_llama_server": "Тэггер (llama-server)",
        "port_comfyui": "ComfyUI",
        "port_fastapi": "FastAPI",
        "gpu_backend_label": "GPU-бэкенд",
        "path_koboldcpp_exe": "KoboldCpp (koboldcpp.exe)",
        "path_llama_exe": "llama.cpp (llama.exe)",
        "path_comfyui_path": "ComfyUI (main.py или .bat)",
        "path_rp_model": "Модель RP LLM (.gguf)",
        "path_boorunl_model": "Модель тэггера (.gguf)",
        "save_settings": "Сохранить",
        "settings_saved_title": "Настройки",
        "settings_saved": "Настройки сохранены.",
        "settings_save_error": "Не удалось сохранить config.json: {error}",
        "settings_invalid_title": "Некорректные настройки",
        "settings_invalid_message": "Проверьте настройки:\n{issues}",
        "settings_invalid_port": (
            "Порты должны быть целыми числами от 1 до 65535."
        ),
        "settings_note": (
            "Изменения портов и путей применяются к движкам, запущенным "
            "после сохранения. Перезапустите работающие движки."
        ),
        "browse_title": "Выберите файл",
    },
}


class ModelManagerApp(ctk.CTk):
    """The Tkinter/CustomTkinter desktop window."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("Local Roleplay Studio")
        self.geometry("1280x840")
        self.minsize(1100, 740)
        self.configure(fg_color="#080c0a")

        self.language = "ru"
        self.config_manager = ConfigManager(config_path)
        self._startup_messages: list[str] = []
        self._load_initial_config()

        self.hf_client = HFClient()
        self.engine_launcher = EngineLauncher(
            lambda: self.config_manager.data,
            project_root=PROJECT_ROOT,
        )
        self.ui_queue: queue.Queue[tuple[Any, ...]] = queue.Queue()

        self._i18n_widgets: list[tuple[Any, str]] = []
        self._status_labels: dict[str, ctk.CTkLabel] = {}
        self._status_state: dict[str, tuple[str, dict[str, Any]]] = {}
        self._tab_names: dict[str, str] = {}
        self._tab_frames: dict[str, ctk.CTkFrame] = {}

        self._searching = False
        self._download_active = False
        self._engine_action_busy = False
        self._progress_indeterminate = False

        self._search_results: dict[str, ModelSearchResult] = {}
        self._repo_files: dict[str, RepoGGUFFile] = {}
        self._selected_repo: str | None = None
        self._selected_file: str | None = None
        self._file_request_repo: str | None = None
        self._bootstrap_active = False
        self._bootstrap_auto_open = False
        self._studio_busy = False
        self._studio_process: subprocess.Popen[bytes] | None = None
        self._studio_log_path: Path | None = None
        self._quitting = False
        self._tray_icon: Any = None
        self._tray_active = False
        self._tray_menu: Any = None
        self._action_status: tuple[str, dict[str, Any]] | None = None
        self._active_page = "home"
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._tile_frames: dict[str, ctk.CTkFrame] = {}
        self._tile_state_labels: dict[str, ctk.CTkLabel] = {}
        self._tile_port_labels: dict[str, ctk.CTkLabel] = {}
        self._dial_pills: dict[str, ctk.CTkButton] = {}
        self._hw_summary_text = ""
        self._anim_phase = 0.0
        self._cpu_history: deque[float] = deque([12.0] * 28, maxlen=28)
        self._ram_history: deque[float] = deque([38.0] * 28, maxlen=28)
        self._last_telemetry_at = 0.0

        self._configure_styles()
        self._build_ui()
        self._populate_settings()
        self._apply_language()
        self._update_download_button_state()
        self._refresh_action_controls()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._drain_events)
        self.after(1000, self._poll_engine_statuses)
        self.after(250, self._show_startup_messages)
        self.after(80, self._animate_dashboard)
        self._probe_hardware_bg()
        self._start_tray()

    # ------------------------------------------------------------------
    # Config and language
    # ------------------------------------------------------------------
    def _load_initial_config(self) -> None:
        load_error: ConfigError | None = None
        backup = "-"
        try:
            self.config_manager.load()
        except ConfigError as exc:
            load_error = exc
            if self.config_manager.path.exists():
                backup_path = self.config_manager.path.with_name(
                    self.config_manager.path.name + ".bak"
                )
                try:
                    shutil.copy2(self.config_manager.path, backup_path)
                    backup = str(backup_path)
                except OSError:
                    backup = "-"
            self.config_manager.data = default_config()

        self.language = str(
            self.config_manager.data.get("ui_language", "ru")
        ).casefold()
        if self.language not in {"ru", "en"}:
            self.language = "ru"

        if load_error is not None:
            self._startup_messages.append(
                self._tr(
                    "config_load_error",
                    error=str(load_error),
                    backup=backup,
                )
            )
        for warning in self.config_manager.warnings:
            self._startup_messages.append(
                self._tr("config_warning", warning=warning)
            )

        config_needs_save = (
            load_error is not None or bool(self.config_manager.warnings)
        )
        try:
            changes = self.config_manager.reconcile_ports()
        except ConfigError as exc:
            changes = []
            self._startup_messages.append(
                self._tr("port_resolve_error", error=str(exc))
            )
        for change in changes:
            self._startup_messages.append(
                self._tr(
                    "port_reassigned",
                    engine=self._engine_label(change.engine),
                    old=change.old_port,
                    new=change.new_port,
                )
            )
        if changes or config_needs_save:
            try:
                self.config_manager.save()
            except ConfigError as exc:
                self._startup_messages.append(
                    self._tr("config_save_error", error=str(exc))
                )

    def _tr(self, key: str, **kwargs: Any) -> str:
        language_table = TEXTS.get(self.language, TEXTS["en"])
        template = language_table.get(key, TEXTS["en"].get(key, key))
        try:
            return template.format(**kwargs)
        except (KeyError, ValueError):
            return template

    def _engine_label(self, engine: str) -> str:
        return self._tr(f"engine_{engine}")

    def _apply_language(self) -> None:
        self.title(self._tr("app_title"))
        for widget, key in self._i18n_widgets:
            try:
                widget.configure(text=self._tr(key))
            except Exception:
                pass

        for tab_key, button in self._nav_buttons.items():
            key_name = f"nav_{tab_key}"
            try:
                button.configure(text=self._tr(key_name))
            except Exception:
                pass

        if hasattr(self, "dial_mode_desc"):
            backend = str(
                self.config_manager.data.get("gpu_backend", "auto")
            ).casefold()
            desc_key = f"dial_desc_{backend}" if backend in {"auto", "cuda", "vulkan", "cpu"} else "dial_desc_auto"
            self.dial_mode_desc.configure(text=self._tr(desc_key))

        result_headings = {
            "repo": "col_repo",
            "downloads": "col_downloads",
            "likes": "col_likes",
            "params": "col_params",
            "tags": "col_tags",
        }
        for column, key in result_headings.items():
            self.results_tree.heading(column, text=self._tr(key))
        self.files_tree.heading(
            "quantization", text=self._tr("col_quantization")
        )
        self.files_tree.heading("filename", text=self._tr("col_file"))

        for name, (key, kwargs) in self._status_state.items():
            label = self._status_labels.get(name)
            if label is not None:
                label.configure(text=self._tr(key, **kwargs))

        target_label = self._target_label_for_selection()
        self.target_engine_combo.configure(
            values=[self._tr("engine_rp"), self._tr("engine_boorunl")]
        )
        self.target_engine_combo.set(self._tr(target_label))
        self._refresh_engine_statuses()
        self._render_action_status()
        self._refresh_tray_menu()

    def _target_label_for_selection(self) -> str:
        current = self.target_engine_combo.get()
        path_key = TARGET_ENGINE_KEYS.get(current, "rp_model")
        return (
            "engine_rp"
            if path_key == "rp_model"
            else "engine_boorunl"
        )

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("default")
        except tk.TclError:
            pass
        style.configure(
            "Manager.Treeview",
            background="#0d1411",
            fieldbackground="#0d1411",
            foreground="#e6f2ec",
            borderwidth=0,
            rowheight=26,
        )
        style.map(
            "Manager.Treeview",
            background=[("selected", "#194a34")],
            foreground=[("selected", "#ffffff")],
        )
        style.configure(
            "Manager.Treeview.Heading",
            background="#13201b",
            foreground="#a7c4b5",
            relief="flat",
        )
        style.map(
            "Manager.Treeview.Heading",
            background=[("active", "#1b2e26")],
        )

    def _add_label(
        self, parent: Any, key: str, **kwargs: Any
    ) -> ctk.CTkLabel:
        label = ctk.CTkLabel(parent, text=self._tr(key), **kwargs)
        self._i18n_widgets.append((label, key))
        return label

    def _add_button(
        self,
        parent: Any,
        key: str,
        command: Callable[[], Any],
        **kwargs: Any,
    ) -> ctk.CTkButton:
        button = ctk.CTkButton(
            parent, text=self._tr(key), command=command, **kwargs
        )
        self._i18n_widgets.append((button, key))
        return button

    def _add_checkbox(
        self,
        parent: Any,
        key: str,
        variable: Any,
        **kwargs: Any,
    ) -> ctk.CTkCheckBox:
        checkbox = ctk.CTkCheckBox(
            parent,
            text=self._tr(key),
            variable=variable,
            **kwargs,
        )
        self._i18n_widgets.append((checkbox, key))
        return checkbox

    def _make_status_label(
        self, parent: Any, name: str
    ) -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            parent,
            text="",
            anchor="w",
            justify="left",
            wraplength=1050,
            text_color="#9ea7b8",
        )
        self._status_labels[name] = label
        return label

    def _set_status(self, name: str, key: str, **kwargs: Any) -> None:
        self._status_state[name] = (key, kwargs)
        label = self._status_labels.get(name)
        if label is not None:
            label.configure(text=self._tr(key, **kwargs))

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Left vertical navigation rail (ABA-inspired)
        rail = ctk.CTkFrame(
            self,
            width=84,
            corner_radius=0,
            fg_color="#0b100e",
            border_width=1,
            border_color="#16221d",
        )
        rail.grid(row=0, column=0, sticky="nsew")
        rail.grid_propagate(False)
        rail.grid_rowconfigure(5, weight=1)

        brand_badge = ctk.CTkLabel(
            rail,
            text="✦",
            width=44,
            height=44,
            corner_radius=13,
            fg_color="#143829",
            text_color="#4ade80",
            font=ctk.CTkFont(size=20, weight="bold"),
        )
        brand_badge.grid(row=0, column=0, padx=20, pady=(18, 22))

        nav_items = [
            ("home", "⌂", "nav_home"),
            ("engines", "⚡", "nav_engines"),
            ("search", "◎", "nav_search"),
            ("settings", "⚙", "nav_settings"),
        ]
        for idx, (page_key, icon_glyph, i18n_key) in enumerate(nav_items, start=1):
            btn = ctk.CTkButton(
                rail,
                text=self._tr(i18n_key),
                width=68,
                height=52,
                corner_radius=12,
                fg_color="transparent",
                hover_color="#14221c",
                text_color="#7e9489",
                font=ctk.CTkFont(size=11, weight="bold"),
                compound="top",
                command=lambda k=page_key: self._select_page(k),
            )
            # Subtle icon prefix via label inside or concise glyph+label
            btn.configure(text=f"{icon_glyph}\n{self._tr(i18n_key)}")
            btn.grid(row=idx, column=0, padx=8, pady=5)
            self._nav_buttons[page_key] = btn

        bottom_rail = ctk.CTkFrame(rail, fg_color="transparent")
        bottom_rail.grid(row=6, column=0, sticky="s", pady=(8, 16))
        self.language_combo = ctk.CTkComboBox(
            bottom_rail,
            values=["ru", "en"],
            width=64,
            height=26,
            fg_color="#121b17",
            border_color="#1f3129",
            button_color="#1a2c24",
            state="readonly",
            command=self._on_language_change,
        )
        self.language_combo.set(self.language)
        self.language_combo.pack(pady=(0, 8))

        ver_row = ctk.CTkFrame(bottom_rail, fg_color="transparent")
        ver_row.pack()
        ctk.CTkLabel(
            ver_row,
            text="●",
            text_color="#4ade80",
            font=ctk.CTkFont(size=10),
        ).pack(side="left", padx=(0, 4))
        ctk.CTkLabel(
            ver_row,
            text="v0.9.1",
            text_color="#677c72",
            font=ctk.CTkFont(size=10),
        ).pack(side="left")

        # Main stacked page host
        content_host = ctk.CTkFrame(self, fg_color="#080c0a", corner_radius=0)
        content_host.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        content_host.grid_columnconfigure(0, weight=1)
        content_host.grid_rowconfigure(0, weight=1)

        for page_key in ("home", "search", "engines", "settings"):
            frame = ctk.CTkFrame(
                content_host,
                fg_color="#080c0a",
                corner_radius=0,
            )
            frame.grid(row=0, column=0, sticky="nsew", padx=16, pady=14)
            self._tab_frames[page_key] = frame
            self._tab_names[page_key] = page_key

        self._build_home_page(self._tab_frames["home"])
        self._build_search_tab(self._tab_frames["search"])
        self._build_engines_tab(self._tab_frames["engines"])
        self._build_settings_tab(self._tab_frames["settings"])
        self._select_page("home")

    def _select_page(self, page_key: str) -> None:
        frame = self._tab_frames.get(page_key)
        if frame is None:
            return
        self._active_page = page_key
        frame.tkraise()
        for key, btn in self._nav_buttons.items():
            active = key == page_key
            btn.configure(
                fg_color="#143225" if active else "transparent",
                text_color="#6ee7b7" if active else "#7e9489",
            )

    def _build_home_page(self, frame: ctk.CTkFrame) -> None:
        frame.grid_columnconfigure(0, weight=3)
        frame.grid_columnconfigure(1, weight=0)
        frame.grid_rowconfigure(0, weight=1)

        # Left Hero Column
        left_col = ctk.CTkFrame(frame, fg_color="transparent")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left_col.grid_columnconfigure(0, weight=1)
        left_col.grid_rowconfigure(1, weight=1)

        # Top Hero Status Bar
        hero_top = ctk.CTkFrame(left_col, fg_color="transparent")
        hero_top.grid(row=0, column=0, sticky="ew", pady=(2, 8))
        hero_top.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(hero_top, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="w")
        self.hero_dot = ctk.CTkLabel(
            title_row,
            text="●",
            text_color="#4ade80",
            font=ctk.CTkFont(size=22),
        )
        self.hero_dot.pack(side="left", padx=(0, 10))
        self.hero_title_label = ctk.CTkLabel(
            title_row,
            text=self._tr("hero_ready"),
            font=ctk.CTkFont(size=34, weight="bold"),
            text_color="#f2faf6",
        )
        self.hero_title_label.pack(side="left")

        sub_row = ctk.CTkFrame(hero_top, fg_color="transparent")
        sub_row.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        sub_row.grid_columnconfigure(0, weight=1)
        self.hero_subtitle_label = ctk.CTkLabel(
            sub_row,
            text=self._tr("hw_detecting"),
            text_color="#a3b8ae",
            font=ctk.CTkFont(size=13),
            anchor="w",
        )
        self.hero_subtitle_label.grid(row=0, column=0, sticky="w")

        self.auto_install_button = self._add_button(
            hero_top,
            "auto_install",
            self._start_auto_install,
            width=170,
            height=38,
            corner_radius=12,
            fg_color="#121b17",
            hover_color="#1a2c24",
            border_width=1,
            border_color="#23382e",
            text_color="#c6dfd2",
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.auto_install_button.grid(row=0, column=1, rowspan=2, sticky="e")

        # Animated Radar / Network Canvas
        radar_card = ctk.CTkFrame(
            left_col,
            fg_color="#090e0c",
            border_width=1,
            border_color="#182620",
            corner_radius=18,
        )
        radar_card.grid(row=1, column=0, sticky="nsew", pady=(2, 12))
        radar_card.grid_columnconfigure(0, weight=1)
        radar_card.grid_rowconfigure(0, weight=1)
        self.radar_canvas = tk.Canvas(
            radar_card,
            bg="#090e0c",
            highlightthickness=0,
        )
        self.radar_canvas.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        # Bottom Live Telemetry Sparkline Card
        spark_card = ctk.CTkFrame(
            left_col,
            fg_color="#101714",
            border_width=1,
            border_color="#1b2923",
            corner_radius=18,
            height=155,
        )
        spark_card.grid(row=2, column=0, sticky="ew")
        spark_card.grid_propagate(False)
        spark_card.grid_columnconfigure(0, weight=1)
        spark_card.grid_rowconfigure(1, weight=1)

        spark_head = ctk.CTkFrame(spark_card, fg_color="transparent")
        spark_head.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 2))
        spark_head.grid_columnconfigure(0, weight=1)
        self._add_label(
            spark_head,
            "hero_telemetry",
            text_color="#9db5aa",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.telemetry_readout = ctk.CTkLabel(
            spark_head,
            text="CPU 0%  ·  RAM 0%",
            text_color="#6ee7b7",
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.telemetry_readout.grid(row=0, column=1, padx=(0, 12))
        see_btn = self._add_button(
            spark_head,
            "hero_see_engines",
            lambda: self._select_page("engines"),
            width=105,
            height=24,
            fg_color="transparent",
            hover_color="#182721",
            text_color="#8ab3a0",
            font=ctk.CTkFont(size=11),
        )
        see_btn.grid(row=0, column=2, sticky="e")

        self.spark_canvas = tk.Canvas(
            spark_card,
            bg="#101714",
            highlightthickness=0,
            height=105,
        )
        self.spark_canvas.grid(
            row=1, column=0, sticky="nsew", padx=12, pady=(0, 10)
        )

        # Right Bento Column (3 stacked ABA cards)
        right_col = ctk.CTkFrame(frame, fg_color="transparent", width=310)
        right_col.grid(row=0, column=1, sticky="ns")
        right_col.grid_propagate(False)
        right_col.grid_columnconfigure(0, weight=1)
        right_col.grid_rowconfigure(0, weight=1)
        right_col.grid_rowconfigure(1, weight=0)
        right_col.grid_rowconfigure(2, weight=0)

        # Card 1: Rotary GPU Placement Dial
        dial_card = ctk.CTkFrame(
            right_col,
            fg_color="#101714",
            border_width=1,
            border_color="#1b2923",
            corner_radius=18,
        )
        dial_card.grid(row=0, column=0, sticky="nsew", pady=(0, 12))
        dial_card.grid_columnconfigure(0, weight=1)

        self._add_label(
            dial_card,
            "dial_title",
            text_color="#9db5aa",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 0))

        self.dial_canvas = tk.Canvas(
            dial_card,
            bg="#101714",
            highlightthickness=0,
            height=158,
            width=260,
        )
        self.dial_canvas.grid(row=1, column=0, pady=(2, 0))

        self.dial_mode_title = ctk.CTkLabel(
            dial_card,
            text="AUTO",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#f2faf6",
        )
        self.dial_mode_title.grid(row=2, column=0, pady=(0, 2))

        self.dial_mode_desc = ctk.CTkLabel(
            dial_card,
            text=self._tr("dial_desc_auto"),
            text_color="#7e9489",
            font=ctk.CTkFont(size=11),
            wraplength=265,
        )
        self.dial_mode_desc.grid(row=3, column=0, padx=14, pady=(0, 8))

        pills_row = ctk.CTkFrame(dial_card, fg_color="transparent")
        pills_row.grid(row=4, column=0, pady=(0, 12))
        for mode in ("auto", "cuda", "vulkan", "cpu"):
            pill = ctk.CTkButton(
                pills_row,
                text=mode.upper(),
                width=58,
                height=26,
                corner_radius=8,
                font=ctk.CTkFont(size=10, weight="bold"),
                command=lambda m=mode: self._on_dial_backend(m),
            )
            pill.pack(side="left", padx=3)
            self._dial_pills[mode] = pill

        # Card 2: 3 Quick-Toggle Engine Tiles
        tiles_card = ctk.CTkFrame(
            right_col,
            fg_color="#101714",
            border_width=1,
            border_color="#1b2923",
            corner_radius=18,
        )
        tiles_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        tiles_card.grid_columnconfigure((0, 1, 2), weight=1)

        self._add_label(
            tiles_card,
            "tiles_title",
            text_color="#9db5aa",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(12, 8))

        tile_defs = [
            ("koboldcpp", "Kobold", "🧠"),
            ("llama_server", "Tagger", "🏷"),
            ("comfyui", "ComfyUI", "🎨"),
        ]
        for idx, (eng_key, short_name, glyph) in enumerate(tile_defs):
            tile = ctk.CTkFrame(
                tiles_card,
                fg_color="#161f1b",
                border_width=1,
                border_color="#23342c",
                corner_radius=14,
                height=112,
                cursor="hand2",
            )
            tile.grid(row=1, column=idx, sticky="nsew", padx=(12 if idx == 0 else 4, 12 if idx == 2 else 4), pady=(0, 14))
            tile.grid_propagate(False)
            tile.grid_columnconfigure(0, weight=1)

            icon_lbl = ctk.CTkLabel(
                tile, text=glyph, font=ctk.CTkFont(size=20), text_color="#b8d8c8"
            )
            icon_lbl.grid(row=0, column=0, pady=(12, 2))
            state_lbl = ctk.CTkLabel(
                tile,
                text="OFF",
                font=ctk.CTkFont(size=16, weight="bold"),
                text_color="#d5e5dc",
            )
            state_lbl.grid(row=1, column=0)
            name_lbl = ctk.CTkLabel(
                tile,
                text=short_name,
                font=ctk.CTkFont(size=10),
                text_color="#7e9489",
            )
            name_lbl.grid(row=2, column=0, pady=(0, 8))

            for w in (tile, icon_lbl, state_lbl, name_lbl):
                w.bind("<Button-1>", lambda _e, k=eng_key: self._on_tile_toggle(k))

            self._tile_frames[eng_key] = tile
            self._tile_state_labels[eng_key] = state_lbl
            self._tile_port_labels[eng_key] = name_lbl

        # Card 3: Open Studio Launch Card with Play circle
        launch_card = ctk.CTkFrame(
            right_col,
            fg_color="#101714",
            border_width=1,
            border_color="#1b2923",
            corner_radius=18,
            height=178,
        )
        launch_card.grid(row=2, column=0, sticky="ew")
        launch_card.grid_propagate(False)
        launch_card.grid_columnconfigure(0, weight=1)
        launch_card.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            launch_card,
            text="✦",
            font=ctk.CTkFont(size=22),
            text_color="#6ee7b7",
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))

        self._add_label(
            launch_card,
            "launch_card_title",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color="#f2faf6",
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=16)

        self._add_label(
            launch_card,
            "launch_card_desc",
            font=ctk.CTkFont(size=12),
            text_color="#89a195",
            wraplength=195,
            justify="left",
            anchor="w",
        ).grid(row=2, column=0, sticky="nw", padx=16, pady=(4, 0))

        self.action_status_label = ctk.CTkLabel(
            launch_card,
            text="",
            anchor="w",
            text_color="#6ee7b7",
            font=ctk.CTkFont(size=11),
            wraplength=200,
        )
        self.action_status_label.grid(
            row=3, column=0, sticky="sw", padx=16, pady=(0, 12)
        )

        self.open_studio_button = ctk.CTkButton(
            launch_card,
            text="▶",
            width=54,
            height=54,
            corner_radius=27,
            fg_color="#8ed8f8",
            hover_color="#a9e4fc",
            text_color="#07120e",
            font=ctk.CTkFont(size=20, weight="bold"),
            command=self._open_studio,
        )
        self.open_studio_button.place(relx=1.0, rely=1.0, x=-16, y=-16, anchor="se")

    def _probe_hardware_bg(self) -> None:
        def worker() -> None:
            try:
                from hardware import detect_hardware

                report = detect_hardware()
                gpu = (
                    report.hardware.gpus[0].name
                    if report.hardware.gpus
                    else "CPU"
                )
                profile = report.recommendation.profile
                summary = f"{gpu} · {profile}"
            except Exception:
                summary = ""
            self.ui_queue.put(("hw_summary", summary))

        threading.Thread(target=worker, daemon=True).start()

    def _on_dial_backend(self, mode: str) -> None:
        if mode not in {"auto", "cuda", "vulkan", "cpu"}:
            return
        self.config_manager.data["gpu_backend"] = mode
        if hasattr(self, "gpu_backend_combo"):
            self.gpu_backend_combo.set(mode)
        try:
            self.config_manager.save()
        except ConfigError:
            pass
        self._apply_language()

    def _on_tile_toggle(self, engine: str) -> None:
        if self._engine_action_busy or self._bootstrap_active:
            return
        if self.engine_launcher.is_running(engine):
            self._stop_one_engine(engine)
        else:
            self._start_one_engine(engine)

    def _animate_dashboard(self) -> None:
        if self._quitting:
            return
        self._anim_phase = (self._anim_phase + 0.06) % (2.0 * math.pi)
        now = time.monotonic()
        if now - self._last_telemetry_at >= 1.0:
            self._last_telemetry_at = now
            try:
                import psutil

                cpu = float(psutil.cpu_percent(interval=None))
                ram = float(psutil.virtual_memory().percent)
            except Exception:
                cpu = 8.0
                ram = 35.0
            self._cpu_history.append(cpu)
            self._ram_history.append(ram)
            if hasattr(self, "telemetry_readout"):
                self.telemetry_readout.configure(
                    text=f"CPU {cpu:.0f}%  ·  RAM {ram:.0f}%"
                )

        if self._active_page == "home" and self.state() == "normal":
            self._draw_radar()
            self._draw_dial()
            self._draw_sparkline()
        self.after(55, self._animate_dashboard)

    def _draw_radar(self) -> None:
        canvas = getattr(self, "radar_canvas", None)
        if canvas is None:
            return
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w < 40 or h < 40:
            return
        canvas.delete("all")
        cx, cy = w * 0.5, h * 0.52

        # Perspective rings
        ring_radii = [0.46, 0.36, 0.26, 0.16, 0.08]
        for idx, factor in enumerate(ring_radii):
            rx = w * factor
            ry = h * factor * 0.78
            color = "#113325" if idx < 3 else "#194d38"
            canvas.create_oval(
                cx - rx, cy - ry, cx + rx, cy + ry, outline=color, width=1
            )

        # Radial web spokes
        spokes = 16
        for i in range(spokes):
            ang = (2 * math.pi * i) / spokes
            ex = cx + math.cos(ang) * (w * 0.47)
            ey = cy + math.sin(ang) * (h * 0.47 * 0.78)
            canvas.create_line(cx, cy, ex, ey, fill="#102b20", width=1)

        # Rotating orbital arcs around core
        deg = math.degrees(self._anim_phase)
        canvas.create_arc(
            cx - 46,
            cy - 34,
            cx + 46,
            cy + 34,
            start=deg,
            extent=115,
            style="arc",
            outline="#34d399",
            width=2,
        )
        canvas.create_arc(
            cx - 60,
            cy - 44,
            cx + 60,
            cy + 44,
            start=-deg * 1.4,
            extent=90,
            style="arc",
            outline="#1e6b4c",
            width=1.5,
        )

        # Central pulsing orb
        pulse = 1.0 + 0.09 * math.sin(self._anim_phase * 2.0)
        r_outer = 24 * pulse
        r_inner = 14 * pulse
        canvas.create_oval(
            cx - r_outer,
            cy - r_outer,
            cx + r_outer,
            cy + r_outer,
            fill="#133d2c",
            outline="#34d399",
            width=1.5,
        )
        canvas.create_oval(
            cx - r_inner,
            cy - r_inner,
            cx + r_inner,
            cy + r_inner,
            fill="#34d399",
            outline="#a7f3d0",
            width=1,
        )

        # 4 Engine beacons on perspective ellipse
        ports = self.config_manager.data.get("ports", {})
        nodes = [
            ("koboldcpp", "KoboldCpp", -0.34, -0.22),
            ("llama_server", self._tr("engine_boorunl"), 0.34, -0.22),
            ("comfyui", "ComfyUI", -0.31, 0.25),
            ("fastapi", "Studio", 0.31, 0.25),
        ]
        for idx, (eng_key, label, dx, dy) in enumerate(nodes):
            nx = cx + w * dx
            ny = cy + h * dy
            running = self.engine_launcher.is_running(eng_key)
            line_col = "#22855b" if running else "#153629"
            canvas.create_line(cx, cy, nx, ny, fill=line_col, width=1.6 if running else 1)

            if running:
                t_pos = ((self._anim_phase / (2 * math.pi)) + idx * 0.25) % 1.0
                px = nx + (cx - nx) * t_pos
                py = ny + (cy - ny) * t_pos
                canvas.create_oval(
                    px - 3, py - 3, px + 3, py + 3, fill="#86efac", outline=""
                )
                rip = 14 + 8 * ((self._anim_phase + idx) % 1.0)
                canvas.create_oval(
                    nx - rip,
                    ny - rip * 0.7,
                    nx + rip,
                    ny + rip * 0.7,
                    outline="#2f9e6f",
                    width=1,
                )

            fill_col = "#4ade80" if running else "#1c3b2e"
            edge_col = "#bbf7d0" if running else "#2d5a46"
            canvas.create_polygon(
                nx,
                ny - 10,
                nx + 8,
                ny,
                nx,
                ny + 10,
                nx - 8,
                ny,
                fill=fill_col,
                outline=edge_col,
                width=1.2,
            )
            port = ports.get(eng_key, "?")
            canvas.create_text(
                nx,
                ny + 18,
                text=f"{label} :{port}",
                fill="#c7ead8" if running else "#6e877b",
                font=("Segoe UI", 9, "bold" if running else "normal"),
            )

    def _draw_dial(self) -> None:
        canvas = getattr(self, "dial_canvas", None)
        if canvas is None:
            return
        canvas.delete("all")
        w, h = 260, 158
        cx, cy = w * 0.5, h * 0.56
        radius = 58
        backend = str(
            self.config_manager.data.get("gpu_backend", "auto")
        ).casefold()
        level_map = {"auto": 0.68, "cuda": 1.0, "vulkan": 0.82, "cpu": 0.35}
        level = level_map.get(backend, 0.68)

        ticks = 26
        active_ticks = int(round(ticks * level))
        for i in range(ticks):
            # Sweep from 215 deg down to -35 deg
            frac = i / (ticks - 1)
            ang = math.radians(215 - frac * 250)
            x1 = cx + math.cos(ang) * (radius - 6)
            y1 = cy - math.sin(ang) * (radius - 6)
            x2 = cx + math.cos(ang) * (radius + 4)
            y2 = cy - math.sin(ang) * (radius + 4)
            lit = i < active_ticks
            canvas.create_line(
                x1,
                y1,
                x2,
                y2,
                fill="#4ade80" if lit else "#203029",
                width=2.5 if lit else 2,
            )

        # Glowing center knob
        canvas.create_oval(
            cx - 32,
            cy - 32,
            cx + 32,
            cy + 32,
            fill="#15241e",
            outline="#2e5946",
            width=2,
        )
        canvas.create_oval(
            cx - 20,
            cy - 20,
            cx + 20,
            cy + 20,
            fill="#1b4332",
            outline="#52e59a",
            width=1.5,
        )
        glyph = "⚡" if backend in {"cuda", "vulkan"} else ("✦" if backend == "auto" else "🖥")
        canvas.create_text(
            cx, cy, text=glyph, fill="#b9f6d2", font=("Segoe UI", 14, "bold")
        )

        self.dial_mode_title.configure(text=backend.upper())
        for m, pill in self._dial_pills.items():
            selected = m == backend
            pill.configure(
                fg_color="#1c5c40" if selected else "#151f1b",
                hover_color="#237451" if selected else "#1d2c26",
                text_color="#ecfdf5" if selected else "#7e9489",
            )

    def _draw_sparkline(self) -> None:
        canvas = getattr(self, "spark_canvas", None)
        if canvas is None:
            return
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w < 40 or h < 30:
            return
        canvas.delete("all")

        # Subtle baseline grid
        for frac in (0.25, 0.5, 0.75):
            y = h * frac
            canvas.create_line(0, y, w, y, fill="#16211c", width=1)

        def draw_curve(values: deque[float], color: str, width: float) -> None:
            pts: list[float] = []
            n = len(values)
            if n < 2:
                return
            for i, val in enumerate(values):
                x = (i / (n - 1)) * (w - 8) + 4
                clamped = max(2.0, min(98.0, val))
                y = h - 8 - (clamped / 100.0) * (h - 16)
                pts.extend([x, y])
            canvas.create_line(*pts, fill=color, width=width, smooth=True)

        draw_curve(self._ram_history, "#1d4f3a", 1.8)
        draw_curve(self._cpu_history, "#4ade80", 2.4)

    # ------------------------------------------------------------------
    # Search tab
    # ------------------------------------------------------------------
    def _build_search_tab(self, frame: ctk.CTkFrame) -> None:
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=3)
        frame.grid_rowconfigure(2, weight=2)

        filters = ctk.CTkFrame(frame)
        filters.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        filters.grid_columnconfigure(1, weight=2)
        filters.grid_columnconfigure(3, weight=1)

        self._add_label(filters, "search_query").grid(
            row=0, column=0, padx=(8, 6), pady=6, sticky="w"
        )
        self.search_query_entry = ctk.CTkEntry(
            filters,
            placeholder_text="Qwen2.5-7B-Instruct-GGUF",
        )
        self.search_query_entry.grid(
            row=0,
            column=1,
            columnspan=4,
            padx=(0, 6),
            pady=6,
            sticky="ew",
        )
        self.search_button = self._add_button(
            filters,
            "search_button",
            self._start_search,
            width=110,
        )
        self.search_button.grid(row=0, column=5, padx=(0, 8), pady=6)

        self._add_label(filters, "search_params").grid(
            row=1, column=0, padx=(8, 6), pady=(0, 6), sticky="w"
        )
        self.search_params_entry = ctk.CTkEntry(
            filters,
            placeholder_text=self._tr("search_params_placeholder"),
        )
        self.search_params_entry.grid(
            row=1, column=1, padx=(0, 8), pady=(0, 6), sticky="ew"
        )
        self._add_label(filters, "search_language").grid(
            row=1, column=2, padx=(0, 6), pady=(0, 6), sticky="w"
        )
        self.search_language_combo = ctk.CTkComboBox(
            filters,
            values=["any", "ru", "en"],
            width=90,
        )
        self.search_language_combo.set("any")
        self.search_language_combo.grid(
            row=1, column=3, padx=(0, 10), pady=(0, 6), sticky="w"
        )
        self._add_label(filters, "search_sort").grid(
            row=1, column=4, padx=(0, 6), pady=(0, 6), sticky="w"
        )
        self.search_sort_combo = ctk.CTkComboBox(
            filters,
            values=["downloads", "likes"],
            state="readonly",
            width=110,
        )
        self.search_sort_combo.set("downloads")
        self.search_sort_combo.grid(
            row=1, column=5, padx=(0, 8), pady=(0, 6), sticky="w"
        )
        self._make_status_label(filters, "search").grid(
            row=2,
            column=0,
            columnspan=6,
            sticky="ew",
            padx=8,
            pady=(0, 6),
        )
        self._set_status("search", "search_idle")

        results_frame = ctk.CTkFrame(frame)
        results_frame.grid(
            row=1, column=0, sticky="nsew", padx=8, pady=4
        )
        results_frame.grid_columnconfigure(0, weight=1)
        results_frame.grid_rowconfigure(1, weight=1)
        self._add_label(
            results_frame,
            "results_header",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(6, 2))
        results_box = ctk.CTkFrame(results_frame)
        results_box.grid(
            row=1, column=0, sticky="nsew", padx=8, pady=(0, 8)
        )
        results_box.grid_columnconfigure(0, weight=1)
        results_box.grid_rowconfigure(0, weight=1)
        self.results_tree = ttk.Treeview(
            results_box,
            columns=("repo", "downloads", "likes", "params", "tags"),
            show="headings",
            height=8,
            style="Manager.Treeview",
            selectmode="browse",
        )
        result_widths = {
            "repo": 360,
            "downloads": 100,
            "likes": 80,
            "params": 100,
            "tags": 280,
        }
        for column, width in result_widths.items():
            self.results_tree.column(
                column, width=width, minwidth=60, stretch=True
            )
        self.results_tree.grid(row=0, column=0, sticky="nsew")
        results_scroll = ctk.CTkScrollbar(
            results_box, command=self.results_tree.yview
        )
        results_scroll.grid(row=0, column=1, sticky="ns")
        self.results_tree.configure(yscrollcommand=results_scroll.set)
        self.results_tree.bind(
            "<<TreeviewSelect>>", self._on_model_select
        )

        files_frame = ctk.CTkFrame(frame)
        files_frame.grid(
            row=2, column=0, sticky="nsew", padx=8, pady=(4, 8)
        )
        files_frame.grid_columnconfigure(0, weight=1)
        files_frame.grid_rowconfigure(1, weight=1)
        self._add_label(
            files_frame,
            "files_header",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(6, 2))

        files_box = ctk.CTkFrame(files_frame)
        files_box.grid(
            row=1, column=0, sticky="nsew", padx=8, pady=(0, 8)
        )
        files_box.grid_columnconfigure(0, weight=1)
        files_box.grid_rowconfigure(0, weight=1)

        files_left = ctk.CTkFrame(files_box)
        files_left.grid(row=0, column=0, sticky="nsew")
        files_left.grid_columnconfigure(0, weight=1)
        files_left.grid_rowconfigure(1, weight=1)
        self._make_status_label(files_left, "files").grid(
            row=0, column=0, sticky="ew", padx=8, pady=(6, 2)
        )
        self._set_status("files", "files_select_repo")
        files_tree_box = ctk.CTkFrame(files_left)
        files_tree_box.grid(
            row=1, column=0, sticky="nsew", padx=8, pady=(0, 8)
        )
        files_tree_box.grid_columnconfigure(0, weight=1)
        files_tree_box.grid_rowconfigure(0, weight=1)
        self.files_tree = ttk.Treeview(
            files_tree_box,
            columns=("quantization", "filename"),
            show="headings",
            height=7,
            style="Manager.Treeview",
            selectmode="browse",
        )
        self.files_tree.column(
            "quantization", width=120, minwidth=70, stretch=False
        )
        self.files_tree.column(
            "filename", width=450, minwidth=180, stretch=True
        )
        self.files_tree.grid(row=0, column=0, sticky="nsew")
        files_scroll = ctk.CTkScrollbar(
            files_tree_box, command=self.files_tree.yview
        )
        files_scroll.grid(row=0, column=1, sticky="ns")
        self.files_tree.configure(yscrollcommand=files_scroll.set)
        self.files_tree.bind("<<TreeviewSelect>>", self._on_file_select)

        files_right = ctk.CTkFrame(files_box, width=390)
        files_right.grid(
            row=0, column=1, sticky="nsew", padx=(8, 0)
        )
        files_right.grid_columnconfigure(1, weight=1)
        self._add_label(files_right, "target_engine").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=(4, 4)
        )
        self.target_engine_combo = ctk.CTkComboBox(
            files_right,
            values=[self._tr("engine_rp"), self._tr("engine_boorunl")],
            state="readonly",
        )
        self.target_engine_combo.set(self._tr("engine_rp"))
        self.target_engine_combo.grid(
            row=0, column=1, sticky="ew", pady=(4, 4)
        )
        self._add_label(files_right, "download_folder").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.download_folder_entry = ctk.CTkEntry(files_right)
        self.download_folder_entry.insert(
            0, str(PROJECT_ROOT / "models")
        )
        self.download_folder_entry.grid(
            row=1, column=1, sticky="ew", pady=4
        )
        self.download_browse_button = self._add_button(
            files_right,
            "browse",
            self._browse_download_folder,
            width=80,
        )
        self.download_browse_button.grid(
            row=1, column=2, padx=(6, 0), pady=4
        )
        self.download_button = self._add_button(
            files_right,
            "download",
            self._start_download,
            height=34,
        )
        self.download_button.grid(
            row=2, column=0, columnspan=3, sticky="ew", pady=(8, 6)
        )
        self.progress_bar = ctk.CTkProgressBar(files_right)
        self.progress_bar.set(0)
        self.progress_bar.grid(
            row=3, column=0, columnspan=3, sticky="ew", pady=(0, 6)
        )
        self._make_status_label(files_right, "download").configure(
            wraplength=360
        )
        self._status_labels["download"].grid(
            row=4, column=0, columnspan=3, sticky="ew", pady=(0, 4)
        )
        self._set_status("download", "download_idle")

    def _browse_download_folder(self) -> None:
        folder = filedialog.askdirectory(
            parent=self,
            title=self._tr("download_folder"),
            initialdir=self.download_folder_entry.get() or str(PROJECT_ROOT),
        )
        if folder:
            self.download_folder_entry.delete(0, "end")
            self.download_folder_entry.insert(0, folder)

    # ------------------------------------------------------------------
    # Engine tab
    # ------------------------------------------------------------------
    def _build_engines_tab(self, frame: ctk.CTkFrame) -> None:
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(4, weight=1)

        self._add_label(
            frame,
            "engines_header",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 4))

        actions = ctk.CTkFrame(frame, fg_color="transparent")
        actions.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 4))
        actions.grid_columnconfigure(2, weight=1)
        self.start_all_button = self._add_button(
            actions,
            "start_all",
            self._start_all_engines,
            width=150,
        )
        self.start_all_button.grid(row=0, column=0, padx=(0, 8))
        self.stop_all_button = self._add_button(
            actions,
            "stop_all",
            self._stop_all_engines,
            width=150,
        )
        self.stop_all_button.grid(row=0, column=1)

        table = ctk.CTkFrame(frame)
        table.grid(row=2, column=0, sticky="ew", padx=8, pady=4)
        table.grid_columnconfigure(0, weight=1)
        table.grid_columnconfigure(1, weight=0)
        table.grid_columnconfigure(2, weight=0)
        table.grid_columnconfigure(3, weight=0)
        table.grid_columnconfigure(4, weight=0)
        self._add_label(table, "engine_col_engine").grid(
            row=0, column=0, sticky="w", padx=8, pady=(6, 4)
        )
        self._add_label(table, "engine_col_port").grid(
            row=0, column=1, sticky="w", padx=8, pady=(6, 4)
        )
        self._add_label(table, "engine_col_status").grid(
            row=0, column=2, sticky="w", padx=8, pady=(6, 4)
        )
        self._add_label(table, "engine_col_actions").grid(
            row=0,
            column=3,
            columnspan=2,
            sticky="w",
            padx=8,
            pady=(6, 4),
        )

        self.engine_port_labels: dict[str, ctk.CTkLabel] = {}
        self.engine_status_labels: dict[str, ctk.CTkLabel] = {}
        self.engine_start_buttons: dict[str, ctk.CTkButton] = {}
        self.engine_stop_buttons: dict[str, ctk.CTkButton] = {}
        for row, engine in enumerate(ENGINE_ORDER, start=1):
            self._add_label(table, f"engine_{engine}").grid(
                row=row, column=0, sticky="w", padx=8, pady=5
            )
            port_label = ctk.CTkLabel(table, text="")
            port_label.grid(
                row=row, column=1, sticky="w", padx=8, pady=5
            )
            self.engine_port_labels[engine] = port_label
            status_label = ctk.CTkLabel(table, text="", anchor="w")
            status_label.grid(
                row=row, column=2, sticky="w", padx=8, pady=5
            )
            self.engine_status_labels[engine] = status_label
            start_button = self._add_button(
                table,
                "engine_start",
                lambda engine=engine: self._start_one_engine(engine),
                width=100,
            )
            start_button.grid(
                row=row, column=3, padx=(8, 4), pady=5
            )
            stop_button = self._add_button(
                table,
                "engine_stop",
                lambda engine=engine: self._stop_one_engine(engine),
                width=100,
            )
            stop_button.grid(
                row=row, column=4, padx=(4, 8), pady=5
            )
            self.engine_start_buttons[engine] = start_button
            self.engine_stop_buttons[engine] = stop_button

        self._add_label(
            frame,
            "logs_header",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=3, column=0, sticky="w", padx=8, pady=(8, 2))
        self.log_box = ctk.CTkTextbox(
            frame,
            height=220,
            wrap="word",
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.log_box.grid(
            row=4, column=0, sticky="nsew", padx=8, pady=(0, 8)
        )
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------------
    # Settings tab
    # ------------------------------------------------------------------
    def _build_settings_tab(self, frame: ctk.CTkFrame) -> None:
        frame.grid_columnconfigure(0, weight=1)
        self._add_label(
            frame,
            "settings_header",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 4))

        ports_frame = ctk.CTkFrame(frame)
        ports_frame.grid(row=1, column=0, sticky="ew", padx=8, pady=4)
        ports_frame.grid_columnconfigure(1, weight=1)
        self._add_label(
            ports_frame,
            "ports_header",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 2))
        self.port_entries: dict[str, ctk.CTkEntry] = {}
        for row, engine in enumerate(ENGINE_ORDER, start=1):
            self._add_label(ports_frame, f"port_{engine}").grid(
                row=row, column=0, sticky="w", padx=8, pady=4
            )
            entry = ctk.CTkEntry(ports_frame, width=130)
            entry.grid(row=row, column=1, sticky="w", padx=8, pady=4)
            self.port_entries[engine] = entry

        paths_frame = ctk.CTkFrame(frame)
        paths_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=4)
        paths_frame.grid_columnconfigure(1, weight=1)
        self._add_label(
            paths_frame,
            "paths_header",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 2))
        self.path_entries: dict[str, ctk.CTkEntry] = {}
        for row, path_key in enumerate(PATH_KEYS, start=1):
            self._add_label(paths_frame, f"path_{path_key}").grid(
                row=row, column=0, sticky="w", padx=8, pady=4
            )
            entry = ctk.CTkEntry(paths_frame)
            entry.grid(
                row=row, column=1, sticky="ew", padx=8, pady=4
            )
            self.path_entries[path_key] = entry
            self._add_button(
                paths_frame,
                "browse",
                lambda key=path_key: self._browse_path(key),
                width=80,
            ).grid(
                row=row, column=2, sticky="e", padx=(0, 8), pady=4
            )

        options_frame = ctk.CTkFrame(frame)
        options_frame.grid(row=3, column=0, sticky="ew", padx=8, pady=(8, 4))
        options_frame.grid_columnconfigure(1, weight=1)
        self._add_label(options_frame, "gpu_backend_label").grid(
            row=0, column=0, sticky="w", padx=8, pady=(6, 4)
        )
        self.gpu_backend_combo = ctk.CTkComboBox(
            options_frame,
            values=["auto", "cuda", "vulkan", "cpu"],
            state="readonly",
            width=180,
        )
        self.gpu_backend_combo.set(
            str(self.config_manager.data.get("gpu_backend", "auto"))
        )
        self.gpu_backend_combo.grid(
            row=0, column=1, sticky="w", padx=8, pady=(6, 4)
        )
        self.minimize_to_tray_var = tk.BooleanVar(
            value=bool(
                self.config_manager.data.get("minimize_to_tray", True)
            )
        )
        self.stop_studio_engines_var = tk.BooleanVar(
            value=bool(
                self.config_manager.data.get(
                    "stop_engines_on_studio_close", False
                )
            )
        )
        self._add_checkbox(
            options_frame,
            "minimize_to_tray",
            self.minimize_to_tray_var,
        ).grid(row=1, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        self._add_checkbox(
            options_frame,
            "stop_engines_on_studio_close",
            self.stop_studio_engines_var,
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        self.save_settings_button = self._add_button(
            frame,
            "save_settings",
            self._save_settings,
            width=160,
        )
        self.save_settings_button.grid(
            row=4, column=0, sticky="w", padx=8, pady=(10, 4)
        )
        note = self._add_label(
            frame,
            "settings_note",
            anchor="w",
            justify="left",
            wraplength=1100,
            text_color="#9ea7b8",
        )
        note.grid(row=5, column=0, sticky="ew", padx=8, pady=(0, 8))

    def _populate_settings(self) -> None:
        for engine, entry in self.port_entries.items():
            entry.delete(0, "end")
            entry.insert(
                0,
                str(self.config_manager.data.get("ports", {}).get(engine, "")),
            )
        for path_key, entry in self.path_entries.items():
            entry.delete(0, "end")
            entry.insert(
                0,
                str(self.config_manager.data.get("paths", {}).get(path_key, "")),
            )
        if hasattr(self, "gpu_backend_combo"):
            self.gpu_backend_combo.set(
                str(self.config_manager.data.get("gpu_backend", "auto"))
            )
        if hasattr(self, "minimize_to_tray_var"):
            self.minimize_to_tray_var.set(
                bool(self.config_manager.data.get("minimize_to_tray", True))
            )
        if hasattr(self, "stop_studio_engines_var"):
            self.stop_studio_engines_var.set(
                bool(
                    self.config_manager.data.get(
                        "stop_engines_on_studio_close", False
                    )
                )
            )

    def _browse_path(self, path_key: str) -> None:
        if path_key in {
            "rp_model",
            "boorunl_model",
        }:
            filetypes = [
                ("GGUF model", "*.gguf"),
                ("All files", "*.*"),
            ]
        elif path_key == "comfyui_path":
            filetypes = [
                ("ComfyUI Python", "*.py"),
                ("ComfyUI batch", "*.bat *.cmd"),
                ("All files", "*.*"),
            ]
        else:
            filetypes = [
                ("Executable", "*.exe"),
                ("All files", "*.*"),
            ]
        filename = filedialog.askopenfilename(
            parent=self,
            title=self._tr("browse_title"),
            filetypes=filetypes,
        )
        if not filename:
            return
        entry = self.path_entries.get(path_key)
        if entry is not None:
            entry.delete(0, "end")
            entry.insert(0, filename)

    def _save_settings(self) -> None:
        candidate = deepcopy(self.config_manager.data)
        ports = candidate.setdefault("ports", {})
        for engine, entry in self.port_entries.items():
            raw = entry.get().strip()
            try:
                port = int(raw)
            except ValueError:
                messagebox.showerror(
                    self._tr("settings_invalid_title"),
                    self._tr("settings_invalid_port"),
                    parent=self,
                )
                return
            if not 1 <= port <= 65_535:
                messagebox.showerror(
                    self._tr("settings_invalid_title"),
                    self._tr("settings_invalid_port"),
                    parent=self,
                )
                return
            ports[engine] = port
        candidate["paths"] = {
            path_key: entry.get().strip()
            for path_key, entry in self.path_entries.items()
        }
        candidate["ui_language"] = self.language
        if hasattr(self, "gpu_backend_combo"):
            candidate["gpu_backend"] = (
                self.gpu_backend_combo.get().strip().casefold() or "auto"
            )
        candidate["minimize_to_tray"] = bool(self.minimize_to_tray_var.get())
        candidate["stop_engines_on_studio_close"] = bool(
            self.stop_studio_engines_var.get()
        )
        issues = validate_config(candidate)
        if issues:
            messagebox.showerror(
                self._tr("settings_invalid_title"),
                self._tr(
                    "settings_invalid_message", issues="\n".join(issues)
                ),
                parent=self,
            )
            return

        self.config_manager.data = candidate
        try:
            self.config_manager.save()
        except ConfigError as exc:
            messagebox.showerror(
                self._tr("config_error_title"),
                self._tr("settings_save_error", error=str(exc)),
                parent=self,
            )
            return
        self._update_engine_port_labels()
        self._append_log(self._tr("settings_saved"))
        messagebox.showinfo(
            self._tr("settings_saved_title"),
            self._tr("settings_saved"),
            parent=self,
        )

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def _start_search(self) -> None:
        if self._searching:
            return
        query = self.search_query_entry.get().strip()
        parameter_range = self.search_params_entry.get().strip()
        language = self.search_language_combo.get().strip()
        sort = self.search_sort_combo.get().strip()
        self._searching = True
        self.search_button.configure(state="disabled")
        self._set_status("search", "searching")

        def worker() -> None:
            try:
                results = self.hf_client.search_models(
                    query, parameter_range, language, sort
                )
            except Exception as exc:
                self.ui_queue.put(("search_error", str(exc)))
            else:
                self.ui_queue.put(("search_results", results))

        threading.Thread(
            target=worker, name="hf-search", daemon=True
        ).start()

    def _handle_search_results(
        self, results: list[ModelSearchResult]
    ) -> None:
        self._searching = False
        self.search_button.configure(state="normal")
        self.results_tree.delete(*self.results_tree.get_children())
        self._search_results.clear()
        for index, result in enumerate(results):
            iid = str(index)
            self._search_results[iid] = result
            self.results_tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    result.repo_id,
                    f"{result.downloads:,}",
                    f"{result.likes:,}",
                    format_parameter_count(result.parameter_count),
                    ", ".join(result.tags[:8]),
                ),
            )
        self._selected_repo = None
        self._file_request_repo = None
        self._clear_files_tree()
        self._set_status("files", "files_select_repo")
        if results:
            self._set_status("search", "search_found", count=len(results))
        else:
            self._set_status("search", "search_no_results")
        self._update_download_button_state()

    def _handle_search_error(self, message: str) -> None:
        self._searching = False
        self.search_button.configure(state="normal")
        self._set_status("search", "search_error", error=message)
        self._append_log(self._tr("search_error", error=message))
        messagebox.showerror(
            self._tr("search_error_title"),
            message,
            parent=self,
        )

    def _clear_files_tree(self) -> None:
        children = self.files_tree.get_children()
        if children:
            self.files_tree.delete(*children)
        self._repo_files.clear()
        self._selected_file = None
        self._update_download_button_state()

    def _on_model_select(self, _event: Any = None) -> None:
        selection = self.results_tree.selection()
        if not selection:
            return
        result = self._search_results.get(selection[0])
        if result is None:
            return
        repo_id = result.repo_id
        if repo_id == self._selected_repo:
            return
        self._selected_repo = repo_id
        self._file_request_repo = repo_id
        self._clear_files_tree()
        self._set_status("files", "files_loading")
        self._set_status("download", "download_idle")

        def worker() -> None:
            try:
                files = self.hf_client.list_gguf_files(repo_id)
            except Exception as exc:
                self.ui_queue.put(("files_error", repo_id, str(exc)))
            else:
                self.ui_queue.put(("files_results", repo_id, files))

        threading.Thread(
            target=worker, name="hf-files", daemon=True
        ).start()

    def _handle_files_results(
        self, repo_id: str, files: list[RepoGGUFFile]
    ) -> None:
        if repo_id != self._selected_repo:
            return
        self._repo_files.clear()
        children = self.files_tree.get_children()
        if children:
            self.files_tree.delete(*children)
        for index, file_info in enumerate(files):
            iid = str(index)
            self._repo_files[iid] = file_info
            self.files_tree.insert(
                "",
                "end",
                iid=iid,
                values=(file_info.quantization or "—", file_info.filename),
            )
        self._selected_file = None
        if files:
            self._set_status("files", "files_found", count=len(files))
        else:
            self._set_status("files", "files_none")
        self._update_download_button_state()

    def _handle_files_error(self, repo_id: str, message: str) -> None:
        if repo_id != self._selected_repo:
            return
        self._set_status("files", "files_error", error=message)
        self._append_log(self._tr("files_error", error=message))
        self._update_download_button_state()

    def _on_file_select(self, _event: Any = None) -> None:
        selection = self.files_tree.selection()
        if not selection:
            self._selected_file = None
            self._update_download_button_state()
            return
        file_info = self._repo_files.get(selection[0])
        self._selected_file = file_info.filename if file_info else None
        if self._selected_file and not self._download_active:
            self._set_status("download", "download_idle")
        self._update_download_button_state()

    def _update_download_button_state(self) -> None:
        enabled = bool(
            self._selected_repo
            and self._selected_file
            and not self._download_active
        )
        self.download_button.configure(
            state="normal" if enabled else "disabled"
        )

    # ------------------------------------------------------------------
    # Download
    # ------------------------------------------------------------------
    def _start_download(self) -> None:
        if self._download_active:
            return
        if not self._selected_repo or not self._selected_file:
            self._set_status("download", "download_select_file")
            return
        folder = self.download_folder_entry.get().strip()
        if not folder:
            messagebox.showerror(
                self._tr("download_error_title"),
                self._tr("download_error", error="Download folder is empty."),
                parent=self,
            )
            return
        target_label = self.target_engine_combo.get()
        target_key = TARGET_ENGINE_KEYS.get(target_label, "rp_model")
        repo_id = self._selected_repo
        filename = self._selected_file

        self._download_active = True
        self._update_download_button_state()
        self._set_status("download", "downloading_unknown")
        self.progress_bar.stop()
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()
        self._progress_indeterminate = True

        def progress_callback(done: int, total: int | None) -> None:
            self.ui_queue.put(("download_progress", done, total))

        def worker() -> None:
            try:
                path = self.hf_client.download_file(
                    repo_id,
                    filename,
                    folder,
                    progress_callback=progress_callback,
                )
            except Exception as exc:
                self.ui_queue.put(("download_error", str(exc)))
            else:
                self.ui_queue.put(
                    (
                        "download_done",
                        str(path),
                        target_key,
                    )
                )

        threading.Thread(
            target=worker, name="hf-download", daemon=True
        ).start()

    def _handle_download_progress(
        self, done: int, total: int | None
    ) -> None:
        if not self._download_active:
            return
        if total:
            if self._progress_indeterminate:
                self.progress_bar.stop()
                self.progress_bar.configure(mode="determinate")
                self._progress_indeterminate = False
            percent = max(0, min(100, int(done * 100 / total)))
            self.progress_bar.set(percent / 100)
            self._set_status(
                "download", "downloading_percent", percent=percent
            )
        else:
            if not self._progress_indeterminate:
                self.progress_bar.configure(mode="indeterminate")
                self.progress_bar.start()
                self._progress_indeterminate = True
            self._set_status("download", "downloading_unknown")

    def _handle_download_done(self, path: str, target_key: str) -> None:
        self._download_active = False
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate")
        self.progress_bar.set(1)
        self._set_status("download", "downloaded_to", path=path)
        self._append_log(self._tr("downloaded_to", path=path))
        self._update_download_button_state()
        engine_label = TARGET_ENGINE_LABELS.get(target_key, target_key)
        if messagebox.askyesno(
            self._tr("assign_title"),
            self._tr(
                "assign_prompt",
                path=path,
                engine=engine_label,
            ),
            parent=self,
        ):
            self._assign_model_path(target_key, path)

    def _handle_download_error(self, message: str) -> None:
        self._download_active = False
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate")
        self.progress_bar.set(0)
        self._progress_indeterminate = False
        self._set_status("download", "download_error", error=message)
        self._append_log(self._tr("download_error", error=message))
        self._update_download_button_state()
        messagebox.showerror(
            self._tr("download_error_title"),
            message,
            parent=self,
        )

    def _assign_model_path(self, path_key: str, path: str) -> None:
        self.config_manager.data.setdefault("paths", {})[path_key] = path
        try:
            self.config_manager.save()
        except ConfigError as exc:
            messagebox.showerror(
                self._tr("config_error_title"),
                self._tr("config_save_error", error=str(exc)),
                parent=self,
            )
            return
        entry = self.path_entries.get(path_key)
        if entry is not None:
            entry.delete(0, "end")
            entry.insert(0, path)
        engine_label = TARGET_ENGINE_LABELS.get(path_key, path_key)
        self._append_log(
            self._tr("assigned_model", engine=engine_label)
        )
        engine_name = (
            "llama_server" if path_key == "boorunl_model" else "koboldcpp"
        )
        if self.engine_launcher.is_running(engine_name):
            self._append_log(
                self._tr(
                    "restart_engine_hint",
                    engine=self._engine_label(engine_name),
                )
            )

    # ------------------------------------------------------------------
    # Engine actions
    # ------------------------------------------------------------------
    def _start_one_engine(self, engine: str) -> None:
        def operation() -> list[tuple[str, EngineError]]:
            try:
                self.engine_launcher.start(engine)
            except EngineError as exc:
                return [(engine, exc)]
            except Exception as exc:
                return [
                    (
                        engine,
                        EngineError("start_failed", str(exc)),
                    )
                ]
            return []

        self._run_engine_operation(operation)

    def _stop_one_engine(self, engine: str) -> None:
        def operation() -> list[tuple[str, EngineError]]:
            try:
                self.engine_launcher.stop(engine)
            except EngineError as exc:
                return [(engine, exc)]
            except Exception as exc:
                return [
                    (
                        engine,
                        EngineError("stop_failed", str(exc)),
                    )
                ]
            return []

        self._run_engine_operation(operation)

    def _start_all_engines(self) -> None:
        self._run_engine_operation(self.engine_launcher.start_all)

    def _stop_all_engines(self) -> None:
        self._run_engine_operation(self.engine_launcher.stop_all)

    def _run_engine_operation(
        self,
        operation: Callable[[], list[tuple[str, EngineError]]],
    ) -> None:
        if self._engine_action_busy:
            messagebox.showinfo(
                self._tr("engine_busy_title"),
                self._tr("engine_action_busy"),
                parent=self,
            )
            return
        self._engine_action_busy = True
        self._refresh_engine_statuses()

        def worker() -> None:
            try:
                errors = operation()
            except Exception as exc:
                self.ui_queue.put(("engine_unexpected", str(exc)))
            else:
                self.ui_queue.put(("engine_done", errors))

        threading.Thread(
            target=worker, name="engine-action", daemon=True
        ).start()

    def _handle_engine_done(
        self, errors: list[tuple[str, EngineError]]
    ) -> None:
        self._engine_action_busy = False
        self._refresh_engine_statuses()
        if errors:
            messages = [
                self._format_engine_error(engine, error)
                for engine, error in errors
            ]
            for line in messages:
                self._append_log(line)
            messagebox.showerror(
                self._tr("engine_error_title"),
                "\n\n".join(messages),
                parent=self,
            )

    def _handle_engine_unexpected(self, message: str) -> None:
        self._engine_action_busy = False
        self._refresh_engine_statuses()
        self._append_log(message)
        messagebox.showerror(
            self._tr("engine_error_title"),
            message,
            parent=self,
        )

    def _format_engine_error(
        self, engine: str, error: EngineError
    ) -> str:
        engine_label = self._engine_label(engine)
        if error.code == "port_busy":
            if error.suggestion is not None:
                return self._tr(
                    "engine_error_port_busy",
                    engine=engine_label,
                    port=error.port if error.port is not None else "?",
                    suggestion=error.suggestion,
                )
            return self._tr(
                "engine_error_port_busy_no_suggestion",
                engine=engine_label,
                port=error.port if error.port is not None else "?",
                error=error.message,
            )
        if error.code == "missing_path":
            return self._tr(
                "engine_error_missing_path",
                engine=engine_label,
                error=error.message,
            )
        if error.code == "unsupported_comfyui":
            return self._tr(
                "engine_error_unsupported", error=error.message
            )
        if error.code == "fastapi_dependencies":
            return self._tr(
                "engine_error_fastapi_dependencies",
                error=error.message,
            )
        if error.code == "start_failed":
            return self._tr(
                "engine_error_start_failed",
                engine=engine_label,
                error=error.message,
            )
        if error.code == "stop_failed":
            return self._tr(
                "engine_error_stop_failed",
                engine=engine_label,
                error=error.message,
            )
        if error.code == "invalid_port":
            return self._tr(
                "engine_error_invalid_port", engine=engine_label
            )
        if error.code == "unknown_engine":
            return self._tr(
                "engine_error_unknown", engine=engine_label
            )
        return self._tr(
            "engine_error_generic",
            engine=engine_label,
            error=str(error),
        )

    def _refresh_engine_statuses(self) -> None:
        if not hasattr(self, "engine_status_labels"):
            return
        busy = self._engine_action_busy or self._bootstrap_active
        running_states: dict[str, bool] = {}
        for engine in ENGINE_ORDER:
            running = self.engine_launcher.is_running(engine)
            running_states[engine] = running
            status_label = self.engine_status_labels[engine]
            status_label.configure(
                text=(
                    self._tr("status_running")
                    if running
                    else self._tr("status_stopped")
                ),
                text_color="#4ade80" if running else "#f87171",
            )
            self.engine_start_buttons[engine].configure(
                state="disabled" if busy or running else "normal"
            )
            self.engine_stop_buttons[engine].configure(
                state="disabled" if busy or not running else "normal"
            )
        any_running = any(running_states.values())
        all_running = all(running_states.values())
        self.start_all_button.configure(
            state=(
                "disabled"
                if busy or all_running
                else "normal"
            )
        )
        self.stop_all_button.configure(
            state=(
                "disabled"
                if busy or not any_running
                else "normal"
            )
        )
        self._update_engine_port_labels()

        # Sync ABA Home tiles and hero header
        for eng_key, tile in self._tile_frames.items():
            on = running_states.get(eng_key, False)
            tile.configure(
                fg_color="#1a6e48" if on else "#161f1b",
                border_color="#4ade80" if on else "#23342c",
            )
            lbl = self._tile_state_labels.get(eng_key)
            if lbl is not None:
                lbl.configure(
                    text=self._tr("tile_on" if on else "tile_off"),
                    text_color="#ffffff" if on else "#d5e5dc",
                )

        if hasattr(self, "hero_title_label"):
            running_count = sum(1 for v in running_states.values() if v)
            self.hero_title_label.configure(
                text=self._tr("hero_running" if running_count else "hero_ready")
            )
            self.hero_dot.configure(
                text_color="#4ade80" if running_count else "#34d399"
            )
            port = self.config_manager.data.get("ports", {}).get("fastapi", 8000)
            base_summary = (
                self._tr(
                    "hero_summary_active",
                    running=running_count,
                    total=len(ENGINE_ORDER),
                    port=port,
                )
                if running_count
                else self._tr(
                    "hero_summary_idle",
                    count=len(ENGINE_ORDER),
                    port=port,
                )
            )
            full_sub = (
                f"{base_summary}  ·  {self._hw_summary_text}"
                if self._hw_summary_text
                else base_summary
            )
            self.hero_subtitle_label.configure(text=full_sub)

    def _update_engine_port_labels(self) -> None:
        if not hasattr(self, "engine_port_labels"):
            return
        ports = self.config_manager.data.get("ports", {})
        for engine, label in self.engine_port_labels.items():
            label.configure(text=str(ports.get(engine, "?")))

    # ------------------------------------------------------------------
    # Bootstrap, Studio window and tray
    # ------------------------------------------------------------------
    def _set_action_status(self, key: str, **kwargs: Any) -> None:
        self._action_status = (key, kwargs)
        self._render_action_status()

    def _clear_action_status(self) -> None:
        self._action_status = None
        self._render_action_status()

    def _render_action_status(self) -> None:
        if not hasattr(self, "action_status_label"):
            return
        if self._action_status is None:
            text = ""
        else:
            key, kwargs = self._action_status
            text = self._tr(key, **kwargs)
        self.action_status_label.configure(text=text)

    def _refresh_action_controls(self) -> None:
        if not hasattr(self, "open_studio_button"):
            return
        busy = self._bootstrap_active or self._studio_busy
        state = "disabled" if busy else "normal"
        self.open_studio_button.configure(state=state)
        self.auto_install_button.configure(state=state)

    def _maybe_auto_bootstrap(self) -> None:
        if self._quitting or self._bootstrap_active:
            return
        if not getattr(sys, "frozen", False):
            return
        if is_bootstrapped(PROJECT_ROOT):
            return
        self._start_auto_install(auto_open=True, first_run=True)

    def _start_auto_install(
        self,
        auto_open: bool = False,
        first_run: bool = False,
    ) -> None:
        if self._bootstrap_active:
            messagebox.showinfo(
                self._tr("auto_install_busy_title"),
                self._tr("auto_install_busy"),
                parent=self,
            )
            return
        studio_open = (
            self._studio_process is not None
            and self._studio_process.poll() is None
        )
        if (
            self._studio_busy
            or studio_open
            or self._engine_action_busy
            or self.engine_launcher.running_engines()
        ):
            messagebox.showinfo(
                self._tr("auto_install_busy_title"),
                self._tr("auto_install_requires_idle"),
                parent=self,
            )
            return

        self._bootstrap_active = True
        self._refresh_action_controls()
        self._refresh_engine_statuses()
        self._set_action_status("auto_install_running")
        self._append_log(
            self._tr(
                "bootstrap_first_run" if first_run else "bootstrap_started"
            )
        )
        self._select_page("engines")

        def worker() -> None:
            try:
                Bootstrap(
                    PROJECT_ROOT,
                    config_path=self.config_manager.path,
                    log=lambda message: self.ui_queue.put(
                        ("bootstrap_log", message)
                    ),
                ).run()
            except Exception as exc:
                self.ui_queue.put(("bootstrap_error", str(exc)))
            else:
                self.ui_queue.put(("bootstrap_done", auto_open))

        threading.Thread(
            target=worker,
            name="bootstrap",
            daemon=True,
        ).start()

    def _handle_bootstrap_done(self, auto_open: bool) -> None:
        self._bootstrap_active = False
        config_ok = True
        try:
            self.config_manager.load()
        except ConfigError as exc:
            config_ok = False
            self._append_log(
                self._tr("config_load_error", error=str(exc), backup="-")
            )
            messagebox.showerror(
                self._tr("config_error_title"),
                self._tr("config_load_error", error=str(exc), backup="-"),
                parent=self,
            )
        if config_ok:
            for warning in self.config_manager.warnings:
                self._append_log(
                    self._tr("config_warning", warning=warning)
                )
            self._populate_settings()
            self._update_engine_port_labels()
        self._refresh_engine_statuses()
        self._refresh_action_controls()
        self._set_action_status("auto_install_complete")
        self._append_log(self._tr("auto_install_complete"))
        if not config_ok:
            return
        if auto_open and not self._quitting:
            self._set_action_status("auto_install_opening_studio")
            self._append_log(self._tr("auto_install_opening_studio"))
            self._open_studio()
        else:
            messagebox.showinfo(
                self._tr("auto_install"),
                self._tr("auto_install_complete"),
                parent=self,
            )

    def _handle_bootstrap_error(self, message: str) -> None:
        self._bootstrap_active = False
        self._clear_action_status()
        self._refresh_action_controls()
        self._refresh_engine_statuses()
        self._append_log(
            self._tr("auto_install_failed", error=message)
        )
        messagebox.showerror(
            self._tr("auto_install_failed_title"),
            self._tr("auto_install_failed", error=message),
            parent=self,
        )

    def _open_studio(self) -> None:
        if self._quitting or self._bootstrap_active or self._studio_busy:
            return
        if (
            self._studio_process is not None
            and self._studio_process.poll() is None
        ):
            messagebox.showinfo(
                self._tr("studio_already_open_title"),
                self._tr("studio_already_open"),
                parent=self,
            )
            return
        if importlib.util.find_spec("webview") is None:
            try:
                port = int(self.config_manager.data["ports"]["fastapi"])
            except (KeyError, TypeError, ValueError):
                messagebox.showerror(
                    self._tr("studio_error_title"),
                    self._tr("studio_not_installed"),
                    parent=self,
                )
                return
            self._studio_busy = True
            self._refresh_action_controls()
            self._set_action_status("studio_starting")
            self._append_log(self._tr("studio_starting"))

            def browser_worker() -> None:
                try:
                    self._ensure_fastapi_ready(port)
                except EngineError as exc:
                    self.ui_queue.put(("studio_engine_error", exc))
                except Exception as exc:
                    self.ui_queue.put(("studio_error", str(exc)))
                else:
                    self.ui_queue.put(("studio_browser_ready", port))

            threading.Thread(
                target=browser_worker,
                name="studio-start",
                daemon=True,
            ).start()
            return

        try:
            port = int(self.config_manager.data["ports"]["fastapi"])
        except (KeyError, TypeError, ValueError):
            messagebox.showerror(
                self._tr("studio_error_title"),
                self._tr("studio_error", error="Invalid FastAPI port."),
                parent=self,
            )
            return

        self._studio_busy = True
        self._refresh_action_controls()
        self._set_action_status("studio_starting")
        self._append_log(self._tr("studio_starting"))

        def worker() -> None:
            try:
                self._ensure_fastapi_ready(port)
            except EngineError as exc:
                self.ui_queue.put(("studio_engine_error", exc))
            except Exception as exc:
                self.ui_queue.put(("studio_error", str(exc)))
            else:
                self.ui_queue.put(("studio_ready", port))

        threading.Thread(
            target=worker,
            name="studio-start",
            daemon=True,
        ).start()

    @staticmethod
    def _fastapi_health(port: int, timeout: float = 1.5) -> bool:
        connection = None
        try:
            connection = http.client.HTTPConnection(
                "127.0.0.1", port, timeout=timeout
            )
            connection.request("GET", "/health")
            response = connection.getresponse()
            response.read()
            return response.status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            if connection is not None:
                connection.close()

    def _ensure_fastapi_ready(self, port: int) -> None:
        if self._fastapi_health(port):
            return
        if not self.engine_launcher.is_running("fastapi"):
            self.engine_launcher.start("fastapi")
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            if self._fastapi_health(port):
                return
            if (
                self.engine_launcher.is_running("fastapi")
                is False
                and self._fastapi_health(port) is False
            ):
                raise RuntimeError(
                    "The FastAPI process exited before becoming ready. "
                    "See the engine log."
                )
            time.sleep(0.25)
        raise TimeoutError(
            self._tr("studio_fastapi_timeout", port=port)
        )

    def _launch_studio_window(self, port: int) -> None:
        url = f"http://127.0.0.1:{port}/"
        storage = (PROJECT_ROOT / "data" / "webview_studio").resolve()
        storage.mkdir(parents=True, exist_ok=True)
        logs_dir = PROJECT_ROOT / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = logs_dir / "studio_window.log"
        if getattr(sys, "frozen", False):
            command = [
                sys.executable,
                "--studio-window",
                "--url",
                url,
                "--storage-path",
                str(storage),
            ]
        else:
            command = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--studio-window",
                "--url",
                url,
                "--storage-path",
                str(storage),
            ]
        creationflags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
        kwargs: dict[str, Any] = {
            "cwd": str(PROJECT_ROOT),
            "stdin": subprocess.DEVNULL,
            "stderr": subprocess.STDOUT,
            "creationflags": creationflags,
        }
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        with log_path.open("wb") as log_file:
            process = subprocess.Popen(
                command,
                stdout=log_file,
                **kwargs,
            )
        self._studio_process = process
        self._studio_log_path = log_path
        threading.Thread(
            target=self._watch_studio_process,
            args=(process, log_path),
            name="studio-watch",
            daemon=True,
        ).start()

    def _watch_studio_process(
        self,
        process: subprocess.Popen[bytes],
        log_path: Path,
    ) -> None:
        exit_code = process.wait()
        self.ui_queue.put(
            ("studio_exit", process.pid, exit_code, str(log_path))
        )

    def _handle_studio_ready(self, port: int) -> None:
        self._studio_busy = False
        try:
            self._launch_studio_window(port)
        except Exception as exc:
            self._open_studio_in_browser(port, reason=str(exc))
            return
        self._refresh_action_controls()
        self._set_action_status("studio_opened")
        if self._studio_process is not None:
            self._append_log(
                self._tr(
                    "studio_log_opened",
                    pid=self._studio_process.pid,
                )
            )

    def _open_studio_in_browser(self, port: int, *, reason: str = "") -> None:
        self._studio_busy = False
        self._refresh_action_controls()
        url = f"http://127.0.0.1:{port}/"
        webbrowser.open(url)
        self._set_action_status("studio_opened")
        if reason:
            self._append_log(reason)
        self._append_log(self._tr("studio_browser_fallback", url=url))

    def _handle_studio_engine_error(self, error: EngineError) -> None:
        self._handle_studio_error(
            self._format_engine_error("fastapi", error)
        )

    def _handle_studio_error(self, message: str) -> None:
        self._studio_busy = False
        self._clear_action_status()
        self._refresh_action_controls()
        text = self._tr("studio_error", error=message)
        self._append_log(text)
        messagebox.showerror(
            self._tr("studio_error_title"),
            text,
            parent=self,
        )

    def _handle_studio_exit(
        self,
        pid: int,
        exit_code: int,
        log_path_text: str,
    ) -> None:
        process = self._studio_process
        if process is None or process.pid != pid:
            return
        self._studio_process = None
        self._studio_log_path = None
        self._studio_busy = False
        self._clear_action_status()
        self._refresh_action_controls()
        if self._quitting:
            return
        log_path = Path(log_path_text)
        if exit_code == 0:
            self._append_log(self._tr("studio_closed"))
            if self.config_manager.data.get(
                "stop_engines_on_studio_close", False
            ):
                if (
                    self.engine_launcher.running_engines()
                    and not self._engine_action_busy
                ):
                    self._append_log(self._tr("studio_stop_engines"))
                    self._stop_all_engines()
            return

        detail = self._tr(
            "studio_failed",
            code=exit_code,
            log=str(log_path),
        )
        try:
            tail = log_path.read_text(
                encoding="utf-8", errors="replace"
            )[-1800:]
        except OSError:
            tail = ""
        if tail.strip():
            detail = f"{detail}\n\n{tail.strip()}"
        self._append_log(detail)
        try:
            port = int(self.config_manager.data["ports"]["fastapi"])
        except (KeyError, TypeError, ValueError):
            messagebox.showerror(
                self._tr("studio_error_title"),
                detail,
                parent=self,
            )
            return
        self._open_studio_in_browser(port)

    def _terminate_studio_process(self) -> None:
        process = self._studio_process
        self._studio_process = None
        self._studio_log_path = None
        if process is None or process.poll() is not None:
            return
        if sys.platform == "win32":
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
            try:
                process.kill()
            except OSError:
                pass

    def _make_tray_image(self) -> Any:
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (2, 2, 62, 62),
            radius=14,
            fill=(30, 64, 175, 255),
        )
        draw.ellipse((18, 13, 46, 41), fill=(255, 255, 255, 255))
        draw.rectangle((24, 36, 40, 52), fill=(255, 255, 255, 255))
        return image

    def _build_tray_menu(self) -> Any:
        import pystray

        return pystray.Menu(
            pystray.MenuItem(
                self._tr("tray_show_manager"),
                lambda icon, item: self._queue_tray_action("show"),
                default=True,
            ),
            pystray.MenuItem(
                self._tr("tray_open_studio"),
                lambda icon, item: self._queue_tray_action("open_studio"),
            ),
            pystray.MenuItem(
                self._tr("tray_stop_all"),
                lambda icon, item: self._queue_tray_action("stop_all"),
            ),
            pystray.MenuItem(
                self._tr("tray_quit"),
                lambda icon, item: self._queue_tray_action("quit"),
            ),
        )

    def _start_tray(self) -> None:
        if not self._tray_preflight():
            self._tray_icon = None
            self._tray_active = False
            self._append_log(
                self._tr(
                    "tray_unavailable",
                    error="the tray backend could not be started",
                )
            )
            return
        try:
            _install_pystray_compat()
            import pystray

            self._tray_icon = pystray.Icon(
                "local-roleplay-launcher",
                self._make_tray_image(),
                self._tr("app_title"),
                self._build_tray_menu(),
            )
            self._tray_icon.run_detached()
            self._tray_active = True
        except Exception as exc:
            self._tray_icon = None
            self._tray_active = False
            self._append_log(
                self._tr("tray_unavailable", error=str(exc))
            )

    def _tray_preflight(self) -> bool:
        """Verify pystray's Windows backend in a disposable child process."""
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--tray-selftest"]
        else:
            command = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--tray-selftest",
            ]
        try:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=6,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def _refresh_tray_menu(self) -> None:
        if not self._tray_active or self._tray_icon is None:
            return
        try:
            menu = self._build_tray_menu()
            self._tray_icon.menu = menu
            self._tray_icon.title = self._tr("app_title")
            self._tray_icon.update_menu()
        except Exception:
            pass

    def _stop_tray(self) -> None:
        icon = self._tray_icon
        self._tray_icon = None
        self._tray_active = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

    def _queue_tray_action(self, action: str) -> None:
        self.ui_queue.put(("tray", action))

    def _handle_tray_action(self, action: str) -> None:
        if action == "show":
            self._show_manager_from_tray()
        elif action == "open_studio":
            self._open_studio()
        elif action == "stop_all":
            self._stop_all_engines()
        elif action == "quit":
            self._quit_application()

    def _show_manager_from_tray(self) -> None:
        if self._quitting:
            return
        self.deiconify()
        self.lift()
        self.focus_force()

    def _quit_application(self) -> None:
        if self._quitting:
            return
        if self._download_active:
            if not messagebox.askyesno(
                self._tr("exit_title"),
                self._tr("exit_download_prompt"),
                parent=self,
            ):
                return
        if self._bootstrap_active:
            if not messagebox.askyesno(
                self._tr("exit_title"),
                self._tr("exit_bootstrap_prompt"),
                parent=self,
            ):
                return
        if self.engine_launcher.running_engines():
            if messagebox.askyesno(
                self._tr("exit_title"),
                self._tr("exit_stop_prompt"),
                parent=self,
            ):
                self.engine_launcher.stop_all()
        self._quitting = True
        self._terminate_studio_process()
        self._stop_tray()
        self.destroy()

    # ------------------------------------------------------------------
    # Events and closing
    # ------------------------------------------------------------------
    def _drain_events(self) -> None:
        try:
            while True:
                event = self.ui_queue.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        for _ in range(250):
            try:
                line = self.engine_launcher.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(line)
        self.after(100, self._drain_events)

    def _handle_event(self, event: tuple[Any, ...]) -> None:
        kind = event[0]
        if kind == "search_results":
            self._handle_search_results(event[1])
        elif kind == "search_error":
            self._handle_search_error(event[1])
        elif kind == "files_results":
            self._handle_files_results(event[1], event[2])
        elif kind == "files_error":
            self._handle_files_error(event[1], event[2])
        elif kind == "download_progress":
            self._handle_download_progress(event[1], event[2])
        elif kind == "download_done":
            self._handle_download_done(event[1], event[2])
        elif kind == "download_error":
            self._handle_download_error(event[1])
        elif kind == "engine_done":
            self._handle_engine_done(event[1])
        elif kind == "engine_unexpected":
            self._handle_engine_unexpected(event[1])
        elif kind == "bootstrap_log":
            self._append_log(event[1])
        elif kind == "bootstrap_done":
            self._handle_bootstrap_done(event[1])
        elif kind == "bootstrap_error":
            self._handle_bootstrap_error(event[1])
        elif kind == "studio_ready":
            self._handle_studio_ready(event[1])
        elif kind == "studio_browser_ready":
            self._open_studio_in_browser(event[1])
        elif kind == "studio_error":
            self._handle_studio_error(event[1])
        elif kind == "studio_engine_error":
            self._handle_studio_engine_error(event[1])
        elif kind == "studio_exit":
            self._handle_studio_exit(event[1], event[2], event[3])
        elif kind == "tray":
            self._handle_tray_action(event[1])
        elif kind == "hw_summary":
            self._hw_summary_text = str(event[1] or "")
            self._refresh_engine_statuses()

    def _poll_engine_statuses(self) -> None:
        self._refresh_engine_statuses()
        self.after(1000, self._poll_engine_statuses)

    def _append_log(self, line: str) -> None:
        if not hasattr(self, "log_box"):
            return
        self.log_box.configure(state="normal")
        self.log_box.insert("end", line + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _show_startup_messages(self) -> None:
        if self._startup_messages:
            messagebox.showwarning(
                self._tr("startup_warning_title"),
                "\n\n".join(self._startup_messages),
                parent=self,
            )
        self._maybe_auto_bootstrap()

    def _on_language_change(self, value: str) -> None:
        language = str(value).casefold()
        if language not in {"ru", "en"} or language == self.language:
            return
        self.language = language
        self.config_manager.data["ui_language"] = language
        try:
            self.config_manager.save()
        except ConfigError as exc:
            messagebox.showerror(
                self._tr("config_error_title"),
                self._tr("config_save_error", error=str(exc)),
                parent=self,
            )
        self._apply_language()
        self.language_combo.set(language)

    def _on_close(self) -> None:
        if self._quitting:
            return
        if (
            self._tray_active
            and self.config_manager.data.get("minimize_to_tray", True)
        ):
            self.withdraw()
            self._append_log(self._tr("manager_hidden_to_tray"))
            return
        self._quit_application()


def _run_studio_window(
    url: str | None,
    storage_path: str | None,
) -> int:
    """Child-process entry point that owns the native WebView window."""
    if not url:
        print("Missing Studio URL.", file=sys.stderr)
        return 2
    try:
        from launcher_ui import ensure_writable_temp

        ensure_writable_temp()
        import webview

        if storage_path:
            Path(storage_path).mkdir(parents=True, exist_ok=True)
            import os

            os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(storage_path)
        webview.create_window(
            "Local Roleplay Studio",
            url,
            width=1400,
            height=900,
            min_size=(1000, 650),
            text_select=True,
            background_color="#0b0d12",
        )
        if storage_path:
            webview.start(
                private_mode=False,
                storage_path=storage_path,
            )
        else:
            webview.start(private_mode=False)
    except Exception:
        import traceback

        traceback.print_exc()
        return 1
    return 0


def _run_tray_selftest() -> int:
    """Disposable pystray backend check used before enabling minimize-to-tray."""
    import os
    import threading
    import traceback

    try:
        _install_pystray_compat()
        import pystray
        from PIL import Image

        ready = threading.Event()
        image = Image.new("RGBA", (32, 32), (30, 64, 175, 255))
        icon = pystray.Icon(
            "local-roleplay-tray-selftest",
            image,
            "Local Roleplay Studio",
        )

        def setup(selected_icon: Any) -> None:
            selected_icon.visible = True
            ready.set()

        icon.run_detached(setup=setup)
        if not ready.wait(2.0):
            os._exit(3)
        icon.stop()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        os._exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local AI Model & Engine Manager"
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to config.json (default: alongside model_manager.py)",
    )
    parser.add_argument(
        "--studio-window",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--url", default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--storage-path",
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--tray-selftest",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--tk",
        action="store_true",
        help="Use the legacy CustomTkinter desktop UI instead of WebView2",
    )
    args = parser.parse_args()
    if args.studio_window:
        raise SystemExit(_run_studio_window(args.url, args.storage_path))
    if args.tray_selftest:
        raise SystemExit(_run_tray_selftest())
    if not args.tk:
        try:
            from launcher_ui import run_webview_launcher

            raise SystemExit(run_webview_launcher(config_path=args.config))
        except SystemExit:
            raise
        except Exception as exc:
            print(
                f"WebView2 launcher unavailable ({exc}); falling back to Tk.",
                file=sys.stderr,
            )
    app = ModelManagerApp(config_path=args.config)
    app.mainloop()


if __name__ == "__main__":
    main()
