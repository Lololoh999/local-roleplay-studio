"""Async SQLite persistence for characters, chat sessions, and messages."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote, urlsplit

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "roleplay.db"


def _image_basename(value: str) -> str:
    text = value.strip()
    if text.casefold().startswith("file:"):
        try:
            parsed = urlsplit(text)
        except ValueError:
            parsed = None
        text = unquote(parsed.path if parsed is not None else text)
    text = text.replace("\\", "/").rstrip("/")
    return text.rsplit("/", 1)[-1] if text else ""


def normalize_stored_image_url(value: str | None) -> str | None:
    """Map legacy local/file image paths to a relative /images/... URL."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return ""
    if text.startswith("/images/"):
        return text
    if re.match(r"^(?:https?:|data:|blob:)", text, re.IGNORECASE):
        return text
    # Absolute/file paths, drive paths, UNC paths, bare names and old
    # relative file paths all map to the output basename.
    name = _image_basename(text)
    return f"/images/{name}" if name else text

SCHEMA = """
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    initial_scenario TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (character_id) REFERENCES characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    image_url TEXT,
    timestamp DATETIME NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_character
    ON sessions(character_id);
CREATE INDEX IF NOT EXISTS idx_messages_session
    ON messages(session_id, id);
"""


def utc_now() -> str:
    """ISO 8601 UTC timestamp that sorts and parses cleanly."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DatabaseError(RuntimeError):
    """Base class for persistence errors."""


class NotFoundError(DatabaseError):
    pass


class CharacterNotFound(NotFoundError):
    pass


class SessionNotFound(NotFoundError):
    pass


class MessageNotFound(NotFoundError):
    pass


class Database:
    """Small async wrapper around short-lived SQLite connections.

    SQLite itself is synchronous, so each operation runs in a worker thread.
    Writes are serialized with an asyncio lock; WAL mode allows reads while a
    write is in progress.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        configured = path or os.getenv("LRS_DB_PATH") or str(DEFAULT_DB_PATH)
        self.path = Path(configured).expanduser().resolve()
        self._initialized = False
        self._init_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(self.path, timeout=30.0)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 5000")
            yield connection
            connection.commit()
        except sqlite3.Error as exc:
            if connection is not None:
                connection.rollback()
            raise DatabaseError(f"SQLite operation failed: {exc}") from exc
        except Exception:
            if connection is not None:
                connection.rollback()
            raise
        finally:
            if connection is not None:
                connection.close()

    def _initialize_sync(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
            connection.executescript(SCHEMA)
            # Older databases were created without sessions.summary. Adding the
            # column in place preserves every existing character, session, and
            # message while enabling long-term memory.
            session_columns = {
                str(row["name"])
                for row in connection.execute(
                    "PRAGMA table_info(sessions)"
                ).fetchall()
            }
            if "summary" not in session_columns:
                connection.execute(
                    "ALTER TABLE sessions "
                    "ADD COLUMN summary TEXT NOT NULL DEFAULT ''"
                )
            image_rows = connection.execute(
                "SELECT id, image_url FROM messages "
                "WHERE image_url IS NOT NULL AND image_url != ''"
            ).fetchall()
            normalized_images = 0
            for row in image_rows:
                old_value = str(row["image_url"])
                new_value = normalize_stored_image_url(old_value)
                if new_value and new_value != old_value:
                    connection.execute(
                        "UPDATE messages SET image_url = ? WHERE id = ?",
                        (new_value, row["id"]),
                    )
                    normalized_images += 1
            if normalized_images:
                logger.info(
                    "Normalized %d legacy image URL(s) to /images/...",
                    normalized_images,
                )

    async def initialize(self) -> None:
        if self._initialized:
            return
        async with self._init_lock:
            if self._initialized:
                return
            await asyncio.to_thread(self._initialize_sync)
            self._initialized = True

    async def _ensure_initialized(self) -> None:
        if not self._initialized:
            await self.initialize()

    # Characters

    def _create_character_sync(
        self,
        name: str,
        description: str,
        initial_scenario: str,
        avatar_url: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO characters (name, description, initial_scenario, avatar_url)
                VALUES (?, ?, ?, ?)
                """,
                (name, description, initial_scenario, avatar_url),
            )
            character_id = cursor.lastrowid
            row = connection.execute(
                "SELECT * FROM characters WHERE id = ?", (character_id,)
            ).fetchone()
        if row is None:
            raise DatabaseError("Character was inserted but could not be read back.")
        return dict(row)

    async def create_character(
        self,
        name: str,
        description: str = "",
        initial_scenario: str = "",
        avatar_url: str = "",
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        async with self._write_lock:
            return await asyncio.to_thread(
                self._create_character_sync,
                name.strip(),
                description.strip(),
                initial_scenario.strip(),
                avatar_url.strip(),
            )

    async def list_characters(self) -> list[dict[str, Any]]:
        await self._ensure_initialized()

        def read() -> list[dict[str, Any]]:
            with self._connection() as connection:
                rows = connection.execute(
                    "SELECT * FROM characters ORDER BY id ASC"
                ).fetchall()
            return [dict(row) for row in rows]

        return await asyncio.to_thread(read)

    async def get_character(self, character_id: int) -> dict[str, Any] | None:
        await self._ensure_initialized()

        def read() -> dict[str, Any] | None:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT * FROM characters WHERE id = ?", (character_id,)
                ).fetchone()
            return dict(row) if row is not None else None

        return await asyncio.to_thread(read)

    def _update_character_sync(
        self,
        character_id: int,
        name: str,
        description: str,
        initial_scenario: str,
        avatar_url: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE characters
                SET name = ?, description = ?, initial_scenario = ?, avatar_url = ?
                WHERE id = ?
                """,
                (name, description, initial_scenario, avatar_url, character_id),
            )
            if cursor.rowcount == 0:
                raise CharacterNotFound(f"Character {character_id} does not exist.")
            row = connection.execute(
                "SELECT * FROM characters WHERE id = ?", (character_id,)
            ).fetchone()
        if row is None:
            raise CharacterNotFound(f"Character {character_id} does not exist.")
        return dict(row)

    async def update_character(
        self,
        character_id: int,
        name: str,
        description: str = "",
        initial_scenario: str = "",
        avatar_url: str = "",
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        async with self._write_lock:
            return await asyncio.to_thread(
                self._update_character_sync,
                character_id,
                name.strip(),
                description.strip(),
                initial_scenario.strip(),
                avatar_url.strip(),
            )

    def _delete_character_sync(self, character_id: int) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM characters WHERE id = ?",
                (character_id,),
            )
            if cursor.rowcount == 0:
                raise CharacterNotFound(f"Character {character_id} does not exist.")

    async def delete_character(self, character_id: int) -> None:
        await self._ensure_initialized()
        async with self._write_lock:
            await asyncio.to_thread(self._delete_character_sync, character_id)

    # Sessions

    def _create_session_sync(self, character_id: int) -> dict[str, Any]:
        with self._connection() as connection:
            character = connection.execute(
                "SELECT id FROM characters WHERE id = ?", (character_id,)
            ).fetchone()
            if character is None:
                raise CharacterNotFound(f"Character {character_id} does not exist.")

            created_at = utc_now()
            cursor = connection.execute(
                "INSERT INTO sessions (character_id, created_at) VALUES (?, ?)",
                (character_id, created_at),
            )
            session_id = cursor.lastrowid
            row = connection.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            raise DatabaseError("Session was inserted but could not be read back.")
        return dict(row)

    async def create_session(self, character_id: int) -> dict[str, Any]:
        await self._ensure_initialized()
        async with self._write_lock:
            return await asyncio.to_thread(self._create_session_sync, character_id)

    async def list_sessions(self, character_id: int) -> list[dict[str, Any]]:
        await self._ensure_initialized()

        def read() -> list[dict[str, Any]]:
            with self._connection() as connection:
                rows = connection.execute(
                    """
                    SELECT
                        s.*,
                        COUNT(m.id) AS message_count
                    FROM sessions AS s
                    LEFT JOIN messages AS m ON m.session_id = s.id
                    WHERE s.character_id = ?
                    GROUP BY s.id
                    ORDER BY s.id DESC
                    """,
                    (character_id,),
                ).fetchall()
            return [dict(row) for row in rows]

        return await asyncio.to_thread(read)

    def _delete_session_sync(self, session_id: int) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE id = ?",
                (session_id,),
            )
            if cursor.rowcount == 0:
                raise SessionNotFound(f"Session {session_id} does not exist.")

    async def delete_session(self, session_id: int) -> None:
        await self._ensure_initialized()
        async with self._write_lock:
            await asyncio.to_thread(self._delete_session_sync, session_id)

    async def count_avatar_references(self, avatar_url: str) -> int:
        await self._ensure_initialized()

        def read() -> int:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT COUNT(*) AS count FROM characters WHERE avatar_url = ?",
                    (avatar_url,),
                ).fetchone()
            return int(row["count"]) if row is not None else 0

        return await asyncio.to_thread(read)

    async def get_session(self, session_id: int) -> dict[str, Any] | None:
        await self._ensure_initialized()

        def read() -> dict[str, Any] | None:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT * FROM sessions WHERE id = ?", (session_id,)
                ).fetchone()
            return dict(row) if row is not None else None

        return await asyncio.to_thread(read)

    async def get_session_summary(self, session_id: int) -> str:
        await self._ensure_initialized()

        def read() -> str:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT summary FROM sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
            if row is None:
                raise SessionNotFound(f"Session {session_id} does not exist.")
            return str(row["summary"] or "")

        return await asyncio.to_thread(read)

    def _set_session_summary_sync(self, session_id: int, summary: str) -> str:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE sessions SET summary = ? WHERE id = ?",
                (summary, session_id),
            )
            if cursor.rowcount == 0:
                raise SessionNotFound(f"Session {session_id} does not exist.")
            row = connection.execute(
                "SELECT summary FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            raise SessionNotFound(f"Session {session_id} does not exist.")
        return str(row["summary"] or "")

    async def set_session_summary(
        self,
        session_id: int,
        summary: str,
    ) -> str:
        await self._ensure_initialized()
        normalized = summary.strip()
        async with self._write_lock:
            return await asyncio.to_thread(
                self._set_session_summary_sync,
                session_id,
                normalized,
            )

    async def get_session_with_character(
        self, session_id: int
    ) -> dict[str, Any] | None:
        await self._ensure_initialized()

        def read() -> dict[str, Any] | None:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT
                        s.id AS session_id,
                        s.character_id,
                        s.created_at AS session_created_at,
                        c.name,
                        c.description,
                        c.initial_scenario,
                        c.avatar_url
                    FROM sessions AS s
                    JOIN characters AS c ON c.id = s.character_id
                    WHERE s.id = ?
                    """,
                    (session_id,),
                ).fetchone()
            return dict(row) if row is not None else None

        return await asyncio.to_thread(read)

    # Messages

    def _add_message_sync(
        self,
        session_id: int,
        role: str,
        content: str,
        image_url: str | None,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            session = connection.execute(
                "SELECT id FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise SessionNotFound(f"Session {session_id} does not exist.")

            timestamp = utc_now()
            cursor = connection.execute(
                """
                INSERT INTO messages (session_id, role, content, image_url, timestamp)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, role, content, image_url, timestamp),
            )
            message_id = cursor.lastrowid
            row = connection.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        if row is None:
            raise DatabaseError("Message was inserted but could not be read back.")
        return dict(row)

    async def add_message(
        self,
        session_id: int,
        role: str,
        content: str,
        image_url: str | None = None,
    ) -> dict[str, Any]:
        if role not in {"user", "assistant", "system"}:
            raise ValueError(f"Unsupported message role: {role!r}")
        await self._ensure_initialized()
        normalized_image_url = normalize_stored_image_url(image_url) or None
        async with self._write_lock:
            return await asyncio.to_thread(
                self._add_message_sync,
                session_id,
                role,
                content,
                normalized_image_url,
            )

    async def list_messages(self, session_id: int) -> list[dict[str, Any]]:
        await self._ensure_initialized()

        def read() -> list[dict[str, Any]]:
            with self._connection() as connection:
                rows = connection.execute(
                    """
                    SELECT * FROM messages
                    WHERE session_id = ?
                    ORDER BY id ASC
                    """,
                    (session_id,),
                ).fetchall()
            return [dict(row) for row in rows]

        return await asyncio.to_thread(read)

    async def count_messages(self, session_id: int) -> int:
        await self._ensure_initialized()

        def read() -> int:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT COUNT(*) AS count FROM messages "
                    "WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
            return int(row["count"]) if row is not None else 0

        return await asyncio.to_thread(read)

    def _set_message_image_sync(
        self, message_id: int, image_url: str
    ) -> dict[str, Any]:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE messages SET image_url = ? WHERE id = ?",
                (image_url, message_id),
            )
            if cursor.rowcount == 0:
                raise MessageNotFound(f"Message {message_id} does not exist.")
            row = connection.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        if row is None:
            raise MessageNotFound(f"Message {message_id} does not exist.")
        return dict(row)

    async def set_message_image(
        self, message_id: int, image_url: str
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        normalized_image_url = normalize_stored_image_url(image_url) or ""
        async with self._write_lock:
            return await asyncio.to_thread(
                self._set_message_image_sync,
                message_id,
                normalized_image_url,
            )

    def _delete_message_sync(self, message_id: int) -> None:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM messages WHERE id = ?",
                (message_id,),
            )
            if cursor.rowcount == 0:
                raise MessageNotFound(f"Message {message_id} does not exist.")

    async def delete_message(self, message_id: int) -> None:
        await self._ensure_initialized()
        async with self._write_lock:
            await asyncio.to_thread(self._delete_message_sync, message_id)
