"""FastAPI entry point for Local Roleplay Studio.

Step 6 adds SQLite-backed characters, sessions, messages, avatar uploads, and
session-aware WebSocket chat.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import shutil
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any, AsyncIterator
from urllib.parse import unquote

from fastapi import (
    FastAPI,
    File,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from comfy_api import ComfyClient, ComfyError, image_web_url
from database import (
    CharacterNotFound,
    Database,
    DatabaseError,
    MessageNotFound,
    SessionNotFound,
)
from hardware import HardwareReport, detect_hardware
from kobold_api import KoboldClient, KoboldError
from tagger_api import BooruNLClient, TaggerError

logger = logging.getLogger("local_roleplay_studio")

SERVICE_NAME = "Local Roleplay Studio"
APP_VERSION = "0.9.1"

MAX_CHARACTER_FIELD_CHARS = 4_000
MAX_AVATAR_BYTES = 5 * 1024 * 1024
BASE_IMAGE_PROMPT = os.getenv(
    "LRS_BASE_IMAGE_PROMPT",
    "masterpiece, best quality, anime style, highly detailed",
).strip()
TRANSLATION_PROMPT_TEMPLATE = (
    "Translate this roleplay scene into a short English visual description "
    "for an anime image generator. Output ONLY the English phrase, no explanations.\n"
    "Character: {character}\n"
    "Scene context: {action}\n"
    "English scene:"
)
STREAM_CHAT = os.getenv("LRS_STREAM_CHAT", "true").strip().casefold() not in {
    "0",
    "false",
    "no",
    "off",
}
SUMMARY_PROMPT_TEMPLATE = (
    "Ты обновляешь долговременную память ролевой сессии.\n"
    "Сделай краткое обновлённое резюме на русском языке в виде маркированного списка. "
    "Оставь только ключевые события, важное состояние персонажа и отношений, "
    "договорённости и факты, которые нужно помнить в следующих сценах.\n"
    "Не пересказывай каждую реплику, не добавляй пояснений и верни только список.\n\n"
    "Предыдущее резюме:\n{previous}\n\n"
    "Последние сообщения:\n{messages}\n\n"
    "Новое резюме:"
)


def _env_int(
    name: str,
    default: int,
    *,
    minimum: int = 0,
    maximum: int | None = None,
) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Invalid %s=%r; using %d", name, raw, default)
        return default
    if value < minimum or (maximum is not None and value > maximum):
        logger.warning("Out-of-range %s=%r; using %d", name, raw, default)
        return default
    return value


HOST = os.getenv("LRS_HOST", "127.0.0.1")
PORT = _env_int("LRS_PORT", 8000, minimum=1, maximum=65_535)
MAX_USER_MESSAGE_CHARS = _env_int(
    "LRS_MAX_USER_MESSAGE_CHARS", 8_000, minimum=100
)
# LRS_HISTORY_TURNS is the new name. Keep the old variable as a fallback so an
# existing environment override does not silently disappear.
HISTORY_TURNS = _env_int(
    "LRS_HISTORY_TURNS",
    _env_int("LRS_CHAT_HISTORY_TURNS", 10, minimum=0),
    minimum=0,
)
MAX_PROMPT_CHARS = _env_int("LRS_MAX_PROMPT_CHARS", 12_000, minimum=1_000)
SUMMARY_EVERY_MESSAGES = _env_int(
    "LRS_SUMMARY_EVERY_MESSAGES", 8, minimum=1
)
SUMMARY_MAX_LENGTH = 200
SUMMARY_TEMPERATURE = 0.2
SUMMARY_MESSAGE_CHARS = 500
SUMMARY_TOTAL_MESSAGE_CHARS = 4_000
SUMMARY_PREVIOUS_CHARS = 1_500
SUMMARY_MAX_STORED_CHARS = 2_500

PROJECT_ROOT = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_ROOT / "static"
AVATAR_DIR = STATIC_DIR / "avatars"
AVATAR_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_usable_tempdir() -> None:
    """Provide a writable tempdir fallback when Windows %TEMP% is inaccessible."""
    try:
        tempfile.gettempdir()
    except FileNotFoundError:
        fallback = (PROJECT_ROOT / "data" / ".tmp").resolve()
        fallback.mkdir(parents=True, exist_ok=True)
        os.environ["TEMP"] = str(fallback)
        os.environ["TMP"] = str(fallback)
        os.environ["TMPDIR"] = str(fallback)
        tempfile.tempdir = str(fallback)


_ensure_usable_tempdir()


def _resolve_comfy_output_dir() -> Path:
    configured = os.getenv("COMFY_OUTPUT_DIR")
    if configured:
        return Path(configured).expanduser().resolve()

    candidates: list[Path] = []
    if os.name == "nt":
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            candidates.append(
                Path(local_appdata)
                / "Comfy-Desktop"
                / "ComfyUI-Shared"
                / "output"
            )
        candidates.extend(
            [
                Path.home() / "ComfyUI" / "output",
                Path("C:/ComfyUI/output"),
                Path("C:/ComfyUI_windows_portable/ComfyUI/output"),
            ]
        )
    else:
        candidates.extend(
            [
                Path.home() / "ComfyUI" / "output",
                Path.home() / "comfyui" / "output",
                Path("/opt/ComfyUI/output"),
            ]
        )

    for candidate in candidates:
        if candidate.is_dir():
            return candidate.resolve()

    fallback = (PROJECT_ROOT / "data" / "images").resolve()
    logger.warning(
        "ComfyUI output directory was not auto-detected; serving %s. "
        "Set COMFY_OUTPUT_DIR to your ComfyUI output folder.",
        fallback,
    )
    return fallback


COMFY_OUTPUT_DIR = _resolve_comfy_output_dir()
COMFY_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

_SCENE_TAG_RE = re.compile(r"\[\s*SCENE\s*\]", re.IGNORECASE)


class TaggerTestRequest(BaseModel):
    english_scene_text: str = Field(min_length=1, max_length=4_000)


class CharacterCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(
        default="", max_length=MAX_CHARACTER_FIELD_CHARS
    )
    initial_scenario: str = Field(
        default="", max_length=MAX_CHARACTER_FIELD_CHARS
    )
    avatar_url: str | None = Field(default=None, max_length=500)


class SessionMemoryUpdateRequest(BaseModel):
    summary: str = Field(default="", max_length=SUMMARY_MAX_STORED_CHARS)


def _sentence(text: str) -> str:
    cleaned = str(text).strip()
    if not cleaned:
        return ""
    return cleaned if cleaned[-1] in ".!?" else f"{cleaned}."


def _character_system_prompt(character: dict[str, Any]) -> str:
    name = str(character.get("name", "Character")).strip() or "Character"
    pieces = [f"[System: You are {_sentence(name)}"]
    description = _sentence(str(character.get("description", "")))
    scenario = _sentence(str(character.get("initial_scenario", "")))
    if description:
        pieces.append(description)
    if scenario:
        pieces.append(scenario)
    return " ".join(pieces) + "]"


def _long_term_memory_block(summary: str) -> str:
    memory = str(summary or "").strip()
    if not memory:
        return ""
    return f"\n[Long-term memory: {memory}]"


def _build_character_prompt(
    character: dict[str, Any],
    messages: list[dict[str, Any]],
    summary: str = "",
) -> str:
    """Build a bounded character prompt with recent history and memory."""
    system_prompt = _character_system_prompt(character)
    memory_block = _long_term_memory_block(summary)
    if not messages:
        return f"{system_prompt}{memory_block}\nAssistant:"

    current = messages[-1]
    current_role = "User" if current.get("role") == "user" else "Assistant"
    current_line = f"{current_role}: {current.get('content', '')}"
    tail = f"{current_line}\nAssistant:"

    # Never let an oversized character card crowd out the current user turn.
    system_budget = max(600, MAX_PROMPT_CHARS - len(tail) - 16)
    base_budget = max(0, system_budget - len(memory_block) - 4)
    if len(system_prompt) > base_budget:
        if base_budget <= 4:
            system_prompt = ""
        else:
            snippet = system_prompt[: base_budget - 4].rstrip()
            if " " in snippet and len(snippet) > 40:
                snippet = snippet.rsplit(" ", 1)[0].rstrip()
            system_prompt = f"{snippet}...]"
    system_prompt = f"{system_prompt}{memory_block}"

    selected: list[str] = []
    used_chars = len(system_prompt) + len(tail) + 2
    max_history_messages = HISTORY_TURNS * 2

    for item in reversed(messages[:-1]):
        if len(selected) >= max_history_messages:
            break
        role = item.get("role")
        if role not in {"user", "assistant"}:
            continue
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        label = "User" if role == "user" else "Assistant"
        line = f"{label}: {content}"
        if used_chars + len(line) + 1 > MAX_PROMPT_CHARS:
            break
        selected.append(line)
        used_chars += len(line) + 1

    selected.reverse()
    return "\n".join([system_prompt, *selected, tail])


def _build_summary_prompt(
    previous_summary: str,
    messages: list[dict[str, Any]],
) -> str:
    """Build the stateless prompt that rolls the session memory forward."""
    previous = (
        str(previous_summary or "").strip()[:SUMMARY_PREVIOUS_CHARS]
        or "(пока пусто)"
    )
    recent_lines: list[str] = []
    budget = SUMMARY_TOTAL_MESSAGE_CHARS

    for item in reversed(messages):
        role = item.get("role")
        if role not in {"user", "assistant"}:
            continue
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        label = "Пользователь" if role == "user" else "Персонаж"
        content = content[:SUMMARY_MESSAGE_CHARS]
        line = f"{label}: {content}"
        if len(line) + 1 > budget:
            if not recent_lines:
                room = max(0, budget - len(f"{label}: "))
                content = content[:room]
                line = f"{label}: {content}"
                if len(line) + 1 > budget:
                    break
            else:
                break
        recent_lines.append(line)
        budget -= len(line) + 1
        if budget <= 0:
            break

    recent_lines.reverse()
    recent_text = "\n".join(recent_lines) if recent_lines else "(нет)"
    return SUMMARY_PROMPT_TEMPLATE.format(
        previous=previous,
        messages=recent_text,
    )


def _normalize_summary(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    text = re.sub(r"```[a-zA-Z0-9_+-]*", "", text).replace("```", " ").strip()
    text = re.sub(
        r"^\s*(?:новое\s+)?резюме\s*[:\-]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) > SUMMARY_MAX_STORED_CHARS:
        text = (
            text[:SUMMARY_MAX_STORED_CHARS].rsplit("\n", 1)[0].strip()
            or text[:SUMMARY_MAX_STORED_CHARS]
        )
    return text


def _compose_image_prompt(tags: str) -> str:
    """Combine the global style prefix with BooruNL's character/scene tags."""
    return ", ".join(
        part.strip() for part in (BASE_IMAGE_PROMPT, tags) if part.strip()
    )


