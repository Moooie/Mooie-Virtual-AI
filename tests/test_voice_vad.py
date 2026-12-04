"""Tes VAD hands-free: penolakan derau kipas, histeresis, dan gerbang SNR.

Tanpa PortAudio. Hanya fungsi klasifikasi murni yang diuji.
"""

import threading
import unittest
from unittest.mock import patch

import numpy as np

from modules.config import (
    VAD_ENERGY_THRESHOLD,
    VAD_NOISE_RATIO,
    VAD_HARMONY_MIN,
    VAD_THRESHOLD_MAX,
)
from game_watcher.game_watcher import (
    _classify_chunk,
    _segment_passes_snr,
    _vad_threshold,
    format_voice_turn,
)
from game_watcher import game_watcher as gw

SR = 16000
BLOCK = 1024


def _chunk(signal: np.ndarray) -> np.ndarray:
    return np.clip(signal, -32768, 32767).astype(np.int16).reshape(-1, 1)


def _tones(freqs, amp: float = 6000.0, noise: float = 0.0) -> np.ndarray:
    t = np.arange(BLOCK) / SR
    signal = sum(np.sin(2 * np.pi * f * t) for f in freqs) * (amp / max(1, len(freqs)))
    if noise:
        signal += np.random.default_rng(42).normal(0, noise, BLOCK)
    return _chunk(signal)


class TestVoiceVad(unittest.TestCase):
    def test_threshold_rises_above_old_cap(self):
        """Ambang harus bisa naik melebihi cap lama 0.020 saat ruangan berderau."""
        threshold = _vad_threshold(0.02, VAD_NOISE_RATIO)
        self.assertGreater(threshold, 0.02)
        self.assertGreater(threshold, VAD_ENERGY_THRESHOLD)

    def test_threshold_keeps_floor_in_quiet_room(self):
        """Ruangan hening tetap memakai lantai VAD_ENERGY_THRESHOLD."""
        self.assertAlmostEqual(_vad_threshold(0.0, VAD_NOISE_RATIO), VAD_ENERGY_THRESHOLD)

    def test_threshold_dibatasi_plafon_untuk_ruangan_berisik(self):
        """Noise floor 0.0254 (log user) dulu menghasilkan ambang 0.076 = mic mati."""
        self.assertEqual(_vad_threshold(0.0254, VAD_NOISE_RATIO), VAD_THRESHOLD_MAX)
        self.assertLess(VAD_THRESHOLD_MAX, 0.0254 * VAD_NOISE_RATIO)

    def test_fan_hum_is_not_voice_like(self):
        """Dengung kipas 60/120 Hz dengan desau rendah ditolak."""
        result = _classify_chunk(_tones([60, 120], amp=7000, noise=250))
        self.assertFalse(result["voice_like"])
        self.assertLess(result["band_ratio"], 0.5)

    def test_broadband_hiss_is_not_voice_like(self):
        """Desau broadband rata (spektrum datar) ditolak meski RMS tinggi."""
        hiss = _chunk(np.random.default_rng(7).normal(0, 2500, BLOCK))
        result = _classify_chunk(hiss)
        self.assertGreater(result["rms"], 0.05)
        self.assertFalse(result["voice_like"])

    def test_voice_band_burst_is_voice_like(self):
        """Burst pita suara 300-2500 Hz diterima sebagai kandidat ucapan."""
        result = _classify_chunk(_tones([300, 700, 1500, 2500]))
        self.assertTrue(result["voice_like"])
        self.assertGreater(result["band_ratio"], 0.5)

    def test_voice_with_low_rumble_still_voice_like(self):
        """Vokal yang bercampur gemuruh <200 Hz (kipas/meja) tetap diterima.

        Mic array user terukur band_ratio p50 0.329; gerbang lama 0.5 menolak
        separuh frame sehingga VAD tidak pernah terpicu.
        """
        t = np.arange(BLOCK) / SR
        voice = sum(np.sin(2 * np.pi * f * t) for f in (300, 700, 1500, 2500)) * 1500
        rumble = np.sin(2 * np.pi * 60 * t) * 4000
        result = _classify_chunk(_chunk(voice + rumble))
        self.assertLess(result["band_ratio"], 0.5)
        self.assertGreater(result["band_ratio"], 0.3)
        self.assertTrue(result["voice_like"])

    def test_derau_pita_lebar_tidak_bersuara(self):
        """Derau pita lebar bisa punya band_ratio 0.32 (log user) tapi tidak berperiodik."""
        hiss = _chunk(np.random.default_rng(11).normal(0, 4000, BLOCK))
        result = _classify_chunk(hiss)
        self.assertGreaterEqual(result["band_ratio"], 0.30)
        self.assertLess(result["harmony"], VAD_HARMONY_MIN)
        self.assertFalse(result["voice_like"])

    def test_vokal_berperiodik_dianggap_bersuara(self):
        """F0 150 Hz + formant 300/700/1500 Hz: berperiodik, harus lolos."""
        t = np.arange(BLOCK) / SR
        voice = sum(np.sin(2 * np.pi * f * t) for f in (150, 300, 700, 1500)) * 2000
        result = _classify_chunk(_chunk(voice))
        self.assertGreaterEqual(result["harmony"], VAD_HARMONY_MIN)
        self.assertTrue(result["voice_like"])

    def test_snr_gate_rejects_silence_and_noise(self):
        """Segmen hening/derau tidak boleh lolos ke Whisper."""
        silence = np.zeros((BLOCK, 1), dtype=np.int16)
        self.assertFalse(_segment_passes_snr(silence, 0.0055))
        fan = _tones([60], amp=200, noise=100)
        self.assertFalse(_segment_passes_snr(fan, 0.0055))

    def test_snr_gate_accepts_speech_level_signal(self):
        """Ucapan pada level normal lolos gerbang SNR."""
        self.assertTrue(_segment_passes_snr(_tones([440, 880], amp=6000), 0.0055))

    def test_ucapan_pelan_dengan_ekor_hening_tetap_lolos(self):
        """Gerbang lama memakai rata-rata segmen, jadi ekor hening 1 detik menenggelamkannya."""
        quiet = _tones([300, 700, 1500], amp=900)
        silent = np.zeros_like(quiet)
        segment = np.concatenate([quiet] * 6 + [silent] * 10)
        seg_rms, _, loudest = gw._segment_levels(segment)
        # 0.037 = noise_floor 0.0205 * 1.8, ambang efektif di log user.
        self.assertLess(seg_rms, 0.037)
        self.assertGreater(loudest, gw.VAD_ENERGY_THRESHOLD)
        self.assertTrue(_segment_passes_snr(segment, 0.0205))


