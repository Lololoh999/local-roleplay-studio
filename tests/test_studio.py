"""Automated test suite for Local Roleplay Studio."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ensure tempfile works even when the OS default %TEMP% is restricted
_TEST_TMP = PROJECT_ROOT / "tests" / ".tmp_work"
_TEST_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TEST_TMP)

import httpx
from fastapi.testclient import TestClient

import bootstrap
import comfy_api
import config_manager
import database
import engine_launcher
import installer_wizard
import kobold_api
import main as app_main
import tagger_api


class DatabaseTests(unittest.TestCase):
    def test_crud_cascade_memory_and_migration(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / "legacy.db"
                # Create an older schema without sessions.summary and with legacy image URLs
                conn = sqlite3.connect(db_path)
                conn.executescript(
                    """
                    CREATE TABLE characters (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        initial_scenario TEXT NOT NULL DEFAULT '',
                        avatar_url TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        character_id INTEGER NOT NULL,
                        created_at DATETIME NOT NULL
                    );
                    CREATE TABLE messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id INTEGER NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        image_url TEXT,
                        timestamp DATETIME NOT NULL,
                        FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                    );
                    INSERT INTO characters (name) VALUES ('Aria');
                    INSERT INTO sessions (character_id, created_at) VALUES (1, '2026-01-01T00:00:00+00:00');
                    INSERT INTO messages (session_id, role, content, image_url, timestamp)
                    VALUES (1, 'assistant', 'Hi', 'file:///C:/ComfyUI/output/scene_01.png', '2026-01-01T00:00:01+00:00');
                    """
                )
                conn.commit()
                conn.close()

                db = database.Database(db_path)
                await db.initialize()

                messages = await db.list_messages(1)
                self.assertEqual(len(messages), 1)
                self.assertEqual(messages[0]["image_url"], "/images/scene_01.png")

                self.assertEqual(await db.get_session_summary(1), "")
                await db.set_session_summary(1, "- Встретились у костра")
                self.assertEqual(
                    await db.get_session_summary(1), "- Встретились у костра"
                )

                sessions = await db.list_sessions(1)
                self.assertEqual(sessions[0]["message_count"], 1)

                msg2 = await db.add_message(1, "user", "Привет")
                await db.delete_message(msg2["id"])
                self.assertEqual(len(await db.list_messages(1)), 1)

                await db.delete_session(1)
                self.assertIsNone(await db.get_session(1))
                self.assertEqual(await db.list_messages(1), [])

        asyncio.run(run())


class TaggerAndKoboldTests(unittest.TestCase):
    def test_clean_danbooru_tags(self) -> None:
        raw = (
            "<think>thinking process</think>\n"
            "Tags: 1girl, silver hair, silver hair, okay, the scene shows a forest, "
            "hooded cloak, glowing_eyes, dark forest, magic aura"
        )
        cleaned = tagger_api.clean_danbooru_tags(raw)
        self.assertEqual(
            cleaned,
            "1girl, silver hair, hooded cloak, glowing_eyes, dark forest, magic aura",
        )

    def test_clean_danbooru_tags_prose_fallback(self) -> None:
        raw = "She is wearing a crimson kimono standing beside a paper lantern."
        cleaned = tagger_api.clean_danbooru_tags(raw)
        self.assertIn("crimson", cleaned)
        self.assertIn("kimono", cleaned)
        self.assertIn("lantern", cleaned)

    def test_boorunl_fallback_to_openai_completions(self) -> None:
        async def run() -> None:
            calls: list[str] = []

            def handler(request: httpx.Request) -> httpx.Response:
                calls.append(request.url.path)
                if request.url.path == "/completion":
                    return httpx.Response(404, json={"error": "not found"})
                return httpx.Response(
                    200,
                    json={"choices": [{"text": "1girl, solo, forest, campfire"}]},
                )

            transport = httpx.MockTransport(handler)
            async with tagger_api.BooruNLClient(
                base_url="http://127.0.0.1:5002", transport=transport
            ) as client:
                tags = await client.generate_tags("Elf by a campfire")
            self.assertEqual(calls, ["/completion", "/v1/completions"])
            self.assertEqual(tags, "1girl, solo, forest, campfire")

        asyncio.run(run())

    def test_kobold_stream_and_fallback(self) -> None:
        async def run() -> None:
            # 1. SSE streaming
            sse_body = (
                'event: message\ndata: {"token": "Привет"}\n\n'
                'event: message\ndata: {"token": ", путник!"}\n\n'
                "data: [DONE]\n\n"
            )
            stream_transport = httpx.MockTransport(
                lambda req: httpx.Response(200, text=sse_body)
                if req.url.path == "/api/extra/generate/stream"
                else httpx.Response(500)
            )
            async with kobold_api.KoboldClient(
                base_url="http://127.0.0.1:5001", transport=stream_transport
            ) as client:
                chunks = [c async for c in client.generate_stream("Hello")]
            self.assertEqual("".join(chunks), "Привет, путник!")

            # 2. 404 fallback to /api/v1/generate
            fallback_transport = httpx.MockTransport(
                lambda req: httpx.Response(404)
                if req.url.path == "/api/extra/generate/stream"
                else httpx.Response(200, json={"results": [{"text": "Fallback ok"}]})
            )
            async with kobold_api.KoboldClient(
                base_url="http://127.0.0.1:5001", transport=fallback_transport
            ) as client:
                chunks = [c async for c in client.generate_stream("Hello")]
            self.assertEqual(chunks, ["Fallback ok"])

        asyncio.run(run())


class ComfyTests(unittest.TestCase):
    def test_image_web_url_safety(self) -> None:
        self.assertIsNone(comfy_api.image_web_url("../secret.png"))
        self.assertEqual(
            comfy_api.image_web_url("roleplay_001.png", "sub"),
            "/images/sub/roleplay_001.png",
        )
        self.assertEqual(
            comfy_api.image_web_url(r"C:\ComfyUI\output\roleplay_002.png"),
            "/images/roleplay_002.png",
        )

    def test_comfy_generate_image_workflow(self) -> None:
        async def run() -> None:
            submitted: dict = {}

            def handler(request: httpx.Request) -> httpx.Response:
                if request.method == "POST" and request.url.path == "/prompt":
                    submitted.update(json.loads(request.content.decode("utf-8")))
                    return httpx.Response(200, json={"prompt_id": "pid-123"})
                if request.method == "GET" and request.url.path == "/history/pid-123":
                    return httpx.Response(
                        200,
                        json={
                            "pid-123": {
                                "status": {"completed": True},
                                "outputs": {
                                    "9": {
                                        "images": [
                                            {
                                                "type": "output",
                                                "filename": "roleplay_00001_.png",
                                                "subfolder": "",
                                            }
                                        ]
                                    }
                                },
                            }
                        },
                    )
                return httpx.Response(404)

            transport = httpx.MockTransport(handler)
            async with comfy_api.ComfyClient(
                base_url="http://127.0.0.1:8188",
                poll_interval=0.01,
                transport=transport,
            ) as client:
                url = await client.generate_image("1girl, silver hair, forest")
            self.assertEqual(url, "/images/roleplay_00001_.png")
            self.assertEqual(
                submitted["prompt"]["6"]["inputs"]["text"],
                "1girl, silver hair, forest",
            )

        asyncio.run(run())


class FakeKobold:
    base_url = "http://127.0.0.1:5001"
    is_started = True

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def generate(self, prompt: str, **kwargs: object) -> str:
        self.prompts.append(prompt)
        if "Translate this roleplay scene" in prompt:
            return "silver-haired elf standing by a glowing campfire at night"
        return "Обычный ответ."

    async def generate_stream(self, prompt: str, **kwargs: object):
        self.prompts.append(prompt)
        for token in ["Она улыбается", " у ночного костра.", " [SCENE]"]:
            yield token


class FakeTagger:
    base_url = "http://127.0.0.1:5002"
    is_started = True

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def generate_tags(self, english_scene_text: str) -> str:
        return "1girl, elf, silver hair, campfire, night"


class FakeComfy:
    base_url = "http://127.0.0.1:8188"
    is_started = True
    workflow_path = PROJECT_ROOT / "workflows" / "default_workflow.json"
    prompt_node_id = "6"
    width = 512
    height = 512
    steps = 4
    random_seed = True

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def generate_image(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return "/images/test_scene_01.png"


class FastAPIIntegrationTests(unittest.TestCase):
    def test_prompt_helpers_include_assistant_reply_and_word_boundary(self) -> None:
        char = {
            "name": "Aria",
            "description": "word " * 50,
            "initial_scenario": "In the forest.",
        }
        messages = [{"role": "user", "content": "Hello"}]
        with patch.object(app_main, "MAX_PROMPT_CHARS", 120):
            prompt = app_main._build_character_prompt(char, messages)
        self.assertIn("User: Hello\nAssistant:", prompt)

        trans_prompt = app_main._build_translation_prompt(
            "Silver-haired elf",
            "/photo Посмотри вокруг",
            "Перед нами древний храм среди светящихся деревьев. [SCENE]",
        )
        self.assertIn("User: Посмотри вокруг", trans_prompt)
        self.assertIn("Reply: Перед нами древний храм", trans_prompt)
        self.assertNotIn("[SCENE]", trans_prompt)
        self.assertNotIn("/photo", trans_prompt)

        fallback = app_main._fallback_image_prompt(
            "Aria", "/photo", "Она достаёт светящийся клинок"
        )
        self.assertIn("Aria", fallback)
        self.assertIn("достаёт светящийся клинок", fallback)

    def test_rest_and_websocket_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            test_db = database.Database(tmp_path / "test.db")
            test_avatar_dir = tmp_path / "avatars"
            test_avatar_dir.mkdir(parents=True, exist_ok=True)

            fake_kobold = FakeKobold()
            fake_tagger = FakeTagger()
            fake_comfy = FakeComfy()

            with (
                patch.object(app_main, "database", test_db),
                patch.object(app_main, "kobold_client", fake_kobold),
                patch.object(app_main, "tagger_client", fake_tagger),
                patch.object(app_main, "comfy_client", fake_comfy),
                patch.object(app_main, "AVATAR_DIR", test_avatar_dir),
                TestClient(app_main.app) as client,
            ):
                health = client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["status"], "ok")

                ui_cfg = client.get("/api/ui-config")
                self.assertEqual(ui_cfg.status_code, 200)
                self.assertIn(ui_cfg.json()["ui_language"], {"ru", "en"})

                # Avatar upload validation + success
                bad_upload = client.post(
                    "/api/upload_avatar",
                    files={"file": ("bad.txt", b"not an image", "text/plain")},
                )
                self.assertEqual(bad_upload.status_code, 400)

                png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
                good_upload = client.post(
                    "/api/upload_avatar",
                    files={"file": ("avatar.png", png_bytes, "image/png")},
                )
                self.assertEqual(good_upload.status_code, 200)
                avatar_url = good_upload.json()["avatar_url"]
                avatar_file = test_avatar_dir / Path(avatar_url).name
                self.assertTrue(avatar_file.is_file())

                # Reject unsafe avatar URL
                bad_char = client.post(
                    "/api/characters",
                    json={"name": "X", "avatar_url": "/etc/passwd"},
                )
                self.assertEqual(bad_char.status_code, 422)

                # Create character
                created = client.post(
                    "/api/characters",
                    json={
                        "name": "Aria",
                        "description": "Silver-haired elf",
                        "initial_scenario": "Campfire in the woods",
                        "avatar_url": avatar_url,
                    },
                )
                self.assertEqual(created.status_code, 201)
                char_id = created.json()["id"]

                # Create session and update memory
                sess = client.post(f"/api/characters/{char_id}/sessions")
                self.assertEqual(sess.status_code, 201)
                session_id = sess.json()["id"]

                mem_put = client.put(
                    f"/api/sessions/{session_id}/memory",
                    json={"summary": "- Познакомились в лесу"},
                )
                self.assertEqual(mem_put.status_code, 200)
                mem_get = client.get(f"/api/sessions/{session_id}/memory")
                self.assertEqual(mem_get.json()["summary"], "- Познакомились в лесу")

                # WebSocket streaming + [SCENE] image pipeline
                with client.websocket_connect(f"/ws/chat?session_id={session_id}") as ws:
                    connected = ws.receive_json()
                    self.assertEqual(connected["type"], "connected")

                    ws.send_json({"type": "chat", "message": "Оглянись вокруг"})
                    events = []
                    for _ in range(10):
                        ev = ws.receive_json()
                        events.append(ev)
                        if ev["type"] == "image_ready":
                            break

                    types = [e["type"] for e in events]
                    self.assertIn("status", types)
                    self.assertIn("chat", types)
                    self.assertIn("tags_ready", types)
                    self.assertIn("image_generating", types)
                    self.assertIn("image_ready", types)

                    chat_ev = next(e for e in events if e["type"] == "chat")
                    self.assertEqual(chat_ev["message"], "Она улыбается у ночного костра.")
                    self.assertNotIn("[SCENE]", chat_ev["message"])

                    # Verify streamed deltas did not leak [SCENE]
                    streamed = "".join(
                        e["delta"] for e in events if e["type"] == "chat_delta"
                    )
                    self.assertNotIn("[SCENE]", streamed)

                # Verify image_url persisted in messages
                msgs = client.get(f"/api/sessions/{session_id}/messages").json()
                self.assertEqual(len(msgs), 2)
                self.assertEqual(msgs[1]["image_url"], "/images/test_scene_01.png")

                # Verify translation prompt saw assistant reply
                self.assertTrue(
                    any("Reply: Она улыбается" in p for p in fake_kobold.prompts)
                )

                # Delete single message
                del_msg = client.delete(f"/api/messages/{msgs[0]['id']}")
                self.assertEqual(del_msg.status_code, 200)

                # Delete character and confirm orphaned avatar file removed
                del_char = client.delete(f"/api/characters/{char_id}")
                self.assertEqual(del_char.status_code, 200)
                self.assertFalse(avatar_file.exists())


class ConfigAndLauncherTests(unittest.TestCase):
    def test_port_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            mgr = config_manager.ConfigManager(cfg_path)
            mgr.load()
            # Force duplicate port between koboldcpp and llama_server
            mgr.data["ports"]["koboldcpp"] = 5001
            mgr.data["ports"]["llama_server"] = 5001
            changes = mgr.reconcile_ports()
            self.assertTrue(any(c.engine == "llama_server" for c in changes))
            self.assertNotEqual(
                mgr.data["ports"]["koboldcpp"], mgr.data["ports"]["llama_server"]
            )

    def test_kobold_runtime_flags(self) -> None:
        cpu_flags = engine_launcher.EngineLauncher._kobold_runtime_flags(
            {"gpu_backend": "cpu"}
        )
        self.assertIn("--usecpu", cpu_flags)
        self.assertIn("0", cpu_flags)

        vulkan_flags = engine_launcher.EngineLauncher._kobold_runtime_flags(
            {"gpu_backend": "vulkan"}
        )
        self.assertIn("--usevulkan", vulkan_flags)
        self.assertIn("999", vulkan_flags)

        cuda_flags = engine_launcher.EngineLauncher._kobold_runtime_flags(
            {"gpu_backend": "cuda"}
        )
        self.assertIn("999", cuda_flags)
        self.assertNotIn("--usecpu", cuda_flags)

    def test_bootstrap_cuda_assets_and_installer_payload_exists(self) -> None:
        self.assertIn("cuda", bootstrap.KOBOLDCPP_ASSETS)
        self.assertEqual(bootstrap.KOBOLDCPP_ASSETS["cuda"].name, "koboldcpp.exe")
        self.assertIn("cuda", bootstrap.LLAMA_ASSETS)
        self.assertTrue(
            any("cuda" in asset.name for asset in bootstrap.LLAMA_ASSETS["cuda"])
        )
        self.assertEqual(
            installer_wizard.TEXTS["ru"].keys(),
            installer_wizard.TEXTS["en"].keys(),
        )
        setup_exe = PROJECT_ROOT / "dist" / "LocalRoleplayStudioSetup.exe"
        if setup_exe.exists():
            self.assertGreater(setup_exe.stat().st_size, 1024 * 1024)


def tearDownModule() -> None:
    import shutil

    shutil.rmtree(_TEST_TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