_ACTION_FILLER_WORDS = {
    "photo",
    "please",
    "и",
    "в",
    "во",
    "не",
    "что",
    "он",
    "на",
    "я",
    "с",
    "со",
    "как",
    "а",
    "то",
    "все",
    "она",
    "так",
    "его",
    "но",
    "да",
    "ты",
    "к",
    "у",
    "же",
    "вы",
    "за",
    "бы",
    "по",
    "только",
    "ее",
    "мне",
    "было",
    "вот",
    "от",
    "меня",
    "еще",
    "нет",
    "о",
    "из",
    "ему",
    "теперь",
    "когда",
    "даже",
    "ну",
    "вдруг",
    "ли",
    "если",
    "уже",
    "или",
    "ни",
    "быть",
    "был",
    "него",
    "до",
    "вас",
    "нибудь",
    "опять",
    "уж",
    "вам",
    "ведь",
    "там",
    "потом",
    "себя",
    "ничего",
    "ей",
    "может",
    "они",
    "тут",
    "где",
    "есть",
    "надо",
    "ней",
    "для",
    "мы",
    "тебя",
    "их",
    "чем",
    "была",
    "сам",
    "чтоб",
    "без",
    "будто",
    "чего",
    "раз",
    "тоже",
    "себе",
    "под",
    "будет",
    "ж",
    "тогда",
    "кто",
    "этот",
    "того",
    "потому",
    "этого",
    "какой",
    "совсем",
    "ним",
    "здесь",
    "этом",
    "один",
    "почти",
    "мой",
    "тем",
    "чтобы",
    "нее",
    "сейчас",
    "были",
    "куда",
    "зачем",
    "всех",
    "никогда",
    "можно",
    "при",
    "наконец",
    "два",
    "об",
    "другой",
    "хоть",
    "после",
    "над",
    "больше",
    "тот",
    "через",
    "эти",
    "нас",
    "про",
    "всего",
    "них",
    "какая",
    "много",
    "разве",
    "три",
    "эту",
    "моя",
    "впрочем",
    "хорошо",
    "свою",
    "этой",
    "перед",
    "иногда",
    "лучше",
    "чуть",
    "том",
    "нельзя",
    "такой",
    "им",
    "более",
    "всегда",
    "конечно",
    "всю",
    "между",
    "привет",
    "пожалуйста",
    "спасибо",
    "ладно",
    "просто",
    "очень",
    "давай",
    "давайте",
}