class TestVoiceTurnMetrics(unittest.TestCase):
    """Telemetri hanya mengukur; tidak boleh mengubah keputusan."""

    def tearDown(self):
        gw.voice_turn_metrics.clear()

    def test_metrics_line_contains_all_stages(self):
        gw._begin_voice_turn()
        gw.voice_turn_metrics["stt_ms"] = 120.0
        gw.voice_turn_metrics["llm_first_token_ms"] = 300.0
        gw.voice_turn_metrics["tts_first_audio_ms"] = 900.0

        line = format_voice_turn("ok")

        self.assertIn("status=ok", line)
        self.assertIn("stt=120.0", line)
        self.assertIn("llm_first_token=300.0", line)
        self.assertIn("tts_first_audio=900.0", line)
        self.assertIn("cache=", line)

    def test_log_clears_metrics(self):
        gw._begin_voice_turn()
        gw._log_voice_turn("ok")
        self.assertEqual(gw.voice_turn_metrics, {})

    def test_no_line_without_active_turn(self):
        gw.voice_turn_metrics.clear()
        self.assertEqual(format_voice_turn(), "")


class TestVadSequencing(unittest.TestCase):
    """Urutan chunk sintetis: hening -> kipas -> ucapan -> hening -> diproses sekali."""

    def setUp(self):
        self.clock = [1000.0]
        self._orig = {
            "noise_floor": gw.vad_noise_floor,
            "effective": gw.vad_effective_threshold,
            "is_mic_muted": gw.is_mic_muted,
            "is_mooie_speaking": gw.is_mooie_speaking,
            "is_processing_or_speaking": gw.is_processing_or_speaking,
            "last_speech_ended_time": gw.last_speech_ended_time,
            "barge_in_triggered": gw.barge_in_triggered,
        }
        gw.vad_noise_floor = 0.002
        gw.vad_effective_threshold = _vad_threshold(0.002, VAD_NOISE_RATIO)
        gw.is_mic_muted = False
        gw.is_mooie_speaking = False
        gw.is_processing_or_speaking = False
        gw.last_speech_ended_time = 0.0
        gw.barge_in_triggered = False

    def tearDown(self):
        gw.vad_noise_floor = self._orig["noise_floor"]
        gw.vad_effective_threshold = self._orig["effective"]
        gw.is_mic_muted = self._orig["is_mic_muted"]
        gw.is_mooie_speaking = self._orig["is_mooie_speaking"]
        gw.is_processing_or_speaking = self._orig["is_processing_or_speaking"]
        gw.last_speech_ended_time = self._orig["last_speech_ended_time"]
        gw.barge_in_triggered = self._orig["barge_in_triggered"]
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()
        gw.voice_turn_metrics.clear()

    def _feed(self, chunk):
        self.clock[0] += 0.064
        with patch.object(gw.time, "time", side_effect=lambda: self.clock[0]):
            gw.audio_callback(chunk, None, None, None)

    def test_fan_then_speech_then_silence_dispatches_once(self):
        processed = []
        done = threading.Event()

        def fake_process(chunks):
            processed.append(list(chunks))
            done.set()

        fan = _tones([60, 120], amp=120, noise=80)
        voice = _tones([300, 700, 1500])

        with patch.object(gw, "process_voice_chat_interaction", side_effect=fake_process):
            for _ in range(8):
                self._feed(fan)
            self.assertFalse(gw.vad_voice_detected)
            self.assertEqual(processed, [])

            for _ in range(10):
                self._feed(voice)
            self.assertTrue(gw.vad_voice_detected)

            silence = np.zeros((BLOCK, 1), dtype=np.int16)
            for _ in range(20):
                self._feed(silence)

            self.assertTrue(done.wait(2.0))
            self.assertEqual(len(processed), 1)
            self.assertGreaterEqual(len(processed[0]), 4)
            self.assertFalse(gw.vad_voice_detected)

    def test_ucapan_diproses_setelah_jeda_1_detik(self):
        """Derau kipas keras menahan timer RMS lama; penutup kini pakai jeda pita suara."""
        voice = _tones([300, 700, 1500])
        fan = _tones([60, 120], amp=9000, noise=400)
        processed = []
        done = threading.Event()

        def fake_process(chunks):
            processed.append(list(chunks))
            done.set()

        with patch.object(gw, "process_voice_chat_interaction", side_effect=fake_process):
            for _ in range(10):
                self._feed(voice)
            self.assertTrue(gw.vad_voice_detected)

            fed = 0
            for _ in range(20):
                self._feed(fan)
                fed += 1
                if done.is_set():
                    break

        self.assertTrue(done.wait(2.0))
        self.assertEqual(len(processed), 1)
        self.assertLessEqual(fed, 18)   # ≤ ~1.15s setelah chunk bersuara terakhir

    @staticmethod
    def _breath_chunk(seed=3):
        """Desis napas: pita suara dominan, tanpa harmonik, di atas derau ruangan."""
        raw = np.clip(
            np.random.default_rng(seed).normal(0, 500, BLOCK), -32768, 32767
        ).astype(np.int16).reshape(-1, 1)
        return gw._highpass_chunk(raw)

    def test_napas_tidak_memotong_kalimat(self):
        """Napas 1.3s di tengah kalimat harus menunda tutup, bukan memotong ucapan."""
        voice = _tones([300, 700, 1500])
        breath = self._breath_chunk()
        processed = []

        with patch.object(
            gw, "process_voice_chat_interaction",
            side_effect=lambda c: processed.append(list(c)),
        ):
            for _ in range(10):
                self._feed(voice)
            self.assertTrue(gw.vad_voice_detected)

            for _ in range(20):
                self._feed(breath)
            self.assertTrue(gw.vad_voice_detected)
            self.assertEqual(processed, [])
            self.assertGreater(gw.vad_last_breath_time, 0.0)

            # Setelah napas, jeda hening 1.0s tetap menutup seperti biasa.
            silence = np.zeros((BLOCK, 1), dtype=np.int16)
            for _ in range(20):
                self._feed(silence)

        self.assertEqual(len(processed), 1)
        self.assertFalse(gw.vad_voice_detected)

    def test_derau_band_tinggi_tidak_menahan_capture_selamanya(self):
        """Desis derau terus-menerus hanya boleh menunda, bukan menggantung capture."""
        voice = _tones([300, 700, 1500])
        breath = self._breath_chunk()

        with patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            for _ in range(10):
                self._feed(voice)
            ended_at = None
            for i in range(70):
                self._feed(breath)
                if not gw.vad_voice_detected:
                    ended_at = i
                    break

        self.assertIsNotNone(ended_at, "desis derau menahan capture tanpa batas")
        self.assertLess(ended_at, 60)   # ≤ ~3.8s, bukan menggantung

    def test_derau_keras_band_rendah_tidak_memicu(self):
        """Dengung kipas/AC keras (band_ratio ~0.00) tidak boleh memicu VAD.

        Log user: band=0.00 rms=0.077 memicu capture 17 detik berisi derau.
        """
        low_band = _tones([60], amp=12000)   # rms ~0.26, band_ratio ~0.00
        with patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            for _ in range(6):
                self._feed(low_band)
            self.assertFalse(gw.vad_voice_detected)

    def test_suara_keras_pita_menengah_tetap_memicu(self):
        """Suara keras berenergi pita suara tetap lolos walau bentuk spektrumnya rata."""
        rng = np.random.default_rng(7)
        loud = _chunk(rng.normal(0, 6000, BLOCK))   # rms ~0.18, band_ratio ~0.45
        with patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            self._feed(loud)
            self._feed(loud)
            self.assertTrue(gw.vad_voice_detected)

    def test_derau_sedang_tetap_ditolak(self):
        """Ambang alternatif harus tetap di atas derau kamar biasa."""
        low_band = _tones([60], amp=400)     # rms ~0.0086, di bawah 1.6x ambang
        with patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            for _ in range(6):
                self._feed(low_band)
            self.assertFalse(gw.vad_voice_detected)

    def test_noise_floor_frozen_while_speech_detected(self):
        """Ambang tidak boleh mengejar level suara sendiri saat kalimat panjang."""
        voice = _tones([300, 700, 1500])
        floor_before = gw.vad_noise_floor
        with patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            for _ in range(300):  # ~19 detik bicara terus-menerus
                self._feed(voice)
            self.assertTrue(gw.vad_voice_detected)
        self.assertAlmostEqual(gw.vad_noise_floor, floor_before, places=6)
        self.assertLess(gw.vad_effective_threshold, _classify_chunk(voice)["rms"])


