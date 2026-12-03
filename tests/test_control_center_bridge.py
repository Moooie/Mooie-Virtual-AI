"""Unit tests offline untuk jembatan Control Center Python (hot-reload & live control).

Menguji:
1. modules.config.reload_runtime_config() via BASE_DIR temp dir (tanpa menyentuh .env asli).
2. server.py: POST /api/config/reload (403 non-local, 200 local + sinkronisasi global)
   dan static_security_middleware memblokir /control_center (403).
3. game_watcher.local_api: json_get_handlers, json_post_handlers, batas 64 KB (413),
   JSON tidak valid (400), serta kompatibilitas do_POST -> do_GET untuk action_resolvers.
4. game_watcher.game_watcher: /api/voice_status (5 kunci lama + 3 kunci baru),
   /api/youtube/{status,connect,disconnect}, /api/audio/devices, dan /api/config/reload.
"""

import asyncio
from http.server import HTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import modules.config as cfg
import server
from game_watcher import game_watcher as gw
from game_watcher.local_api import MAX_JSON_BODY_BYTES, build_local_api_handler

REQUIRED_RELOAD_KEYS = [
    "USER_NAME",
    "USER_FILTER_NAMES",
    "ALLOW_USER_NAME_MENTION",
    "YOUTUBE_LIVE_URL",
    "YOUTUBE_CHAT_ENABLED",
    "YOUTUBE_CHAT_INTERVAL",
    "YOUTUBE_CHAT_ONLY_MENTION",
    "SLEEP_ENABLED",
    "SLEEP_START",
    "SLEEP_END",
    "SLEEP_REPLY_COOLDOWN_MINUTES",
    "SLEEP_RETURN_IDLE_MINUTES",
    "VOICE_MODE",
    "VOICE_DUPLEX_PREFETCH",
    "VOICE_DUPLEX_ENERGY_RATIO",
    "VOICE_DUPLEX_MAX_FALSE_BARGEINS",
    "MIC_MODE",
    "MIC_FAN_FILTER",
    "MIC_AUTO_GAIN",
    "PIANO_ENABLED",
    "PIANO_URL",
    "PIANO_BPM",
    "BROWSER_HEADLESS",
    "BROWSER_EPHEMERAL",
    "BROWSER_ENGINE",
    "WEEKLY_BACKUP_ENABLED",
    "BACKUP_INTERVAL_DAYS",
    "BACKUP_MAX_KEEP",
    "BACKUP_DEST_DIR",
    "ENABLE_SUBCONSCIOUS_IDLE",
    "SUBCONSCIOUS_IDLE_MINUTES",
    "SUBCONSCIOUS_MAX_BURST",
    "AUTO_DELETE_DAYS",
    "TARGET_MONITOR",
    "GAMEWATCHER_REALTIME_SPEAK",
    "REALTIME_SPEAK",
    "LLM_MODEL",
    "VLM_MODEL",
    "TTS_SPEED",
    "AUDIO_INPUT_DEVICE",
]

_SIBLING_MODS = ("modules.cleaner", "modules.memory", "modules.llm", "modules.tts")