def _sanitize_image_action(text: str) -> str:
    """Drop the /photo command and common conversational Russian filler."""
    cleaned = re.sub(r"/photo\b", " ", text, flags=re.IGNORECASE)
    kept: list[str] = []
    for token in cleaned.split():
        word = token.strip(".,!?;:()[]{}\"'«»…—–-")
        if not word:
            continue
        if word.casefold() in _ACTION_FILLER_WORDS:
            continue
        kept.append(word)
    return " ".join(kept).strip()


def _fallback_image_prompt(
    character_name: str,
    action: str,
    assistant_reply: str = "",
) -> str:
    """Always produce a usable prompt even when the tagger fails completely."""
    sanitized_action = _sanitize_image_action(action)
    if not sanitized_action and assistant_reply:
        sanitized_action = _sanitize_image_action(assistant_reply[:240])
    parts = [
        BASE_IMAGE_PROMPT.strip(),
        character_name.strip(),
        sanitized_action,
    ]
    prompt = ", ".join(part for part in parts if part)
    return prompt or "masterpiece, best quality, anime style, highly detailed"


def _build_translation_prompt(
    character_description: str,
    current_action: str,
    assistant_reply: str = "",
) -> str:
    """Build the stateless Russian -> English visual-scene prompt."""
    character = character_description.strip() or "a roleplay character"
    user_action = re.sub(r"/photo\b", " ", current_action, flags=re.IGNORECASE)
    user_action = re.sub(r"\s+", " ", user_action).strip()
    reply_scene = _SCENE_TAG_RE.sub(" ", assistant_reply)
    reply_scene = re.sub(r"\s+", " ", reply_scene).strip()

    scene_parts: list[str] = []
    if user_action:
        scene_parts.append(f"User: {user_action[:400]}")
    if reply_scene:
        scene_parts.append(f"Reply: {reply_scene[:600]}")
    action = " | ".join(scene_parts) or "standing in the scene"
    return TRANSLATION_PROMPT_TEMPLATE.format(
        character=character,
        action=action,
    )