class TestBargeInMode(unittest.TestCase):
    """Mode turn_based: Mooie menyelesaikan kalimat dulu, mic baru mendengar.

    Tanpa headphone, suara Mooie dari speaker memenuhi ambang duplex dan dulu
    memotong ucapannya sendiri di tengah kalimat.
    """

    def setUp(self):
        self.clock = [1000.0]
        self._orig = {
            "voice_mode": gw.VOICE_MODE,
            "is_mooie_speaking": gw.is_mooie_speaking,
            "is_processing_or_speaking": gw.is_processing_or_speaking,
            "last_speech_ended_time": gw.last_speech_ended_time,
            "effective": gw.vad_effective_threshold,
            "barge_in_triggered": gw.barge_in_triggered,
            "duplex_triggers": gw.duplex_bargein_triggers,
        }
        gw.is_mooie_speaking = True
        gw.is_processing_or_speaking = True
        gw.last_speech_ended_time = 0.0
        gw.vad_effective_threshold = _vad_threshold(0.002, VAD_NOISE_RATIO)
        gw.barge_in_triggered = False
        gw.duplex_bargein_triggers = 0
        gw.duplex_recent_chunks.clear()

    def tearDown(self):
        gw.VOICE_MODE = self._orig["voice_mode"]
        gw.is_mooie_speaking = self._orig["is_mooie_speaking"]
        gw.is_processing_or_speaking = self._orig["is_processing_or_speaking"]
        gw.last_speech_ended_time = self._orig["last_speech_ended_time"]
        gw.vad_effective_threshold = self._orig["effective"]
        gw.barge_in_triggered = self._orig["barge_in_triggered"]
        gw.duplex_bargein_triggers = self._orig["duplex_triggers"]
        gw.duplex_recent_chunks.clear()
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def _feed_loud(self, count=10):
        loud = _tones([300, 700, 1500], amp=12000)
        for _ in range(count):
            self.clock[0] += 0.064
            with patch.object(gw.time, "time", side_effect=lambda: self.clock[0]):
                gw.audio_callback(loud, None, None, None)

    def test_turn_based_tidak_memotong_ucapan_mooie(self):
        gw.VOICE_MODE = "turn_based"
        with patch.object(gw, "signal_barge_in") as barge:
            self._feed_loud(40)   # ~2.5 detik suara keras
        barge.assert_not_called()
        self.assertFalse(gw.barge_in_triggered)

    def test_duplex_masih_memicu_barge_in(self):
        gw.VOICE_MODE = "duplex"
        with patch.object(gw, "signal_barge_in") as barge:
            self._feed_loud(10)
        self.assertTrue(barge.called)
        self.assertTrue(gw.barge_in_triggered)