class _EnvConfigRestoreMixin:
    """Menyimpan dan memulihkan os.environ serta global config agar tes saling terisolasi."""

    def _snapshot_config_state(self):
        self._orig_env = os.environ.copy()
        self._orig_base_dir = cfg.BASE_DIR
        self._orig_cfg_attrs = {
            k: getattr(cfg, k)
            for k in dir(cfg)
            if k.isupper() and not k.startswith("_")
        }
        self._orig_server_attrs = {
            k: getattr(server, k)
            for k in (
                "AUTO_DELETE_DAYS",
                "ENABLE_SUBCONSCIOUS_IDLE",
                "SUBCONSCIOUS_IDLE_MINUTES",
                "SUBCONSCIOUS_MAX_BURST",
                "WEEKLY_BACKUP_ENABLED",
                "BACKUP_INTERVAL_DAYS",
                "BACKUP_MAX_KEEP",
                "BACKUP_DEST_DIR",
                "BROWSER_EPHEMERAL",
                "BROWSER_HEADLESS",
                "BROWSER_ENGINE",
            )
        }
        bskill = server.skills_registry.get("backup")
        self._orig_bskill = (
            (bskill.backup_dir, bskill.interval_seconds, bskill.max_keep)
            if bskill is not None
            else None
        )
        brskill = server.skills_registry.get("browser")
        self._orig_brskill = (
            (brskill.ephemeral, brskill.headless, brskill.engine)
            if brskill is not None
            else None
        )
        self._orig_gw_attrs = {
            k: getattr(gw, k)
            for k in dir(gw)
            if (k.isupper() or k in ("vad_effective_threshold",))
            and not k.startswith("_")
            and hasattr(gw, k)
        }
        self._orig_siblings = {}
        for mod_name in _SIBLING_MODS:
            mod = sys.modules.get(mod_name)
            if mod is not None:
                self._orig_siblings[mod_name] = {
                    k: getattr(mod, k)
                    for k in self._orig_cfg_attrs
                    if hasattr(mod, k)
                }

    def _restore_config_state(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        cfg.BASE_DIR = self._orig_base_dir
        for k, v in self._orig_cfg_attrs.items():
            setattr(cfg, k, v)
        for k, v in self._orig_server_attrs.items():
            setattr(server, k, v)
        bskill = server.skills_registry.get("backup")
        if bskill is not None and self._orig_bskill is not None:
            bskill.backup_dir, bskill.interval_seconds, bskill.max_keep = self._orig_bskill
        brskill = server.skills_registry.get("browser")
        if brskill is not None and self._orig_brskill is not None:
            brskill.ephemeral, brskill.headless, brskill.engine = self._orig_brskill
        for k, v in self._orig_gw_attrs.items():
            setattr(gw, k, v)
        for mod_name, attrs in self._orig_siblings.items():
            mod = sys.modules.get(mod_name)
            if mod is not None:
                for k, v in attrs.items():
                    setattr(mod, k, v)


def _start_ephemeral_server(handler_cls):
    httpd = HTTPServer(("127.0.0.1", 0), handler_cls)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def _http_request(port: int, method: str, path: str, body=None, raw_bytes=None, headers=None):
    url = f"http://127.0.0.1:{port}{path}"
    req_headers = dict(headers or {})
    data = None
    if raw_bytes is not None:
        data = raw_bytes
        req_headers.setdefault("Content-Type", "application/json")
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif method == "POST":
        data = b""

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


class TestConfigHotReload(_EnvConfigRestoreMixin, unittest.TestCase):
    def setUp(self):
        self._snapshot_config_state()

    def tearDown(self):
        self._restore_config_state()

    def test_reload_runtime_config_updates_constants_from_temp_env(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            backup_target = str(tmp_path / "custom_backups")
            env_content = "\n".join([
                'USER_NAME="Sora"',
                "USER_FILTER_NAMES=Alpha, Beta , Gamma",
                "ALLOW_USER_NAME_MENTION=true",
                "YOUTUBE_LIVE_URL=https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "YOUTUBE_CHAT_ENABLED=true",
                "YOUTUBE_CHAT_INTERVAL=12.5",
                "YOUTUBE_CHAT_ONLY_MENTION=true",
                "SLEEP_ENABLED=false",
                "SLEEP_START=01:15",
                "SLEEP_END=06:45",
                "SLEEP_REPLY_COOLDOWN_MINUTES=15",
                "SLEEP_RETURN_IDLE_MINUTES=45",
                "VOICE_MODE=duplex",
                "VOICE_DUPLEX_PREFETCH=false",
                "VOICE_DUPLEX_ENERGY_RATIO=4.1",
                "VOICE_DUPLEX_MAX_FALSE_BARGEINS=7",
                "MIC_MODE=push_to_talk",
                "MIC_FAN_FILTER=false",
                "MIC_AUTO_GAIN=false",
                "PIANO_ENABLED=true",
                "PIANO_URL=https://example.invalid/piano",
                "PIANO_BPM=128",
                "BROWSER_HEADLESS=true",
                "BROWSER_EPHEMERAL=false",
                "BROWSER_ENGINE=chromium",
                "WEEKLY_BACKUP_ENABLED=false",
                "BACKUP_INTERVAL_DAYS=14",
                "BACKUP_MAX_KEEP=12",
                f"BACKUP_DEST_DIR={backup_target}",
                "ENABLE_SUBCONSCIOUS_IDLE=false",
                "SUBCONSCIOUS_IDLE_MINUTES=11.5",
                "SUBCONSCIOUS_MAX_BURST=3",
                "AUTO_DELETE_DAYS=21",
                "TARGET_MONITOR=1",
                "GAMEWATCHER_REALTIME_SPEAK=true",
                "LLM_MODEL=custom/test-llm",
                "VLM_MODEL=custom/test-vlm",
                "TTS_SPEED=1.25",
                "AUDIO_INPUT_DEVICE=3",
            ])
            (tmp_path / ".env").write_text(env_content, encoding="utf-8")

            with patch.object(cfg, "BASE_DIR", tmp_path):
                res = cfg.reload_runtime_config()

            self.assertIn("reloaded", res)
            for key in REQUIRED_RELOAD_KEYS:
                self.assertIn(key, res["reloaded"], f"Kunci wajib hilang dari reloaded: {key}")

            self.assertEqual(cfg.USER_NAME, "Sora")
            self.assertEqual(cfg.USER_FILTER_NAMES, ["Alpha", "Beta", "Gamma"])
            self.assertTrue(cfg.ALLOW_USER_NAME_MENTION)
            self.assertEqual(cfg.YOUTUBE_LIVE_URL, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            self.assertTrue(cfg.YOUTUBE_CHAT_ENABLED)
            self.assertAlmostEqual(cfg.YOUTUBE_CHAT_INTERVAL, 12.5)
            self.assertTrue(cfg.YOUTUBE_CHAT_ONLY_MENTION)
            self.assertFalse(cfg.SLEEP_ENABLED)
            self.assertEqual(cfg.SLEEP_START, "01:15")
            self.assertEqual(cfg.SLEEP_END, "06:45")
            self.assertAlmostEqual(cfg.SLEEP_REPLY_COOLDOWN_MINUTES, 15.0)
            self.assertAlmostEqual(cfg.SLEEP_RETURN_IDLE_MINUTES, 45.0)
            self.assertEqual(cfg.VOICE_MODE, "duplex")
            self.assertFalse(cfg.VOICE_DUPLEX_PREFETCH)
            self.assertAlmostEqual(cfg.VOICE_DUPLEX_ENERGY_RATIO, 4.1)
            self.assertEqual(cfg.VOICE_DUPLEX_MAX_FALSE_BARGEINS, 7)
            self.assertEqual(cfg.MIC_MODE, "push_to_talk")
            self.assertFalse(cfg.MIC_FAN_FILTER)
            self.assertFalse(cfg.MIC_AUTO_GAIN)
            self.assertTrue(cfg.PIANO_ENABLED)
            self.assertEqual(cfg.PIANO_URL, "https://example.invalid/piano")
            self.assertAlmostEqual(cfg.PIANO_BPM, 128.0)
            self.assertTrue(cfg.BROWSER_HEADLESS)
            self.assertFalse(cfg.BROWSER_EPHEMERAL)
            self.assertEqual(cfg.BROWSER_ENGINE, "chromium")
            self.assertFalse(cfg.WEEKLY_BACKUP_ENABLED)
            self.assertEqual(cfg.BACKUP_INTERVAL_DAYS, 14)
            self.assertEqual(cfg.BACKUP_MAX_KEEP, 12)
            self.assertEqual(cfg.BACKUP_DEST_DIR, backup_target)
            self.assertFalse(cfg.ENABLE_SUBCONSCIOUS_IDLE)
            self.assertAlmostEqual(cfg.SUBCONSCIOUS_IDLE_MINUTES, 11.5)
            self.assertEqual(cfg.SUBCONSCIOUS_MAX_BURST, 3)
            self.assertEqual(cfg.AUTO_DELETE_DAYS, 21)
            self.assertEqual(cfg.TARGET_MONITOR, 1)
            self.assertTrue(cfg.GAMEWATCHER_REALTIME_SPEAK)
            self.assertTrue(cfg.REALTIME_SPEAK)
            self.assertEqual(cfg.LLM_MODEL, "custom/test-llm")
            self.assertEqual(cfg.VLM_MODEL, "custom/test-vlm")
            self.assertAlmostEqual(cfg.TTS_SPEED, 1.25)
            self.assertEqual(cfg.AUDIO_INPUT_DEVICE, 3)

    def test_reload_audio_device_string_and_empty_and_vlm_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / ".env").write_text(
                "AUDIO_INPUT_DEVICE=USB Studio Mic\nLLM_MODEL=model-a\nVLM_MODEL=\n",
                encoding="utf-8",
            )
            with patch.object(cfg, "BASE_DIR", tmp_path):
                cfg.reload_runtime_config()
            self.assertEqual(cfg.AUDIO_INPUT_DEVICE, "USB Studio Mic")
            self.assertEqual(cfg.VLM_MODEL, "model-a")

            (tmp_path / ".env").write_text("AUDIO_INPUT_DEVICE=\n", encoding="utf-8")
            with patch.object(cfg, "BASE_DIR", tmp_path):
                cfg.reload_runtime_config()
            self.assertIsNone(cfg.AUDIO_INPUT_DEVICE)


class TestServerControlCenterBridge(_EnvConfigRestoreMixin, unittest.TestCase):
    def setUp(self):
        self._snapshot_config_state()

    def tearDown(self):
        self._restore_config_state()

    def test_control_center_static_paths_blocked_403(self):
        async def _run():
            async def ok_handler(_req):
                return server.web.Response(status=200, text="OK")

            for blocked_path in (
                "/control_center",
                "/control_center/foo",
                "/control_center/src/App.tsx",
                "/Control_Center/package.json",
            ):
                req = SimpleNamespace(path=blocked_path)
                resp = await server.static_security_middleware(req, ok_handler)
                self.assertEqual(resp.status, 403, f"Harus diblokir 403: {blocked_path}")

            ok_resp = await server.static_security_middleware(
                SimpleNamespace(path="/index.html"), ok_handler
            )
            self.assertEqual(ok_resp.status, 200)

        asyncio.run(_run())

    def test_config_reload_rejects_non_local_with_403(self):
        remote_req = SimpleNamespace(remote="192.168.1.50", headers={})
        resp_remote = asyncio.run(server.config_reload_handler(remote_req))
        self.assertEqual(resp_remote.status, 403)

        tunnel_req = SimpleNamespace(
            remote="127.0.0.1",
            headers={"CF-Connecting-IP": "198.51.100.12"},
        )
        resp_tunnel = asyncio.run(server.config_reload_handler(tunnel_req))
        self.assertEqual(resp_tunnel.status, 403)

        forwarded_req = SimpleNamespace(
            remote="127.0.0.1",
            headers={"X-Forwarded-For": "203.0.113.5"},
        )
        resp_fwd = asyncio.run(server.config_reload_handler(forwarded_req))
        self.assertEqual(resp_fwd.status, 403)

    def test_config_reload_allows_local_and_syncs_server_globals(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / ".env").write_text(
                "\n".join([
                    "AUTO_DELETE_DAYS=19",
                    "ENABLE_SUBCONSCIOUS_IDLE=false",
                    "SUBCONSCIOUS_IDLE_MINUTES=15.0",
                    "SUBCONSCIOUS_MAX_BURST=4",
                    "WEEKLY_BACKUP_ENABLED=false",
                    "BACKUP_INTERVAL_DAYS=10",
                    "BACKUP_MAX_KEEP=6",
                    "BROWSER_HEADLESS=true",
                    "BROWSER_EPHEMERAL=false",
                    "BROWSER_ENGINE=brave",
                ]),
                encoding="utf-8",
            )
            local_req = SimpleNamespace(remote="127.0.0.1", headers={})
            with patch.object(cfg, "BASE_DIR", tmp_path):
                resp = asyncio.run(server.config_reload_handler(local_req))

            self.assertEqual(resp.status, 200)
            payload = json.loads(resp.text)
            self.assertEqual(payload["status"], "ok")
            self.assertIn("AUTO_DELETE_DAYS", payload["reloaded"])
            self.assertEqual(server.AUTO_DELETE_DAYS, 19)
            self.assertFalse(server.ENABLE_SUBCONSCIOUS_IDLE)
            self.assertAlmostEqual(server.SUBCONSCIOUS_IDLE_MINUTES, 15.0)
            self.assertEqual(server.SUBCONSCIOUS_MAX_BURST, 4)
            self.assertFalse(server.WEEKLY_BACKUP_ENABLED)
            self.assertEqual(server.BACKUP_INTERVAL_DAYS, 10)
            self.assertEqual(server.BACKUP_MAX_KEEP, 6)
            self.assertTrue(server.BROWSER_HEADLESS)
            self.assertFalse(server.BROWSER_EPHEMERAL)
            self.assertEqual(server.BROWSER_ENGINE, "brave")


class TestLocalApiJsonSupport(unittest.TestCase):
    def test_json_post_size_limit_413_and_bad_json_400_and_get_and_action_compat(self):
        action_calls = []

        def sample_action():
            action_calls.append("called")

        handler_cls = build_local_api_handler(
            action_resolvers={"/api/sample_action": lambda: sample_action},
            voice_status_provider=lambda: {"mic_muted": False},
            json_get_handlers={"/api/test/get": lambda: (200, {"hello": "world"})},
            json_post_handlers={"/api/test/echo": lambda data: (200, {"ok": True, "echo": data})},
        )
        httpd, port = _start_ephemeral_server(handler_cls)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        # 1. JSON GET handler
        status, raw = _http_request(port, "GET", "/api/test/get")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw.decode("utf-8")), {"hello": "world"})

        # 2. JSON POST valid object
        status, raw = _http_request(port, "POST", "/api/test/echo", body={"x": 42})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw.decode("utf-8")), {"ok": True, "echo": {"x": 42}})

        # 3. JSON POST empty body -> {}
        status, raw = _http_request(port, "POST", "/api/test/echo", raw_bytes=b"")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw.decode("utf-8")), {"ok": True, "echo": {}})

        # 4. JSON POST invalid JSON -> 400
        status, raw = _http_request(port, "POST", "/api/test/echo", raw_bytes=b"{not valid json")
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw.decode("utf-8"))["ok"])

        # 5. JSON POST non-object JSON -> 400
        status, raw = _http_request(port, "POST", "/api/test/echo", raw_bytes=b"[1, 2, 3]")
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw.decode("utf-8"))["ok"])

        # 6. JSON POST > 64 KB -> 413
        oversized = b'{"pad":"' + (b"a" * (MAX_JSON_BODY_BYTES + 128)) + b'"}'
        status, raw = _http_request(port, "POST", "/api/test/echo", raw_bytes=oversized)
        self.assertEqual(status, 413)
        self.assertFalse(json.loads(raw.decode("utf-8"))["ok"])

        # 7. Backward-compatible action_resolver on POST -> do_GET
        status, raw = _http_request(port, "POST", "/api/sample_action")
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"OK")

        # 8. Exact threading.Thread target identity preserved (mirrors test_voice_vad.py)
        fake_h = handler_cls.__new__(handler_cls)
        fake_h.path = "/api/sample_action"
        fake_h._send_ok = lambda: setattr(fake_h, "_ok_sent", True)
        with patch("game_watcher.local_api.threading.Thread") as mock_thread:
            handler_cls.do_POST(fake_h)
        self.assertTrue(getattr(fake_h, "_ok_sent", False))
        self.assertIs(mock_thread.call_args.kwargs["target"], sample_action)