class ConnectionManager:
    """Track active chat sockets and provide safe sends."""

    def __init__(self) -> None:
        self._active: dict[WebSocket, str] = {}
        self._send_locks: dict[WebSocket, asyncio.Lock] = {}
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        return len(self._active)

    async def connect(self, websocket: WebSocket) -> str:
        await websocket.accept()
        connection_id = uuid.uuid4().hex[:12]
        async with self._lock:
            self._active[websocket] = connection_id
            self._send_locks[websocket] = asyncio.Lock()
        return connection_id

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._active.pop(websocket, None)
            self._send_locks.pop(websocket, None)

    async def send_json(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        async with self._lock:
            send_lock = self._send_locks.get(websocket)
        if send_lock is None:
            return False
        async with send_lock:
            try:
                await websocket.send_json(payload)
                return True
            except (WebSocketDisconnect, RuntimeError):
                return False

    async def close_all(self) -> None:
        async with self._lock:
            sockets = list(self._active)
            self._active.clear()
            self._send_locks.clear()
        for websocket in sockets:
            try:
                await websocket.close(code=1001)
            except (WebSocketDisconnect, RuntimeError):
                pass

    def is_connected(self, websocket: WebSocket) -> bool:
        return websocket in self._active


manager = ConnectionManager()
summary_lock = asyncio.Lock()
memory_tasks: set[asyncio.Task[None]] = set()
image_tasks: set[asyncio.Task[None]] = set()
kobold_client = KoboldClient()
tagger_client = BooruNLClient()
comfy_client = ComfyClient()
database = Database()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize shared clients and cache the hardware report."""
    app.state.started_at = time.monotonic()
    try:
        await database.initialize()
        app.state.db = database
        app.state.db_error = None
        logger.info("SQLite database ready at %s", database.path)
    except Exception as exc:
        logger.exception("Database initialization failed")
        app.state.db = None
        app.state.db_error = f"{type(exc).__name__}: {exc}"
        raise

    try:
        report: HardwareReport = detect_hardware()
        app.state.hardware_report = report
        app.state.hardware_error = None
        logger.info("Hardware recommendation: %s", report.recommendation.headline)
    except Exception as exc:
        logger.exception("Hardware detection failed")
        app.state.hardware_report = None
        app.state.hardware_error = f"{type(exc).__name__}: {exc}"

    app.state.kobold = kobold_client
    try:
        await kobold_client.start()
        app.state.kobold_error = None
    except Exception as exc:
        logger.exception("KoboldCpp client initialization failed")
        app.state.kobold_error = f"{type(exc).__name__}: {exc}"

    app.state.tagger = tagger_client
    try:
        await tagger_client.start()
        app.state.tagger_error = None
    except Exception as exc:
        logger.exception("BooruNL client initialization failed")
        app.state.tagger_error = f"{type(exc).__name__}: {exc}"

    app.state.comfy = comfy_client
    try:
        await comfy_client.start()
        app.state.comfy_error = None
    except Exception as exc:
        logger.exception("ComfyUI client initialization failed")
        app.state.comfy_error = f"{type(exc).__name__}: {exc}"

    try:
        yield
    finally:
        await manager.close_all()
        pending_memory_tasks = list(memory_tasks)
        pending_image_tasks = list(image_tasks)
        for task in pending_memory_tasks:
            task.cancel()
        for task in pending_image_tasks:
            task.cancel()
        if pending_memory_tasks:
            await asyncio.gather(*pending_memory_tasks, return_exceptions=True)
        if pending_image_tasks:
            await asyncio.gather(*pending_image_tasks, return_exceptions=True)
        await kobold_client.close()
        await tagger_client.close()
        await comfy_client.close()


app = FastAPI(
    title=SERVICE_NAME,
    version=APP_VERSION,
    description="Local roleplay chat and image generation orchestration service.",
    lifespan=lifespan,
)
app.mount("/images", StaticFiles(directory=str(COMFY_OUTPUT_DIR)), name="images")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _health_payload(request: Request) -> dict[str, Any]:
    report: HardwareReport | None = getattr(request.app.state, "hardware_report", None)
    started_at: float = getattr(request.app.state, "started_at", time.monotonic())
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": APP_VERSION,
        "uptime_seconds": round(time.monotonic() - started_at, 3),
        "hardware": asdict(report) if report is not None else None,
        "hardware_error": getattr(request.app.state, "hardware_error", None),
        "chat": {
            "websocket": "/ws/chat",
            "active_connections": manager.active_count,
        },
        "kobold": {
            "base_url": kobold_client.base_url,
            "client_ready": kobold_client.is_started,
            "error": getattr(request.app.state, "kobold_error", None),
        },
        "tagger": {
            "base_url": tagger_client.base_url,
            "client_ready": tagger_client.is_started,
            "error": getattr(request.app.state, "tagger_error", None),
        },
        "comfy": {
            "base_url": comfy_client.base_url,
            "client_ready": comfy_client.is_started,
            "workflow": str(comfy_client.workflow_path),
            "prompt_node_id": comfy_client.prompt_node_id,
            "width": comfy_client.width,
            "height": comfy_client.height,
            "steps": comfy_client.steps,
            "random_seed": comfy_client.random_seed,
            "output_dir": str(COMFY_OUTPUT_DIR),
            "error": getattr(request.app.state, "comfy_error", None),
        },
        "images": "/images",
        "database": {
            "path": str(database.path),
            "ready": database.is_initialized,
            "error": getattr(request.app.state, "db_error", None),
        },
    }


@app.get("/health", tags=["system"], summary="Service and hardware health")
async def health(request: Request) -> dict[str, Any]:
    return _health_payload(request)


@app.get("/api/health", tags=["system"], include_in_schema=False)
async def api_health(request: Request) -> dict[str, Any]:
    """Versioned alias for monitoring and the frontend."""
    return _health_payload(request)


@app.get("/api/ui-config", tags=["system"], summary="Frontend UI preferences")
async def ui_config() -> dict[str, Any]:
    ui_language = "ru"
    rp_model_name = ""
    tagger_model_name = ""
    config_path = PROJECT_ROOT / "config.json"
    if config_path.is_file():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            lang = str(raw.get("ui_language", "")).strip().casefold()
            if lang in {"ru", "en"}:
                ui_language = lang
            paths = raw.get("paths") or {}
            rp_raw = str(paths.get("rp_model", "") or "").strip()
            tg_raw = str(paths.get("boorunl_model", "") or "").strip()
            if rp_raw:
                rp_model_name = Path(rp_raw).stem
            if tg_raw:
                tagger_model_name = Path(tg_raw).stem
        except (OSError, ValueError):
            pass
    return {
        "ui_language": ui_language,
        "streaming": STREAM_CHAT,
        "version": APP_VERSION,
        "rp_model_name": rp_model_name,
        "tagger_model_name": tagger_model_name,
    }


def _request_db(request: Request) -> Database:
    store = getattr(request.app.state, "db", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Database is not ready.")
    return store


def _detect_image_extension(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _validate_avatar_url(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("/static/avatars/"):
        filename = text[len("/static/avatars/") :]
        if (
            filename
            and "/" not in filename
            and "\\" not in filename
            and ".." not in filename
        ):
            return text
    raise HTTPException(
        status_code=422,
        detail="avatar_url must be empty or a /static/avatars/<file> path.",
    )


async def _cleanup_unused_avatar(store: Database, avatar_url: str) -> None:
    text = str(avatar_url or "").strip()
    if not text.startswith("/static/avatars/"):
        return
    filename = text[len("/static/avatars/") :]
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return
    try:
        refs = await store.count_avatar_references(text)
    except DatabaseError:
        return
    if refs > 0:
        return
    target = (AVATAR_DIR / filename).resolve()
    try:
        target.relative_to(AVATAR_DIR.resolve())
    except ValueError:
        return
    target.unlink(missing_ok=True)


@app.get("/api/characters", tags=["characters"])
async def list_characters(request: Request) -> list[dict[str, Any]]:
    store = _request_db(request)
    try:
        return await store.list_characters()
    except DatabaseError as exc:
        logger.exception("Failed to list characters")
        raise HTTPException(
            status_code=500, detail="Could not load characters."
        ) from exc


@app.post("/api/characters", tags=["characters"], status_code=201)
async def create_character(
    payload: CharacterCreateRequest,
    request: Request,
) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Character name is required.")

    avatar_url = _validate_avatar_url(payload.avatar_url)
    store = _request_db(request)
    try:
        return await store.create_character(
            name=name,
            description=payload.description,
            initial_scenario=payload.initial_scenario,
            avatar_url=avatar_url,
        )
    except DatabaseError as exc:
        logger.exception("Failed to create character")
        raise HTTPException(
            status_code=500, detail="Could not create character."
        ) from exc


@app.put("/api/characters/{character_id}", tags=["characters"])
async def update_character(
    character_id: int,
    payload: CharacterCreateRequest,
    request: Request,
) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Character name is required.")

    avatar_url = _validate_avatar_url(payload.avatar_url)
    store = _request_db(request)
    try:
        existing = await store.get_character(character_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Character not found.")
        updated = await store.update_character(
            character_id=character_id,
            name=name,
            description=payload.description,
            initial_scenario=payload.initial_scenario,
            avatar_url=avatar_url,
        )
    except CharacterNotFound as exc:
        raise HTTPException(status_code=404, detail="Character not found.") from exc
    except DatabaseError as exc:
        logger.exception("Failed to update character %s", character_id)
        raise HTTPException(
            status_code=500, detail="Could not update character."
        ) from exc
    old_avatar = str(existing.get("avatar_url") or "")
    if old_avatar and old_avatar != avatar_url:
        await _cleanup_unused_avatar(store, old_avatar)
    return updated


@app.delete("/api/characters/{character_id}", tags=["characters"])
async def delete_character(
    character_id: int,
    request: Request,
) -> dict[str, Any]:
    store = _request_db(request)
    try:
        existing = await store.get_character(character_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Character not found.")
        await store.delete_character(character_id)
    except CharacterNotFound as exc:
        raise HTTPException(status_code=404, detail="Character not found.") from exc
    except DatabaseError as exc:
        logger.exception("Failed to delete character %s", character_id)
        raise HTTPException(
            status_code=500, detail="Could not delete character."
        ) from exc
    await _cleanup_unused_avatar(store, str(existing.get("avatar_url") or ""))
    return {"deleted": True, "id": character_id}


@app.get(
    "/api/characters/{character_id}/sessions",
    tags=["sessions"],
)
async def list_character_sessions(
    character_id: int,
    request: Request,
) -> list[dict[str, Any]]:
    store = _request_db(request)
    try:
        character = await store.get_character(character_id)
        if character is None:
            raise HTTPException(status_code=404, detail="Character not found.")
        return await store.list_sessions(character_id)
    except HTTPException:
        raise
    except DatabaseError as exc:
        logger.exception("Failed to list sessions for character %s", character_id)
        raise HTTPException(
            status_code=500, detail="Could not load sessions."
        ) from exc


@app.post(
    "/api/characters/{character_id}/sessions",
    tags=["sessions"],
    status_code=201,
)
async def create_character_session(
    character_id: int,
    request: Request,
) -> dict[str, Any]:
    store = _request_db(request)
    try:
        return await store.create_session(character_id)
    except CharacterNotFound as exc:
        raise HTTPException(status_code=404, detail="Character not found.") from exc
    except DatabaseError as exc:
        logger.exception("Failed to create session for character %s", character_id)
        raise HTTPException(
            status_code=500, detail="Could not create session."
        ) from exc


@app.get("/api/sessions/{session_id}/messages", tags=["sessions"])
async def get_session_messages(
    session_id: int,
    request: Request,
) -> list[dict[str, Any]]:
    store = _request_db(request)
    try:
        session = await store.get_session(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        return await store.list_messages(session_id)
    except HTTPException:
        raise
    except DatabaseError as exc:
        logger.exception("Failed to load messages for session %s", session_id)
        raise HTTPException(
            status_code=500, detail="Could not load messages."
        ) from exc


@app.get("/api/sessions/{session_id}/memory", tags=["sessions"])
async def get_session_memory(
    session_id: int,
    request: Request,
) -> dict[str, Any]:
    """Read-only debug view of the session's rolling long-term memory."""
    store = _request_db(request)
    try:
        summary = await store.get_session_summary(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail="Session not found.") from None
    except DatabaseError as exc:
        logger.exception("Failed to load memory for session %s", session_id)
        raise HTTPException(
            status_code=500, detail="Could not load session memory."
        ) from exc
    return {"session_id": session_id, "summary": summary}


@app.put("/api/sessions/{session_id}/memory", tags=["sessions"])
async def update_session_memory(
    session_id: int,
    payload: SessionMemoryUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """Update or clear the session's rolling long-term memory."""
    store = _request_db(request)
    normalized = _normalize_summary(payload.summary) if payload.summary.strip() else ""
    try:
        summary = await store.set_session_summary(session_id, normalized)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail="Session not found.") from None
    except DatabaseError as exc:
        logger.exception("Failed to update memory for session %s", session_id)
        raise HTTPException(
            status_code=500, detail="Could not update session memory."
        ) from exc
    return {"session_id": session_id, "summary": summary}


@app.delete("/api/sessions/{session_id}", tags=["sessions"])
async def delete_session(
    session_id: int,
    request: Request,
) -> dict[str, Any]:
    store = _request_db(request)
    try:
        await store.delete_session(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail="Session not found.") from None
    except DatabaseError as exc:
        logger.exception("Failed to delete session %s", session_id)
        raise HTTPException(
            status_code=500, detail="Could not delete session."
        ) from exc
    return {"deleted": True, "id": session_id}


@app.delete("/api/messages/{message_id}", tags=["sessions"])
async def delete_message(
    message_id: int,
    request: Request,
) -> dict[str, Any]:
    store = _request_db(request)
    try:
        await store.delete_message(message_id)
    except MessageNotFound:
        raise HTTPException(status_code=404, detail="Message not found.") from None
    except DatabaseError as exc:
        logger.exception("Failed to delete message %s", message_id)
        raise HTTPException(
            status_code=500, detail="Could not delete message."
        ) from exc
    return {"deleted": True, "id": message_id}


@app.post("/api/upload_avatar", tags=["characters"])
async def upload_avatar(file: UploadFile = File(...)) -> dict[str, str]:
    try:
        data = await file.read(MAX_AVATAR_BYTES + 1)
    finally:
        await file.close()

    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Avatar exceeds the {MAX_AVATAR_BYTES // (1024 * 1024)} MB limit.",
        )

    extension = _detect_image_extension(data)
    if extension is None:
        raise HTTPException(
            status_code=400,
            detail="Unsupported image format. Use PNG, JPEG, WebP, or GIF.",
        )

    filename = f"{uuid.uuid4().hex}{extension}"
    destination = AVATAR_DIR / filename
    try:
        with destination.open("wb") as output:
            shutil.copyfileobj(io.BytesIO(data), output)
    except OSError as exc:
        destination.unlink(missing_ok=True)
        logger.exception("Failed to save avatar")
        raise HTTPException(
            status_code=500, detail="Could not save the avatar."
        ) from exc

    return {"avatar_url": f"/static/avatars/{filename}"}


async def _update_session_summary(
    session_id: int,
    connection_id: str,
    kobold: Any,
    store: Database,
    messages: list[dict[str, Any]],
) -> None:
    """Update rolling memory without touching RP history or the WS stream."""
    logger.info(
        "Updating long-term memory for session %s (connection %s)",
        session_id,
        connection_id,
    )
    try:
        async with summary_lock:
            try:
                previous_summary = await store.get_session_summary(session_id)
            except asyncio.CancelledError:
                raise
            except SessionNotFound:
                logger.warning(
                    "Session %s disappeared before long-term memory update.",
                    session_id,
                )
                return
            except DatabaseError:
                logger.warning(
                    "Could not load previous memory for session %s",
                    session_id,
                    exc_info=True,
                )
                return

            prompt = _build_summary_prompt(previous_summary, messages)
            try:
                raw_summary = await kobold.generate(
                    prompt,
                    max_length=SUMMARY_MAX_LENGTH,
                    temperature=SUMMARY_TEMPERATURE,
                )
            except asyncio.CancelledError:
                raise
            except KoboldError as exc:
                logger.warning(
                    "Long-term memory update failed for session %s: %s",
                    session_id,
                    exc,
                )
                return
            except Exception:
                logger.warning(
                    "Unexpected long-term memory update failure for session %s",
                    session_id,
                    exc_info=True,
                )
                return

            logger.info(
                "Summary raw output for session %s: %r",
                session_id,
                raw_summary,
            )
            summary = _normalize_summary(raw_summary)
            if not summary:
                logger.warning(
                    "Long-term memory update for session %s returned an empty "
                    "summary; keeping the previous one.",
                    session_id,
                )
                return

            try:
                await store.set_session_summary(session_id, summary)
            except asyncio.CancelledError:
                raise
            except SessionNotFound:
                logger.warning(
                    "Session %s disappeared while saving long-term memory.",
                    session_id,
                )
                return
            except DatabaseError:
                logger.warning(
                    "Could not save long-term memory for session %s",
                    session_id,
                    exc_info=True,
                )
                return

            logger.info(
                "Updated long-term memory for session %s (connection %s)",
                session_id,
                connection_id,
            )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning(
            "Unhandled long-term memory error for session %s",
            session_id,
            exc_info=True,
        )


async def _generate_scene_image(
    websocket: WebSocket,
    connection_id: str,
    tagger: Any,
    comfy: Any,
    kobold: Any,
    store: Database,
    assistant_message_id: int,
    character: dict[str, Any],
    current_action: str,
    assistant_reply: str = "",
) -> None:
    """Background translate -> BooruNL -> ComfyUI job."""
    logger.info("Translating scene for image generation for %s", connection_id)
    character_name = str(character.get("name", "")).strip()
    character_description = str(character.get("description", "")).strip()
    image_action = _sanitize_image_action(current_action)

    english_scene = ""
    try:
        translation_prompt = _build_translation_prompt(
            character_description or character_name,
            current_action,
            assistant_reply,
        )
        translation_raw = await kobold.generate(
            translation_prompt,
            max_length=100,
            temperature=0.2,
            stop_sequence=["\n", "###"],
        )
        logger.info(
            "Raw translation output for %s: %r",
            connection_id,
            translation_raw,
        )
        english_scene = re.sub(r"\s+", " ", translation_raw).strip().strip("\"'")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning(
            "Scene translation failed for %s: %s",
            connection_id,
            exc,
        )

    tags = ""
    if english_scene:
        logger.info("English visual scene for %s: %s", connection_id, english_scene)
        try:
            tags = await tagger.generate_tags(english_scene)
        except asyncio.CancelledError:
            raise
        except TaggerError as exc:
            logger.warning(
                "BooruNL tagging failed for %s: %s",
                connection_id,
                exc,
            )
        except Exception:
            logger.exception("Unexpected BooruNL error for %s", connection_id)
    else:
        logger.warning(
            "No English translation for %s; skipping BooruNL.",
            connection_id,
        )

    tags = tags.strip() if isinstance(tags, str) else ""
    logger.info(
        "BooruNL final cleaned tags for %s: %s",
        connection_id,
        tags or "<empty>",
    )
    if tags:
        image_prompt = _compose_image_prompt(tags)
        if manager.is_connected(websocket):
            await manager.send_json(
                websocket,
                {
                    "type": "tags_ready",
                    "tags": tags,
                    "connection_id": connection_id,
                },
            )
    else:
        image_prompt = _fallback_image_prompt(
            character_name,
            image_action,
            assistant_reply,
        )
        logger.warning(
            "Using fallback image prompt for %s: %s",
            connection_id,
            image_prompt,
        )

    if manager.is_connected(websocket):
        await manager.send_json(
            websocket,
            {
                "type": "image_generating",
                "message_id": assistant_message_id,
                "connection_id": connection_id,
            },
        )

    logger.info("Rendering ComfyUI image for %s", connection_id)
    logger.info("Final image prompt for %s: %s", connection_id, image_prompt)
    try:
        image_path = await comfy.generate_image(image_prompt)
    except ComfyError as exc:
        logger.warning("ComfyUI generation failed for %s: %s", connection_id, exc)
        if manager.is_connected(websocket):
            await manager.send_json(
                websocket,
                {
                    "type": "image_error",
                    "code": exc.code,
                    "message": str(exc),
                    "message_id": assistant_message_id,
                    "connection_id": connection_id,
                },
            )
        return
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Unexpected ComfyUI error for %s", connection_id)
        if manager.is_connected(websocket):
            await manager.send_json(
                websocket,
                {
                    "type": "image_error",
                    "code": "comfy_error",
                    "message": "Image generation failed. Check the server logs.",
                    "message_id": assistant_message_id,
                    "connection_id": connection_id,
                },
            )
        return

    image_url = image_web_url(image_path)
    if not image_url:
        logger.warning(
            "ComfyUI returned an invalid image reference for %s: %r",
            connection_id,
            image_path,
        )
        if manager.is_connected(websocket):
            await manager.send_json(
                websocket,
                {
                    "type": "image_error",
                    "code": "comfy_bad_response",
                    "message": "ComfyUI returned an invalid image reference.",
                    "message_id": assistant_message_id,
                    "connection_id": connection_id,
                },
            )
        return

    image_filename = unquote(image_url[len("/images/") :])
    logger.info("ComfyUI image for %s: %s", connection_id, image_url)
    try:
        await store.set_message_image(assistant_message_id, image_url)
    except DatabaseError:
        logger.exception(
            "Failed to attach image URL to message %s", assistant_message_id
        )

    if manager.is_connected(websocket):
        await manager.send_json(
            websocket,
            {
                "type": "image_ready",
                "url": image_url,
                "filename": image_filename,
                "tags": tags,
                "prompt": image_prompt,
                "fallback": not bool(tags),
                "message_id": assistant_message_id,
                "connection_id": connection_id,
            },
        )


@app.post(
    "/api/tagger/test",
    tags=["tagger"],
    summary="Generate Danbooru tags with BooruNL",
)
@app.post("/api/qwen/test", tags=["tagger"], include_in_schema=False)
async def tagger_test(
    payload: TaggerTestRequest,
    request: Request,
) -> dict[str, Any]:
    tagger = getattr(request.app.state, "tagger", tagger_client)
    try:
        tags = await tagger.generate_tags(payload.english_scene_text)
    except TaggerError as exc:
        logger.warning("BooruNL test endpoint failed: %s", exc)
        raise HTTPException(
            status_code=502,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    tag_list = [tag for tag in tags.split(", ") if tag]
    return {"tags": tags, "count": len(tag_list)}


def _parse_session_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        session_id = int(value)
    except (TypeError, ValueError):
        return None
    return session_id if session_id > 0 else None


async def _resolve_ws_session(
    websocket: WebSocket,
) -> tuple[int | None, dict[str, Any] | None]:
    raw_query = websocket.query_params.get("session_id")
    if raw_query is not None:
        session_id = _parse_session_id(raw_query)
        if session_id is None:
            await manager.send_json(
                websocket,
                {
                    "type": "error",
                    "code": "invalid_session_id",
                    "message": "session_id must be a positive integer.",
                },
            )
            return None, None
        return session_id, None

    if not await manager.send_json(
        websocket,
        {
            "type": "session_required",
            "message": (
                'Connect with ?session_id=N or send '
                '{"type":"session","session_id":N} first.'
            ),
        },
    ):
        return None, None

    raw = await websocket.receive_text()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict):
        await manager.send_json(
            websocket,
            {
                "type": "error",
                "code": "session_required",
                "message": "The first message must contain a positive session_id.",
            },
        )
        return None, None

    session_id = _parse_session_id(payload.get("session_id"))
    if session_id is None:
        await manager.send_json(
            websocket,
            {
                "type": "error",
                "code": "invalid_session_id",
                "message": "session_id must be a positive integer.",
            },
        )
        return None, None

    message_type = str(payload.get("type", "chat")).strip().lower() or "chat"
    pending = (
        payload
        if message_type == "chat" and isinstance(payload.get("message"), str)
        else None
    )
    return session_id, pending


_SCENE_TAIL_HOLD = 12


async def _generate_reply_text(
    websocket: WebSocket,
    connection_id: str,
    kobold: Any,
    prompt: str,
) -> str:
    """Generate a reply, streaming safe deltas to the socket when supported."""
    if not STREAM_CHAT or not hasattr(kobold, "generate_stream"):
        return await kobold.generate(prompt)

    chunks: list[str] = []
    pending = ""
    sent_any = False

    async for token in kobold.generate_stream(prompt):
        if not token:
            continue
        chunks.append(token)
        pending += token
        if len(pending) > _SCENE_TAIL_HOLD:
            emit_raw = pending[:-_SCENE_TAIL_HOLD]
            pending = pending[-_SCENE_TAIL_HOLD:]
            emit_clean = _SCENE_TAG_RE.sub("", emit_raw)
            if emit_clean:
                sent_any = True
                await manager.send_json(
                    websocket,
                    {
                        "type": "chat_delta",
                        "delta": emit_clean,
                        "connection_id": connection_id,
                    },
                )

    if pending:
        emit_clean = _SCENE_TAG_RE.sub("", pending)
        if emit_clean and sent_any:
            await manager.send_json(
                websocket,
                {
                    "type": "chat_delta",
                    "delta": emit_clean,
                    "connection_id": connection_id,
                },
            )

    return "".join(chunks)


@app.websocket("/ws/chat")
async def chat_websocket(websocket: WebSocket) -> None:
    connection_id = await manager.connect(websocket)
    history: list[dict[str, Any]] = []
    logger.info(
        "WebSocket connected: %s (active=%d)",
        connection_id,
        manager.active_count,
    )

    try:
        session_id, pending_payload = await _resolve_ws_session(websocket)
        if session_id is None:
            await websocket.close(code=1008)
            return

        store = getattr(websocket.app.state, "db", None)
        if store is None:
            await manager.send_json(
                websocket,
                {
                    "type": "error",
                    "code": "database_unavailable",
                    "message": "The character database is not ready.",
                },
            )
            await websocket.close(code=1011)
            return

        try:
            session_record = await store.get_session_with_character(session_id)
            if session_record is None:
                await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "session_not_found",
                        "message": f"Session {session_id} does not exist.",
                    },
                )
                await websocket.close(code=1008)
                return
            history = await store.list_messages(session_id)
        except DatabaseError:
            logger.exception("Failed to load session %s", session_id)
            await manager.send_json(
                websocket,
                {
                    "type": "error",
                    "code": "database_error",
                    "message": "Could not load this session.",
                },
            )
            await websocket.close(code=1011)
            return

        character = {
            "id": session_record["character_id"],
            "name": session_record["name"],
            "description": session_record["description"],
            "initial_scenario": session_record["initial_scenario"],
            "avatar_url": session_record["avatar_url"],
        }

        if not await manager.send_json(
            websocket,
            {
                "type": "connected",
                "connection_id": connection_id,
                "active_connections": manager.active_count,
                "session_id": session_id,
                "character": {
                    "id": character["id"],
                    "name": character["name"],
                    "avatar_url": character["avatar_url"],
                },
                "message": 'Send {"type":"chat","message":"..."} to continue.',
            },
        ):
            return

        while True:
            if pending_payload is not None:
                payload = pending_payload
                pending_payload = None
            else:
                raw = await websocket.receive_text()
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    payload = None

            if not isinstance(payload, dict):
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "invalid_json",
                        "message": (
                            'Send a JSON object such as '
                            '{"type":"chat","message":"Hello"}.'
                        ),
                    },
                ):
                    break
                continue

            raw_type = payload.get("type", "chat")
            if not isinstance(raw_type, str):
                raw_type = ""
            message_type = raw_type.strip().lower() or "chat"

            if message_type == "ping":
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "pong",
                        "active_connections": manager.active_count,
                    },
                ):
                    break
                continue

            if message_type != "chat":
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "unsupported_type",
                        "message": f"Unsupported message type: {message_type!r}.",
                    },
                ):
                    break
                continue

            message = payload.get("message")
            if not isinstance(message, str) or not message.strip():
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "invalid_message",
                        "message": "The 'message' field must be a non-empty string.",
                    },
                ):
                    break
                continue
            message = message.strip()
            if len(message) > MAX_USER_MESSAGE_CHARS:
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "message_too_long",
                        "message": (
                            f"Message exceeds {MAX_USER_MESSAGE_CHARS} characters."
                        ),
                    },
                ):
                    break
                continue

            try:
                user_record = await store.add_message(session_id, "user", message)
            except DatabaseError:
                logger.exception("Failed to save user message for session %s", session_id)
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "database_error",
                        "message": "Could not save your message.",
                    },
                ):
                    break
                continue
            history.append(user_record)

            if not await manager.send_json(
                websocket, {"type": "status", "status": "generating"}
            ):
                break

            try:
                history = await store.list_messages(session_id)
                session_summary = await store.get_session_summary(session_id)
            except SessionNotFound:
                session_summary = ""
            except DatabaseError:
                logger.exception(
                    "Failed to reload session state for %s",
                    session_id,
                )
                session_summary = ""

            prompt = _build_character_prompt(character, history, session_summary)
            kobold = getattr(websocket.app.state, "kobold", kobold_client)
            try:
                reply = await _generate_reply_text(
                    websocket, connection_id, kobold, prompt
                )
            except KoboldError as exc:
                logger.warning(
                    "KoboldCpp generation failed for %s: %s", connection_id, exc
                )
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": exc.code,
                        "message": str(exc),
                    },
                ):
                    break
                continue
            except Exception:
                logger.exception("Unexpected generation error for %s", connection_id)
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "internal_error",
                        "message": (
                            "The server failed to generate a reply. "
                            "Check the server logs."
                        ),
                    },
                ):
                    break
                continue

            raw_reply = reply.strip()
            if not raw_reply:
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "kobold_bad_response",
                        "message": "KoboldCpp returned an empty reply.",
                    },
                ):
                    break
                continue

            scene_triggered = bool(_SCENE_TAG_RE.search(raw_reply)) or (
                "/photo" in message.casefold()
            )
            reply = _SCENE_TAG_RE.sub("", raw_reply)
            reply = re.sub(r"[ \t]{2,}", " ", reply).strip()

            try:
                assistant_record = await store.add_message(
                    session_id, "assistant", reply
                )
            except DatabaseError:
                logger.exception(
                    "Failed to save assistant message for session %s", session_id
                )
                if not await manager.send_json(
                    websocket,
                    {
                        "type": "error",
                        "code": "database_error",
                        "message": "Could not save the assistant reply.",
                    },
                ):
                    break
                continue
            history.append(assistant_record)

            if not await manager.send_json(
                websocket,
                {
                    "type": "chat",
                    "message": reply,
                    "message_id": assistant_record["id"],
                    "connection_id": connection_id,
                },
            ):
                break

            if scene_triggered:
                tagger = getattr(websocket.app.state, "tagger", tagger_client)
                comfy = getattr(websocket.app.state, "comfy", comfy_client)
                task = asyncio.create_task(
                    _generate_scene_image(
                        websocket,
                        connection_id,
                        tagger,
                        comfy,
                        kobold,
                        store,
                        assistant_record["id"],
                        character,
                        message,
                        reply,
                    ),
                    name=f"scene-image-{connection_id}",
                )
                image_tasks.add(task)
                task.add_done_callback(image_tasks.discard)

            try:
                message_count = await store.count_messages(session_id)
            except DatabaseError:
                logger.exception(
                    "Failed to count messages for session %s",
                    session_id,
                )
                message_count = 0

            if message_count and message_count % SUMMARY_EVERY_MESSAGES == 0:
                summary_messages = list(history[-SUMMARY_EVERY_MESSAGES:])
                summary_task = asyncio.create_task(
                    _update_session_summary(
                        session_id,
                        connection_id,
                        kobold,
                        store,
                        summary_messages,
                    ),
                    name=f"session-summary-{session_id}",
                )
                memory_tasks.add(summary_task)
                summary_task.add_done_callback(memory_tasks.discard)

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: %s", connection_id)
    except Exception:
        logger.exception("WebSocket failure for %s", connection_id)
    finally:
        await manager.disconnect(websocket)
        logger.info(
            "WebSocket closed: %s (active=%d)",
            connection_id,
            manager.active_count,
        )


@app.get("/", include_in_schema=False)
async def root() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
    uvicorn.run(app, host=HOST, port=PORT)