class TestQuickEditToggle(unittest.TestCase):
    """QuickEdit: select/copy/scroll saat idle, mati saat turn bicara."""

    def setUp(self):
        self._orig = gw.console_quick_edit

    def tearDown(self):
        gw.console_quick_edit = self._orig
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def test_aman_di_luar_console(self):
        """stdin test runner bukan console: tidak boleh melempar, flag tak berubah."""
        gw.console_quick_edit = True
        gw._set_quick_edit(False)
        gw._set_quick_edit(True)
        self.assertTrue(gw.console_quick_edit)

    def test_vad_trigger_mematikan_quick_edit_sebelum_print(self):
        gw.console_quick_edit = True
        gw.is_mic_muted = False
        gw.is_processing_or_speaking = False
        gw.is_mooie_speaking = False
        gw.last_speech_ended_time = 0.0
        gw.vad_effective_threshold = _vad_threshold(0.002, VAD_NOISE_RATIO)
        voice = _tones([300, 700, 1500])
        with patch.object(gw, "_set_quick_edit") as quick_edit, \
                patch.object(gw, "process_voice_chat_interaction", side_effect=lambda c: None):
            for _ in range(4):
                gw.audio_callback(voice, None, None, None)
        quick_edit.assert_any_call(False)


class TestGerbangPitaSuaraSegmen(unittest.TestCase):
    """Dengung yang lolos pemicu per-chunk tidak boleh memakan kuota STT."""

    def tearDown(self):
        gw.voice_turn_metrics.clear()
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def test_derau_kipas_tidak_dikirim_ke_stt(self):
        fan = _tones([60], amp=9000)
        with patch.object(gw, "transcribe_audio") as stt, \
                patch.object(gw, "_log_voice_turn"):
            gw.process_voice_chat_interaction([fan] * 10)
        stt.assert_not_called()

    def test_ucapan_campur_derau_tetap_dikirim_ke_stt(self):
        """Log user: chunk band 0.13-0.29 ditolak karena rata-rata segmen < 0.25.

        Segmen berisi jeda hening + dengung + ucapan harus lolos, asalkan porsi
        chunk berpita suara melewati VAD_MIN_VOICED_RATIO (kipas: 13%).
        """
        fan = _tones([60], amp=9000)
        voice = _tones([300, 700, 1500])
        with patch.object(gw, "transcribe_audio", return_value=("halo", 0.05)) as stt, \
                patch.object(gw, "_log_voice_turn"), \
                patch.object(gw, "process_text_interaction"):
            gw.process_voice_chat_interaction([fan] * 10 + [voice] * 8 + [fan] * 6)
        self.assertTrue(stt.called)

    def test_ucapan_tetap_dikirim_ke_stt(self):
        voice = _tones([300, 700, 1500])
        with patch.object(gw, "transcribe_audio", return_value=("halo", 0.05)) as stt, \
                patch.object(gw, "_log_voice_turn"), \
                patch.object(gw, "process_text_interaction"):
            gw.process_voice_chat_interaction([voice] * 16)
        self.assertTrue(stt.called)

    def test_transkrip_derau_ditolak_dari_no_speech_prob(self):
        """Gerbang lokal tumpang tindih di room user; Whisper yang memutuskan."""
        voice = _tones([300, 700, 1500])
        with patch.object(gw, "transcribe_audio", return_value=("terima kasih", 0.95)), \
                patch.object(gw, "_log_voice_turn"), \
                patch.object(gw, "process_text_interaction") as chat:
            gw.process_voice_chat_interaction([voice] * 16)
        chat.assert_not_called()

    def test_no_speech_prob_rendah_tetap_diproses(self):
        voice = _tones([300, 700, 1500])
        with patch.object(gw, "transcribe_audio", return_value=("halo mooie", 0.10)), \
                patch.object(gw, "_log_voice_turn"), \
                patch.object(gw, "process_text_interaction") as chat:
            gw.process_voice_chat_interaction([voice] * 16)
        chat.assert_called_once()


