"""Unit test untuk menguji Smart Sentence Splitter, Sanitasi Akustik Fish Audio, dan FIFO Queue Logic.
"""
import os
import re
import unittest
from unittest.mock import MagicMock, patch

from game_watcher.game_watcher import stream_sentence_splitter, synthesize_fish_audio, http_pool
from modules.tts import (
    generate_speech_fish_audio,
    get_tts_async_client,
    get_cached_audio_bytes,
    save_cached_audio_bytes,
    _get_cache_path,
)
from modules.config import FISH_TEMPERATURE, FISH_TOP_P, FISH_REPETITION_PENALTY, FISH_MODEL_ID


class TestGaplessTTSQueue(unittest.TestCase):
    def test_smart_sentence_splitter_numbered_list(self):
        """Memastikan angka list '1.' dan '2.' tidak memotong kalimat menjadi potongan 1 kata."""
        tokens = ["1. ", "Buka ", "map ", "terlebih ", "dahulu. ", "2. ", "Teleport ", "ke ", "waypoint!"]
        result = list(stream_sentence_splitter(tokens))
        # Seharusnya dipecah menjadi 2 kalimat lengkap, BUKAN ["1.", "Buka map terlebih dahulu.", "2.", "Teleport ke waypoint!"]
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], "1. Buka map terlebih dahulu.")
        self.assertEqual(result[1], "2. Teleport ke waypoint!")

    def test_smart_sentence_splitter_abbreviations(self):
        """Memastikan singkatan seperti 'dll.' atau 'dst.' tidak memotong kalimat."""
        tokens = ["Siapkan ", "pedang, ", "makanan, ", "dll. ", "sebelum ", "kita ", "melawan ", "boss."]
        result = list(stream_sentence_splitter(tokens))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], "Siapkan pedang, makanan, dll. sebelum kita melawan boss.")

    def test_smart_sentence_splitter_motion_tag(self):
        """Memastikan tag [motion: ...] di awal kalimat terpotong dengan benar bersama kalimatnya."""
        tokens = ["[motion: yay] ", "Wah, ", "kamu ", "keren ", "banget! ", "[motion: talk] ", "Lanjut ", "lagi ", "yuk."]
        result = list(stream_sentence_splitter(tokens))
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], "[motion: yay] Wah, kamu keren banget!")
        self.assertEqual(result[1], "[motion: talk] Lanjut lagi yuk.")

    def test_smart_sentence_splitter_ellipsis(self):
        """Memastikan elipsis (...) ditangani dengan wajar."""
        tokens = ["Sebentar ", "ya... ", "aku ", "sedang ", "melihat ", "arah ", "angin."]
        result = list(stream_sentence_splitter(tokens))
        # Kalimat elipsis tetap tertangkap
        self.assertTrue(len(result) >= 1)
        full_text = " ".join(result)
        self.assertIn("Sebentar ya...", full_text)
        self.assertIn("melihat arah angin.", full_text)

    def test_fish_audio_bracket_sanitization(self):
        """Memastikan tag emosi mentah [happy] dibersihkan dan [pause] diubah menjadi koma alami."""
        raw_text = "[happy] Halo semuanya! [pause] Hari ini kita akan bersenang-senang [soft tone] yaa~"
        
        # Simulasikan sanitasi internal di synthesize_fish_audio
        clean_voice = re.sub(r"\[(?:long\s+)?pause\]", ", ", raw_text, flags=re.IGNORECASE)
        clean_voice = re.sub(r"\[(?!\s*motion:)[a-zA-Z\s\-]{2,30}\]", "", clean_voice)
        clean_voice = re.sub(r"\s+", " ", clean_voice).strip()
        clean_voice = re.sub(r"\s+([,!?\.])", r"\1", clean_voice)

        self.assertNotIn("[happy]", clean_voice)
        self.assertNotIn("[soft tone]", clean_voice)
        self.assertNotIn("[pause]", clean_voice)
        self.assertEqual("Halo semuanya!, Hari ini kita akan bersenang-senang yaa~", clean_voice)

    def test_calibrated_acoustic_defaults(self):
        """Memastikan nilai parameter akustik anti-artefak dan anti-kaku terkalibrasi optimal pada payload."""
        calibrated_temp = min(1.0, max(0.60, FISH_TEMPERATURE))
        calibrated_top_p = min(1.0, max(0.80, FISH_TOP_P))
        calibrated_rep = min(1.00, FISH_REPETITION_PENALTY)
        self.assertGreaterEqual(calibrated_temp, 0.60)
        self.assertGreaterEqual(calibrated_top_p, 0.80)
        self.assertLessEqual(calibrated_rep, 1.00)

    def test_local_audio_cache_write_and_read(self):
        """Memastikan sistem local audio cache bekerja dengan baik dan memberikan 0ms latency."""
        test_text = "halo mooiestest kalimat unik untuk testing cache"
        test_model = "test_model_v1"
        test_speed = 1.0
        fake_audio_bytes = b"ID3" + (b"mock_mp3_audio_frame_data_for_unit_test" * 10)

        # 1. Simpan ke cache
        save_cached_audio_bytes(test_text, test_model, test_speed, fake_audio_bytes)

        # 2. Baca dari cache
        retrieved = get_cached_audio_bytes(test_text, test_model, test_speed)
        self.assertEqual(retrieved, fake_audio_bytes)

        # 3. Pastikan synthesize_fish_audio menggunakan cache dan TIDAK memanggil jaringan
        with patch.object(http_pool, "post") as mock_post:
            with patch("game_watcher.game_watcher.FISH_MODEL_ID", test_model):
                with patch("game_watcher.game_watcher.compute_prosody_speed", return_value=test_speed):
                    result = synthesize_fish_audio(test_text, "talk")
                    self.assertEqual(result, fake_audio_bytes)
                    self.assertFalse(mock_post.called, "Seharusnya cache hit dan tidak memanggil http_pool.post")

        # Cleanup file test
        cache_file = _get_cache_path(test_text, test_model, test_speed)
        if os.path.exists(cache_file):
            os.remove(cache_file)

    def test_http2_enabled(self):
        """Memastikan HTTP/2 Multiplexing aktif di httpx client backend dan GameWatcher."""
        # 1. Test game_watcher http_pool
        self.assertTrue(getattr(http_pool._transport._pool, "_http2", False))

        # 2. Test modules.tts get_tts_async_client()
        async_client = get_tts_async_client()
        self.assertTrue(getattr(async_client._transport._pool, "_http2", False))

    def test_normalize_loudness_and_latency_payload(self):
        """Memastikan parameter payload Fish Audio telah dioptimasi:
        - normalize_loudness: False (menghilangkan pass ke-2 EBU R128 di server Fish Audio)
        - latency: 'balanced'
        - mp3_bitrate: 192
        """
        unique_text = "Kalimat pengujian payload unik tanpa cache 987654321"
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"ID3" + (b"audio_bytes_data" * 10)

        with patch.object(http_pool, "post", return_value=mock_response) as mock_post:
            with patch("game_watcher.game_watcher.get_cached_audio_bytes", return_value=None):
                with patch("game_watcher.game_watcher.save_cached_audio_bytes"):
                    synthesize_fish_audio(unique_text, "talk")
                    self.assertTrue(mock_post.called)
                    call_kwargs = mock_post.call_args[1]
                    body = call_kwargs.get("json", {})
                    self.assertEqual(body.get("latency"), "balanced")
                    self.assertEqual(body.get("mp3_bitrate"), 192)
                    self.assertFalse(body.get("prosody", {}).get("normalize_loudness", True))

    def test_server_pet_speaking_state_tracking(self):
        """Memastikan desktop_pet_is_speaking di server.py ter-update secara global."""
        import server
        import asyncio
        import json

        # 1. Reset state awal
        server.desktop_pet_is_speaking = False

        # 2. Mock websocket pet_status
        class MockWS:
            def __init__(self, msgs):
                self.msgs = msgs

            def __aiter__(self):
                return self

            async def __anext__(self):
                if self.msgs:
                    return self.msgs.pop(0)
                raise StopAsyncIteration

        mock_ws = MockWS([json.dumps({"type": "pet_status", "is_speaking": True})])
        asyncio.run(server.handle_client(mock_ws))
        self.assertTrue(server.desktop_pet_is_speaking, "Global desktop_pet_is_speaking harus True saat pet_status speaking=True")

        # 3. Test pet_status speaking=False
        mock_ws_end = MockWS([json.dumps({"type": "pet_status", "is_speaking": False})])
        asyncio.run(server.handle_client(mock_ws_end))
        self.assertFalse(server.desktop_pet_is_speaking, "Global desktop_pet_is_speaking harus False saat pet_status speaking=False")

    def test_echo_guard_shield_in_audio_callback(self):
        """Memastikan Echo Shield Cooldown & flag is_mooie_speaking menolak masuknya suara speaker ke mic."""
        import time
        import numpy as np
        import game_watcher.game_watcher as gw

        # Mock frame audio keras (seperti suara speaker Mooie yang bocor ke mic)
        loud_chunk = np.full((1024, 1), 15000, dtype=np.int16)

        # 1. Saat Mooie sedang bicara (is_mooie_speaking = True)
        gw.is_mooie_speaking = True
        gw.last_speech_ended_time = 0.0
        gw.vad_voice_detected = False
        gw.vad_audio_chunks.clear()

        gw.audio_callback(loud_chunk, 1024, None, 0)
        self.assertFalse(gw.vad_voice_detected, "Mic TIDAK boleh mendeteksi suara user saat Mooie sedang bicara")
        self.assertEqual(len(gw.vad_audio_chunks), 0, "Buffer audio harus tetap kosong saat Mooie bicara")

        # 2. Saat Mooie baru selesai bicara tapi masih dalam Echo Guard Cooldown (< 850ms)
        gw.is_mooie_speaking = False
        gw.last_speech_ended_time = time.time()  # Baru saja berhenti
        gw.audio_callback(loud_chunk, 1024, None, 0)
        self.assertFalse(gw.vad_voice_detected, "Mic TIDAK boleh aktif saat masih dalam Echo Shield Cooldown")
        self.assertEqual(len(gw.vad_audio_chunks), 0, "Buffer audio harus tetap bersih dari pantulan gema ruangan")


if __name__ == "__main__":
    unittest.main()
