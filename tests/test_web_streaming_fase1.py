"""Unit test untuk Fase 1:
1. Shared SentenceStreamSplitter & stream_sentence_splitter
2. Pipeline streaming LLM -> Parallel FIFO TTS WebSocket (_stream_web_chat_response)
3. Strict FIFO ordering walaupun TTS chunk #2 selesai lebih dulu dari chunk #1
4. Pembatalan / barge-in via cancel_event
5. Endpoint /api/companion/overview (isolasi is_local untuk localhost vs Cloudflare Tunnel)
"""
import asyncio
import json
import threading
import unittest
from unittest.mock import patch

import server
from modules.cleaner import SentenceStreamSplitter, stream_sentence_splitter


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, payload_str: str):
        self.sent.append(json.loads(payload_str))


class FakeRequest:
    def __init__(self, remote="127.0.0.1", headers=None):
        self.remote = remote
        self.headers = headers or {}


class TestFase1WebStreaming(unittest.TestCase):
    def test_sentence_stream_splitter_incremental(self):
        splitter = SentenceStreamSplitter()
        tokens = [
            "[motion: happy] Halo ",
            "kamu! ",
            "1. ",
            "Pertama kita coba dll. ",
            "ya. ",
            "Kedua seru banget?",
        ]
        out = []
        for tok in tokens:
            out.extend(splitter.feed(tok))
        tail = splitter.flush()
        if tail:
            out.append(tail)

        self.assertEqual(len(out), 3)
        self.assertIn("Halo kamu!", out[0])
        self.assertIn("1. Pertama kita coba dll. ya.", out[1])
        self.assertIn("Kedua seru banget?", out[2])
        self.assertEqual(out, list(stream_sentence_splitter(tokens)))

    def test_stream_web_chat_strict_fifo_and_markdown(self):
        fake_ws = FakeWebSocket()
        cancel_event = threading.Event()

        def fake_llm_stream(*args, **kwargs):
            chunks = [
                "[motion: happy] [happy] Halo ",
                "kamu! ",
                "\n\n## Judul Topik\n",
                "- Poin pertama yang keren.\n",
                "- Poin kedua selesai!",
            ]
            for c in chunks:
                yield c

        # Sengaja buat chunk #0 lebih lambat dari chunk #1 untuk membuktikan urutan FIFO tetap terjaga!
        call_counter = {"n": 0}

        async def fake_tts(text: str, motion_tag: str = "talk") -> str:
            idx = call_counter["n"]
            call_counter["n"] += 1
            if idx == 0:
                await asyncio.sleep(0.08)
            else:
                await asyncio.sleep(0.01)
            return f"AUDIO_B64_{idx}"

        with patch.object(server, "stream_multimodal_response", side_effect=fake_llm_stream), \
             patch.object(server, "generate_speech_fish_audio", side_effect=fake_tts), \
             patch.object(server, "translate_to_english", return_value="Hello you!"), \
             patch.object(server, "record_interaction"), \
             patch.object(server, "add_journal_entry"), \
             patch.object(server, "maybe_consolidate_memory"):
            asyncio.run(
                server._stream_web_chat_response(
                    fake_ws,
                    "coba jelaskan",
                    "coba jelaskan",
                    cancel_event,
                )
            )

        types = [m["type"] for m in fake_ws.sent]
        self.assertEqual(types[0], "stream_start")
        self.assertEqual(types[-1], "stream_end")
        self.assertIn("stream_text", types)
        self.assertIn("stream_audio", types)

        # Pastikan urutan seq & audio STRICT FIFO (0, 1, 2...)
        audio_msgs = [m for m in fake_ws.sent if m["type"] == "stream_audio"]
        self.assertGreaterEqual(len(audio_msgs), 2)
        seqs = [m["seq"] for m in audio_msgs]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(audio_msgs[0]["audio"], "AUDIO_B64_0")
        self.assertEqual(audio_msgs[1]["audio"], "AUDIO_B64_1")

        # Pastikan tidak ada tag mentah bocor di stream_text atau stream_end & newline terjaga
        end_msg = fake_ws.sent[-1]
        self.assertEqual(end_msg["english_text"], "Hello you!")
        self.assertNotIn("[motion:", end_msg["text"])
        self.assertNotIn("[happy]", end_msg["text"])
        self.assertIn("## Judul Topik", end_msg["text"])
        self.assertIn("\n", end_msg["text"])

    def test_stream_web_chat_barge_in_cancel(self):
        fake_ws = FakeWebSocket()
        cancel_event = threading.Event()

        def slow_llm_stream(*args, **kwargs):
            yield "[motion: talk] Kalimat pertama selesai. "
            cancel_event.set()
            yield "Kalimat kedua tidak boleh dikirim."

        async def fake_tts(text: str, motion_tag: str = "talk") -> str:
            await asyncio.sleep(0.05)
            return "AUDIO_CANCELLED"

        with patch.object(server, "stream_multimodal_response", side_effect=slow_llm_stream), \
             patch.object(server, "generate_speech_fish_audio", side_effect=fake_tts), \
             patch.object(server, "translate_to_english", return_value=""), \
             patch.object(server, "record_interaction"):
            asyncio.run(
                server._stream_web_chat_response(
                    fake_ws,
                    "halo",
                    "halo",
                    cancel_event,
                )
            )

        types = [m["type"] for m in fake_ws.sent]
        self.assertEqual(types[0], "stream_start")
        self.assertNotIn("stream_end", types)

    def test_companion_overview_local_vs_tunnel_isolation(self):
        fake_history = [
            {"role": "user", "content": "Halo Mooie"},
            {"role": "assistant", "content": "[motion: wave] [happy] Halo juga!"},
        ]
        fake_plan = {
            "project_name": "demo_app",
            "language": "python",
            "staged_files": [{"rel_path": "main.py"}],
        }

        with patch.object(server, "get_chat_history", return_value=fake_history), \
             patch.object(server, "get_affection", return_value={"affection_level": 3, "interaction_count": 42, "days_together": 5}), \
             patch.object(server, "get_top_preferences", return_value=[{"item": "Genshin Impact", "depth_level": 4, "opinion": "seru"}]), \
             patch.object(server, "get_journal_entries", return_value=[{"entry_date": "2026-11-28", "summary": "Ngobrol seru"}]), \
             patch.object(server, "get_session_state", return_value=fake_plan):

            # 1. Akses localhost: is_local=True dan pending_coding_plan muncul
            local_resp = asyncio.run(server.companion_overview_handler(FakeRequest(remote="127.0.0.1")))
            local_data = json.loads(local_resp.text)
            self.assertEqual(local_data["status"], "ok")
            self.assertTrue(local_data["is_local"])
            self.assertIsNotNone(local_data["pending_coding_plan"])
            self.assertEqual(local_data["pending_coding_plan"]["project_name"], "demo_app")
            # Pastikan teks asisten sudah dibersihkan dari tag
            self.assertNotIn("[motion:", local_data["history"][1]["content"])
            self.assertNotIn("[happy]", local_data["history"][1]["content"])

            # 2. Akses Cloudflare Tunnel: is_local=False dan pending_coding_plan tersembunyi
            tunnel_resp = asyncio.run(
                server.companion_overview_handler(
                    FakeRequest(remote="127.0.0.1", headers={"CF-Connecting-IP": "103.1.2.3"})
                )
            )
            tunnel_data = json.loads(tunnel_resp.text)
            self.assertEqual(tunnel_data["status"], "ok")
            self.assertFalse(tunnel_data["is_local"])
            self.assertIsNone(tunnel_data["pending_coding_plan"])

    def test_static_security_middleware_blocks_private_and_allows_web_assets(self):
        from types import SimpleNamespace

        async def _run():
            async def ok_handler(_req):
                return server.web.Response(status=200, text="OK")

            blocked = [
                "/.env",
                "/.git/config",
                "/database/chat.db",
                "/storage/temp/a.mp3",
                "/server.py",
                "/memory_cache.json",
                "/desktop_pet/desktop_pet.py",
            ]
            for path in blocked:
                req = SimpleNamespace(path=path)
                resp = await server.static_security_middleware(req, ok_handler)
                self.assertEqual(resp.status, 403, f"Path sensitif harus diblokir 403: {path}")

            allowed = [
                "/",
                "/index.html",
                "/web/styles.css",
                "/web/app.js",
                "/web/motion_controllers.js",
                "/desktop_pet/node_modules/three/build/three.module.js",
                "/desktop_pet/node_modules/@pixiv/three-vrm/lib/three-vrm.module.js",
            ]
            for path in allowed:
                req = SimpleNamespace(path=path)
                resp = await server.static_security_middleware(req, ok_handler)
                self.assertEqual(resp.status, 200, f"Aset web publik harus diizinkan 200: {path}")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