class TestVoiceStatusEndpoint(unittest.TestCase):
    """Endpoint indikator privasi mengembalikan JSON dengan CORS untuk Desktop Pet."""

    def _call(self, payload, matched_origin=None):
        import io as _io

        class FakeHandler:
            def __init__(self):
                self.headers = []
                self.status = None
                self.wfile = _io.BytesIO()
                self._matched_cors_origin = matched_origin

            def send_response(self, code):
                self.status = code

            def send_header(self, key, value):
                self.headers.append((key, value))

            def end_headers(self):
                pass

        fake = FakeHandler()
        gw.GameWatcherLocalHandler._send_json(fake, payload)
        return fake

    def test_json_payload_and_cors(self):
        import io as _io
        import json as _json

        # 1. Tanpa Origin: tidak ada wildcard '*', Vary: Origin terpasang
        fake = self._call({"mic_muted": True, "listening": False, "speaking": False})
        body = _json.loads(fake.wfile.getvalue().decode("utf-8"))
        self.assertEqual(fake.status, 200)
        self.assertTrue(body["mic_muted"])
        headers = dict(fake.headers)
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
        self.assertEqual(headers.get("Vary"), "Origin")
        self.assertEqual(headers.get("Content-Type"), "application/json")

        # 2. Origin Tauri yang diizinkan direfleksikan secara ketat + Vary: Origin
        allowed_h = gw.GameWatcherLocalHandler.__new__(gw.GameWatcherLocalHandler)
        allowed_h.path = "/api/voice_status"
        allowed_h.headers = {"Host": "127.0.0.1:8001", "Origin": "http://tauri.localhost"}
        allowed_h.wfile = _io.BytesIO()
        allowed_resp_headers = []
        allowed_status = {}
        allowed_h.send_response = lambda code: allowed_status.__setitem__("code", code)
        allowed_h.send_header = lambda k, v: allowed_resp_headers.append((k, v))
        allowed_h.end_headers = lambda: None
        gw.GameWatcherLocalHandler.do_GET(allowed_h)
        self.assertEqual(allowed_status.get("code"), 200)
        allowed_hdrs = dict(allowed_resp_headers)
        self.assertEqual(allowed_hdrs.get("Access-Control-Allow-Origin"), "http://tauri.localhost")
        self.assertEqual(allowed_hdrs.get("Vary"), "Origin")

        # 3. Origin tidak dikenal ditolak 403 tanpa header ACAO
        evil_h = gw.GameWatcherLocalHandler.__new__(gw.GameWatcherLocalHandler)
        evil_h.path = "/api/voice_status"
        evil_h.headers = {"Host": "127.0.0.1:8001", "Origin": "https://evil.example"}
        evil_h.wfile = _io.BytesIO()
        evil_resp_headers = []
        evil_status = {}
        evil_h.send_response = lambda code: evil_status.__setitem__("code", code)
        evil_h.send_header = lambda k, v: evil_resp_headers.append((k, v))
        evil_h.end_headers = lambda: None
        gw.GameWatcherLocalHandler.do_GET(evil_h)
        self.assertEqual(evil_status.get("code"), 403)
        self.assertIsNone(dict(evil_resp_headers).get("Access-Control-Allow-Origin"))


class TestPlaybackStateTeardown(unittest.TestCase):
    """Bug v1.7.2: jalur pygame lokal tidak menurunkan is_mooie_speaking.

    Selama flag itu True, audio_callback langsung return dan mikrofon bisu
    tanpa pesan sama sekali ("mic mendengarkan tidak muncul").
    """

    def setUp(self):
        self._orig = {
            "is_mooie_speaking": gw.is_mooie_speaking,
            "last_speech_ended_time": gw.last_speech_ended_time,
        }

    def tearDown(self):
        gw.is_mooie_speaking = self._orig["is_mooie_speaking"]
        gw.last_speech_ended_time = self._orig["last_speech_ended_time"]
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def test_local_pygame_playback_clears_speaking_flag(self):
        item = {
            "audio_bytes": b"\x00" * 4800,
            "clean_display_text": "halo",
            "expression": "happy",
            "motion_tag": "idle",
        }
        with gw.vad_lock:
            gw.vad_pre_roll.append(np.zeros((BLOCK, 1), dtype=np.int16))
        gw.last_speech_ended_time = 0.0

        with patch.object(gw.http_pool, "post", side_effect=OSError("pet mati")), \
                patch.object(gw.pygame.mixer, "get_init", return_value=True), \
                patch.object(gw.pygame.mixer.music, "load"), \
                patch.object(gw.pygame.mixer.music, "play"), \
                patch.object(gw.pygame.mixer.music, "get_busy", return_value=False), \
                patch.object(gw.time, "sleep", return_value=None):
            res = gw.play_speech_item(item)

        self.assertTrue(res["success"])
        self.assertFalse(res["sent_to_pet"])
        self.assertFalse(gw.is_mooie_speaking)
        self.assertGreater(gw.last_speech_ended_time, 0.0)
        self.assertEqual(len(gw.vad_pre_roll), 0)