class _FakeYouTubeReader:
    instances = []
    should_start = True

    def __init__(self, url: str):
        self.url = url
        self.video_id = "VID12345678"
        self.running = False
        self.stopped = False
        self.queue = ["msg1", "msg2"]
        _FakeYouTubeReader.instances.append(self)

    def start(self):
        if not _FakeYouTubeReader.should_start:
            self.running = False
            return False
        self.running = True
        return True

    def stop(self):
        self.running = False
        self.stopped = True

    def get_queue_size(self):
        return len(self.queue)

    def get_next_comment(self, only_mention=False):
        return None


class TestGameWatcherBridgeEndpoints(_EnvConfigRestoreMixin, unittest.TestCase):
    def setUp(self):
        self._snapshot_config_state()
        self._orig_runtime = {
            "is_mic_muted": gw.is_mic_muted,
            "vad_voice_detected": gw.vad_voice_detected,
            "is_mooie_speaking": gw.is_mooie_speaking,
            "is_processing_or_speaking": gw.is_processing_or_speaking,
            "is_sleeping": gw.is_sleeping,
            "is_realtime_active": gw.is_realtime_active,
            "is_genshin_auto_active": gw.is_genshin_auto_active,
            "youtube_chat_reader": gw.youtube_chat_reader,
            "youtube_chat_worker_thread": gw.youtube_chat_worker_thread,
            "YouTubeChatReader": gw.YouTubeChatReader,
        }
        gw.youtube_chat_reader = None
        gw.YOUTUBE_CHAT_ENABLED = False
        gw.YOUTUBE_LIVE_URL = ""
        gw.YOUTUBE_CHAT_INTERVAL = 25.0
        gw.YOUTUBE_CHAT_ONLY_MENTION = False
        _FakeYouTubeReader.instances.clear()
        _FakeYouTubeReader.should_start = True

        self.httpd, self.port = _start_ephemeral_server(gw.GameWatcherLocalHandler)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def tearDown(self):
        with gw.youtube_chat_lock:
            if gw.youtube_chat_reader is not None:
                try:
                    gw.youtube_chat_reader.stop()
                except Exception:
                    pass
            gw.youtube_chat_reader = self._orig_runtime["youtube_chat_reader"]
            gw.youtube_chat_worker_thread = self._orig_runtime["youtube_chat_worker_thread"]
        gw.YouTubeChatReader = self._orig_runtime["YouTubeChatReader"]
        gw.is_mic_muted = self._orig_runtime["is_mic_muted"]
        gw.vad_voice_detected = self._orig_runtime["vad_voice_detected"]
        gw.is_mooie_speaking = self._orig_runtime["is_mooie_speaking"]
        gw.is_processing_or_speaking = self._orig_runtime["is_processing_or_speaking"]
        gw.is_sleeping = self._orig_runtime["is_sleeping"]
        gw.is_realtime_active = self._orig_runtime["is_realtime_active"]
        gw.is_genshin_auto_active = self._orig_runtime["is_genshin_auto_active"]
        self._restore_config_state()

    def test_voice_status_keeps_5_legacy_keys_and_adds_3_new_keys(self):
        gw.is_mic_muted = False
        gw.vad_voice_detected = True
        gw.is_mooie_speaking = False
        gw.is_processing_or_speaking = True
        gw.is_sleeping = False
        gw.is_realtime_active = True
        gw.is_genshin_auto_active = True
        fake_reader = _FakeYouTubeReader("https://youtu.be/VID12345678")
        fake_reader.start()
        gw.youtube_chat_reader = fake_reader

        status, raw = _http_request(self.port, "GET", "/api/voice_status")
        self.assertEqual(status, 200)
        data = json.loads(raw.decode("utf-8"))

        expected_keys = {
            "mic_muted",
            "listening",
            "speaking",
            "processing",
            "sleeping",
            "realtime_monitor",
            "genshin_auto_active",
            "youtube_connected",
        }
        self.assertTrue(expected_keys.issubset(set(data.keys())))
        for key in expected_keys:
            self.assertIsInstance(data[key], bool, f"{key} harus boolean")

        self.assertFalse(data["mic_muted"])
        self.assertTrue(data["listening"])
        self.assertFalse(data["speaking"])
        self.assertTrue(data["processing"])
        self.assertFalse(data["sleeping"])
        self.assertTrue(data["realtime_monitor"])
        self.assertTrue(data["genshin_auto_active"])
        self.assertTrue(data["youtube_connected"])

    def test_youtube_status_connect_reconnect_disconnect_and_bad_input(self):
        # 1. Initial disconnected status
        status, raw = _http_request(self.port, "GET", "/api/youtube/status")
        self.assertEqual(status, 200)
        initial = json.loads(raw.decode("utf-8"))
        self.assertEqual(
            set(initial.keys()),
            {"enabled", "running", "url", "video_id", "queue_size", "interval", "only_mention"},
        )
        self.assertFalse(initial["running"])
        self.assertEqual(initial["queue_size"], 0)

        # 2. Bad input: empty url -> 400
        status, raw = _http_request(self.port, "POST", "/api/youtube/connect", body={"url": "   "})
        self.assertEqual(status, 400)
        err_data = json.loads(raw.decode("utf-8"))
        self.assertFalse(err_data["ok"])
        self.assertIn("error", err_data)

        # 3. Bad input: invalid interval -> 400
        status, raw = _http_request(
            self.port,
            "POST",
            "/api/youtube/connect",
            body={"url": "https://youtu.be/VID12345678", "interval": -5},
        )
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw.decode("utf-8"))["ok"])

        # 4. Connect fails when reader.start() returns False -> 400
        _FakeYouTubeReader.should_start = False
        with patch.object(gw, "YouTubeChatReader", _FakeYouTubeReader):
            status, raw = _http_request(
                self.port,
                "POST",
                "/api/youtube/connect",
                body={"url": "https://youtu.be/VID12345678"},
            )
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw.decode("utf-8"))["ok"])
        self.assertIsNone(gw.youtube_chat_reader)

        # 5. Connect succeeds -> 200 + updates flags + single worker thread
        _FakeYouTubeReader.should_start = True
        with patch.object(gw, "YouTubeChatReader", _FakeYouTubeReader):
            status, raw = _http_request(
                self.port,
                "POST",
                "/api/youtube/connect",
                body={
                    "url": "https://youtu.be/VID12345678",
                    "interval": 15,
                    "only_mention": True,
                },
            )
            self.assertEqual(status, 200)
            conn1 = json.loads(raw.decode("utf-8"))
            self.assertTrue(conn1["ok"])
            self.assertTrue(conn1["enabled"])
            self.assertTrue(conn1["running"])
            self.assertEqual(conn1["url"], "https://youtu.be/VID12345678")
            self.assertEqual(conn1["video_id"], "VID12345678")
            self.assertEqual(conn1["queue_size"], 2)
            self.assertAlmostEqual(conn1["interval"], 15.0)
            self.assertTrue(conn1["only_mention"])

            first_reader = gw.youtube_chat_reader
            first_worker = gw.youtube_chat_worker_thread
            self.assertIsNotNone(first_worker)
            self.assertTrue(first_worker.is_alive())

            # 6. Reconnect stops old reader and reuses existing worker thread
            status, raw = _http_request(
                self.port,
                "POST",
                "/api/youtube/connect",
                body={"url": "https://youtu.be/NEWVID99999", "interval": 10},
            )
            self.assertEqual(status, 200)
            conn2 = json.loads(raw.decode("utf-8"))
            self.assertTrue(conn2["ok"])
            self.assertTrue(first_reader.stopped)
            self.assertIsNot(gw.youtube_chat_reader, first_reader)
            self.assertIs(gw.youtube_chat_worker_thread, first_worker)
            self.assertAlmostEqual(conn2["interval"], 10.0)

        # 7. Disconnect cleanly stops active reader
        active_reader = gw.youtube_chat_reader
        status, raw = _http_request(self.port, "POST", "/api/youtube/disconnect")
        self.assertEqual(status, 200)
        disc = json.loads(raw.decode("utf-8"))
        self.assertTrue(disc["ok"])
        self.assertFalse(disc["enabled"])
        self.assertFalse(disc["running"])
        self.assertEqual(disc["video_id"], "")
        self.assertTrue(active_reader.stopped)
        self.assertIsNone(gw.youtube_chat_reader)

    def test_audio_devices_filters_inputs_and_handles_sd_error(self):
        fake_devices = [
            {"name": "Speakers Out", "max_input_channels": 0, "max_output_channels": 2},
            {"name": "Built-in Mic", "max_input_channels": 1, "max_output_channels": 0},
            {"name": "USB Studio Mic", "max_input_channels": 2, "max_output_channels": 0},
        ]
        fake_default = SimpleNamespace(device=(2, 0))
        gw.AUDIO_INPUT_DEVICE = 2

        with patch.object(gw.sd, "query_devices", return_value=fake_devices), \
             patch.object(gw.sd, "default", fake_default):
            status, raw = _http_request(self.port, "GET", "/api/audio/devices")

        self.assertEqual(status, 200)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(data["selected"], 2)
        self.assertEqual(len(data["devices"]), 2)
        self.assertEqual(
            data["devices"][0],
            {"index": 1, "name": "Built-in Mic", "channels": 1, "is_default": False},
        )
        self.assertEqual(
            data["devices"][1],
            {"index": 2, "name": "USB Studio Mic", "channels": 2, "is_default": True},
        )

        # Error from sounddevice -> graceful empty list
        with patch.object(gw.sd, "query_devices", side_effect=RuntimeError("PortAudio unavailable")):
            status, raw = _http_request(self.port, "GET", "/api/audio/devices")
        self.assertEqual(status, 200)
        err_res = json.loads(raw.decode("utf-8"))
        self.assertEqual(err_res["devices"], [])
        self.assertEqual(err_res["selected"], 2)

    def test_game_watcher_config_reload_updates_globals(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / ".env").write_text(
                "\n".join([
                    "TARGET_MONITOR=1",
                    "GAMEWATCHER_REALTIME_SPEAK=true",
                    "VOICE_MODE=duplex",
                    "MIC_FAN_FILTER=false",
                    "SLEEP_START=22:30",
                    "SLEEP_END=05:15",
                    "TTS_SPEED=1.15",
                    "AUDIO_INPUT_DEVICE=4",
                    "YOUTUBE_CHAT_INTERVAL=18.5",
                ]),
                encoding="utf-8",
            )
            with patch.object(cfg, "BASE_DIR", tmp_path):
                status, raw = _http_request(self.port, "POST", "/api/config/reload")

        self.assertEqual(status, 200)
        payload = json.loads(raw.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertIn("TARGET_MONITOR", payload["reloaded"])
        self.assertEqual(gw.TARGET_MONITOR, 1)
        self.assertTrue(gw.REALTIME_SPEAK)
        self.assertEqual(gw.VOICE_MODE, "duplex")
        self.assertFalse(gw.MIC_FAN_FILTER)
        self.assertEqual(gw.SLEEP_START, "22:30")
        self.assertEqual(gw.SLEEP_END, "05:15")
        self.assertEqual(gw.SLEEP_START_MINUTES, 22 * 60 + 30)
        self.assertEqual(gw.SLEEP_END_MINUTES, 5 * 60 + 15)
        self.assertAlmostEqual(gw.TTS_SPEED, 1.15)
        self.assertEqual(gw.AUDIO_INPUT_DEVICE, 4)
        self.assertAlmostEqual(gw.YOUTUBE_CHAT_INTERVAL, 18.5)


if __name__ == "__main__":
    unittest.main()