class TestPianoMutesVad(unittest.TestCase):
    """Bug v1.7.2: saat piano berbunyi, capture yang terlanjur terbuka dibiarkan
    menggantung, lalu jaring pengaman 25 detik mengirim keheningan ke Whisper."""

    def setUp(self):
        self._vad = gw.vad_voice_detected
        self._start = gw.vad_voice_start

    def tearDown(self):
        gw.vad_voice_detected = self._vad
        gw.vad_voice_start = self._start
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def test_capture_ditutup_saat_piano_berbunyi(self):
        gw.vad_voice_detected = True
        gw.vad_voice_start = 1000.0
        with gw.vad_lock:
            gw.vad_pre_roll.append(np.zeros((BLOCK, 1), dtype=np.int16))
            gw.vad_audio_chunks = [np.zeros((BLOCK, 1), dtype=np.int16)]

        with patch.object(gw, "is_instrument_playing", return_value=True):
            gw.audio_callback(np.zeros((BLOCK, 1), dtype=np.int16), None, None, None)

        self.assertFalse(gw.vad_voice_detected)
        self.assertIsNone(gw.vad_voice_start)
        self.assertEqual(gw.vad_audio_chunks, [])
        self.assertEqual(len(gw.vad_pre_roll), 0)


class TestGerbangDerauKipas(unittest.TestCase):
    """Derau kipas (rms 0.026, band 0.20) memicu capture 90 detik lalu Whisper
    berhalusinasi "Selamat menikmati. Terima kasih."."""

    def setUp(self):
        self._state = (gw.vad_voice_detected, gw.vad_voice_start, gw.vad_last_voiced_time)
        self._stats = (gw.vad_rms_sum, gw.vad_rms_sq_sum, gw.vad_capture_count)
        self._echo = gw.last_speech_ended_time
        self._floor = gw.vad_noise_floor
        self._muted = gw.is_mic_muted
        gw.is_mic_muted = False
        gw.last_speech_ended_time = 0.0
        gw.vad_noise_floor = 0.0007

    def tearDown(self):
        gw.vad_voice_detected, gw.vad_voice_start, gw.vad_last_voiced_time = self._state
        gw.vad_rms_sum, gw.vad_rms_sq_sum, gw.vad_capture_count = self._stats
        gw.last_speech_ended_time = self._echo
        gw.vad_noise_floor = self._floor
        gw.is_mic_muted = self._muted
        with gw.vad_lock:
            gw._reset_utterance_locked()
        gw.vad_pre_roll.clear()

    def _feed(self, chunks):
        """Kirim chunk lewat audio_callback dengan guard yang sama seperti runtime."""
        with patch.object(gw, "is_instrument_playing", return_value=False), \
             patch.object(gw, "is_processing_or_speaking", False), \
             patch.object(gw, "is_mooie_speaking", False), \
             patch.object(gw, "_set_quick_edit"):
            for chunk in chunks:
                gw.audio_callback(chunk, None, None, None)

    def test_capture_dibatalkan_saat_derau_tanpa_suara(self):
        gw.vad_voice_detected = True
        gw.vad_voice_start = 1000.0
        gw.vad_last_voiced_time = gw.time.time() - (gw.VAD_VOICE_GAP_TIMEOUT + 0.5)
        # Derau kipas: energi rendah & stabil, tidak ada pita suara 200-3800 Hz.
        fan = [_tones([70, 110], amp=9000.0, noise=400.0) for _ in range(6)]

        self._feed(fan)

        self.assertFalse(gw.vad_voice_detected)
        self.assertEqual(gw.vad_audio_chunks, [])

    def test_ucapan_pita_rendah_tidak_dibatalkan(self):
        """Mic user: band_ratio ucapan bisa 0.15-0.52. RMS yang naik-turun per suku
        kata harus menang atas gerbang "tanpa suara manusia"."""
        gw.vad_voice_detected = True
        gw.vad_voice_start = 1000.0
        gw.vad_last_voiced_time = gw.time.time() - (gw.VAD_VOICE_GAP_TIMEOUT + 0.5)
        speech = [
            _tones([300, 700], amp=2500.0 if i % 2 == 0 else 9000.0, noise=200.0)
            for i in range(6)
        ]

        self._feed(speech)

        self.assertTrue(gw.vad_voice_detected)
        self.assertGreaterEqual(len(gw.vad_audio_chunks), 5)

    def test_segmen_derau_ditolak_sebelum_whisper(self):
        fan_chunks = [_tones([70, 110], amp=9000.0, noise=400.0) for _ in range(12)]
        with patch.object(gw, "_segment_passes_snr", return_value=True), \
             patch.object(gw, "transcribe_audio") as stt, \
             patch.object(gw, "process_text_interaction") as chat, \
             patch.object(gw, "_log_voice_turn"):
            gw.process_voice_chat_interaction(fan_chunks)

        stt.assert_not_called()
        chat.assert_not_called()

    def test_gerbang_snr_pakai_lantai_mutlak(self):
        quiet = np.zeros((BLOCK, 1), dtype=np.int16)
        self.assertFalse(gw._segment_passes_snr(quiet, 0.0007))


class TestSttMetadata(unittest.TestCase):
    """no_speech_prob dari verbose_json dipakai sebagai penentu derau vs ucapan."""

    def test_prob_terendah_diambil_dari_segmen_berteks(self):
        res = {
            "segments": [
                {"text": "", "no_speech_prob": 0.99},
                {"text": "halo mooie", "no_speech_prob": 0.12},
                {"text": "apa kabar", "no_speech_prob": 0.30},
            ]
        }
        self.assertAlmostEqual(gw._stt_no_speech_prob(res), 0.12)

    def test_tanpa_metadata_dianggap_ucapan(self):
        self.assertEqual(gw._stt_no_speech_prob({"text": "halo"}), 0.0)
        self.assertEqual(gw._stt_no_speech_prob(object()), 0.0)

    def test_objek_segmen_sdk_didukung(self):
        class Seg:
            text = "halo"
            no_speech_prob = 0.4

        class Res:
            segments = [Seg()]

        self.assertAlmostEqual(gw._stt_no_speech_prob(Res()), 0.4)


class TestHalusinasiStt(unittest.TestCase):
    """Frasa penutup karangan Whisper hanya ditolak bila seluruh transkrip
    tersusun dari frasa itu dan segmennya panjang / pita suaranya rendah."""

    def test_derau_panjang_ditolak(self):
        self.assertTrue(gw._looks_like_hallucination("Selamat menikmati. Terima kasih.", 90.0, 0.2))
        self.assertTrue(gw._looks_like_hallucination("selamat menikmati terima kasih terima kasih", 12.0, 0.3))
        self.assertTrue(gw._looks_like_hallucination("Thank you for watching!", 8.0, 0.4))
        self.assertTrue(gw._looks_like_hallucination("", 2.0, 0.9))
        self.assertTrue(gw._looks_like_hallucination("...", 2.0, 0.9))

    def test_ucapan_asli_tidak_ditolak(self):
        self.assertFalse(gw._looks_like_hallucination("Terima kasih ya!", 1.4, 0.9))
        self.assertFalse(gw._looks_like_hallucination("Terima kasih, tapi aku belum selesai", 5.0, 0.8))
        self.assertFalse(gw._looks_like_hallucination("selamat menikmati makan malamnya", 30.0, 0.2))

    def test_halusinasi_gabungan_kata_derau_ditolak(self):
        """Kasus nyata: kipas memicu capture, Whisper mengarang "terima kasih terima kasih, selamat makan"."""
        self.assertTrue(
            gw._looks_like_hallucination("Terima kasih, terima kasih. Selamat makan!", 2.0, 0.5)
        )
        self.assertTrue(gw._looks_like_hallucination("Indonesia.", 2.0, 0.5))

    def test_kalimat_nyata_with_satu_kata_daftar_tetap_lolos(self):
        self.assertFalse(gw._looks_like_hallucination("Selamat makan ya, jangan lupa minum", 2.0, 0.9))

    def test_gema_prompt_whisper_ditolak(self):
        """Derau panjang membuat Whisper mengulang STT_PROMPT jadi kalimat."""
        self.assertTrue(
            gw._looks_like_hallucination(
                "Pernyataan bahasa Indonesia bersama Mooie. Terima kasih.", 4.5, 0.35
            )
        )
        self.assertFalse(
            gw._looks_like_hallucination("Ayo ngobrol bahasa Indonesia sama Mooie", 2.0, 0.9)
        )


class TestPeredamDerau(unittest.TestCase):
    """Peredam mic: gemuruh kipas <200 Hz dibuang, pita suara dipertahankan."""

    def _rms(self, data):
        arr = np.asarray(data, dtype=np.float64).reshape(-1)
        return float(np.sqrt(np.mean(arr ** 2)))

    def test_highpass_membuang_gemuruh_kapas(self):
        fan = _tones([60, 120], amp=9000.0)
        out = gw._highpass_chunk(fan)
        self.assertLess(self._rms(out), self._rms(fan) * 0.35)

    def test_highpass_mempertahankan_pita_suara(self):
        voice = _tones([700, 1500])
        out = gw._highpass_chunk(voice)
        self.assertGreater(self._rms(out), self._rms(voice) * 0.8)

    def test_chunk_derau_murni_dibisukan(self):
        fan = _tones([60], amp=9000)
        out = gw._denoise_segments([fan], [_classify_chunk(fan)])
        self.assertEqual(float(np.max(np.abs(out))), 0.0)

    def test_chunk_ucapan_tetap_berbunyi(self):
        voice = _tones([300, 700, 1500])
        out = gw._denoise_segments([voice], [_classify_chunk(voice)])
        self.assertGreater(float(np.max(np.abs(out))), 1000.0)


class TestJadwalTidur(unittest.TestCase):
    """Jadwal tidur 23:59-04:30, termasuk lintas tengah malam."""

    def test_parse_hhmm(self):
        self.assertEqual(gw._parse_hhmm("23:59"), 23 * 60 + 59)
        self.assertEqual(gw._parse_hhmm("04:30"), 4 * 60 + 30)
        self.assertEqual(gw._parse_hhmm(" 00:00 "), 0)
        # Format salah dianggap 00:00 agar tidak crash saat startup
        self.assertEqual(gw._parse_hhmm("ab"), 0)
        self.assertEqual(gw._parse_hhmm("25:00"), 0)
        self.assertEqual(gw._parse_hhmm(""), 0)

    def test_jendela_lintas_tengah_malam(self):
        start, end = gw._parse_hhmm("23:59"), gw._parse_hhmm("04:30")
        def at(hh, mm):
            return gw._is_sleep_window(hh * 60 + mm, start, end)
        self.assertFalse(at(23, 58))
        self.assertTrue(at(23, 59))
        self.assertTrue(at(0, 0))
        self.assertTrue(at(2, 15))
        self.assertTrue(at(4, 29))
        self.assertFalse(at(4, 30))
        self.assertFalse(at(12, 0))

    def test_jendela_normal_dan_kosong(self):
        start, end = gw._parse_hhmm("01:00"), gw._parse_hhmm("03:00")
        self.assertTrue(gw._is_sleep_window(60, start, end))
        self.assertFalse(gw._is_sleep_window(59, start, end))
        self.assertFalse(gw._is_sleep_window(180, start, end))
        # start == end berarti jadwal nonaktif, bukan 24 jam
        self.assertFalse(gw._is_sleep_window(120, 120, 120))


class TestTidurGerbang(unittest.TestCase):
    """Saat tidur: tidak ada panggilan LLM/TTS normal, hanya balasan mengantuk."""

    def setUp(self):
        gw.is_sleeping = True
        gw.sleep_last_reply_time = 0.0
        gw.sleep_manual_wake_until = 0.0
        gw.mic_muted_before_sleep = False
        gw.is_mic_muted = False

    def tearDown(self):
        gw.is_sleeping = False
        gw.sleep_last_reply_time = 0.0
        gw.sleep_manual_wake_until = 0.0
        gw.is_mic_muted = False

    def test_teks_tidak_memanggil_llm_saat_tidur(self):
        with patch.object(gw, "generate_and_play_speech") as speech, \
             patch.object(gw, "signal_barge_in") as barge, \
             patch.object(gw, "play_sentence_stream") as stream:
            gw.process_text_interaction("Mooie, kamu tidur?")
        barge.assert_not_called()          # bukti keluar sebelum jalur LLM disiapkan
        stream.assert_not_called()
        speech.assert_called_once()
        self.assertEqual(speech.call_args.args[0], gw.SLEEPY_REPLY)

    def test_balasan_mengantuk_dibatasi_cooldown(self):
        with patch.object(gw, "generate_and_play_speech") as speech:
            gw.process_text_interaction("halo?")
            gw.process_text_interaction("halo lagi?")
        self.assertEqual(speech.call_count, 1)

    def test_suara_dan_layar_diam_saat_tidur(self):
        with patch.object(gw, "analyze_screen_with_9router") as vision, \
             patch.object(gw, "capture_screen_base64") as cap, \
             patch.object(gw, "generate_and_play_speech") as speech:
            gw.capture_and_react("manual")
            gw.process_voice_chat_interaction([np.zeros((BLOCK, 1), dtype=np.int16)])
        vision.assert_not_called()
        cap.assert_not_called()
        speech.assert_not_called()

    def test_tidur_menyimpan_dan_memulihkan_mute(self):
        gw.is_mic_muted = True
        gw.is_sleeping = False
        with patch.object(gw, "_set_mic_muted") as set_muted:
            gw._enter_sleep("tes")
            self.assertTrue(gw.is_sleeping)
            set_muted.assert_called_once_with(True)
            self.assertTrue(gw.mic_muted_before_sleep)
            gw._wake_up(manual=False)
        self.assertFalse(gw.is_sleeping)
        self.assertEqual(set_muted.call_args.args[0], True)

    def test_endpoint_toggle_sleep(self):
        handler = gw.GameWatcherLocalHandler.__new__(gw.GameWatcherLocalHandler)
        handler.path = "/api/toggle_sleep"
        handler._send_ok = lambda: setattr(handler, "_ok_sent", True)
        with patch.object(gw.threading, "Thread") as thread:
            gw.GameWatcherLocalHandler.do_GET(handler)
        self.assertTrue(getattr(handler, "_ok_sent", False))
        self.assertIs(thread.call_args.kwargs["target"], gw.safe_toggle_sleep)

    def test_jadwal_menghormati_bangun_manual(self):
        with patch.object(gw, "_in_sleep_window", return_value=True):
            gw.is_sleeping = False
            gw.sleep_manual_wake_until = gw.time.time() + 60
            self.assertFalse(gw._sleep_should_be_active())
            gw.sleep_manual_wake_until = gw.time.time() - 1
            self.assertTrue(gw._sleep_should_be_active())


if __name__ == "__main__":
    unittest.main()
