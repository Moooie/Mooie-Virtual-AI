"""Tes peta tuts piano virtual (preset Penuh) dan perencanaan nada.

Angka acuan diambil dari DOM situs: C2=36 bertombol "1", C7=96 bertombol "m".
"""
import unittest

import modules.config as config
from skills.piano import mapping

# Fitur piano dimatikan lewat PIANO_ENABLED di runtime; tes ini menguji logikanya.
config.PIANO_ENABLED = True


class TestPianoEnabledFlag(unittest.TestCase):
    """Saklar fitur: default mati supaya kalimat "piano" tidak direbut."""

    def test_intent_off_saat_flag_mati(self):
        from unittest.mock import patch

        from modules.piano_intent import detect_piano_intent

        with patch.object(config, "PIANO_ENABLED", False):
            self.assertIsNone(detect_piano_intent("mainkan piano lagu mrs magic"))
        self.assertIsNotNone(detect_piano_intent("mainkan piano lagu mrs magic"))


class TestKeymap(unittest.TestCase):
    def test_cakupan_dan_keunikan(self):
        keymap = mapping.KEYMAP
        self.assertEqual(len(keymap), 61)
        self.assertEqual(min(keymap), 36)
        self.assertEqual(max(keymap), 96)
        self.assertEqual(len(set(keymap.values())), 61, "setiap tuts harus unik")

    def test_tuts_putih(self):
        spot = {36: "1", 48: "8", 60: "t", 72: "s", 84: "l", 96: "m"}
        for midi, key in spot.items():
            self.assertEqual(mapping.KEYMAP[midi], key)

    def test_tuts_hitam(self):
        # simbol Shift untuk digit, kapital untuk huruf
        spot = {37: "!", 39: "@", 42: "$", 46: "^", 49: "*", 51: "("}
        spot.update({54: "Q", 56: "W", 61: "T", 70: "P", 73: "S", 82: "J", 94: "B"})
        for midi, key in spot.items():
            self.assertEqual(mapping.KEYMAP[midi], key, mapping.midi_to_note(midi))

    def test_nama_not_bolak_balik(self):
        for midi in range(36, 97):
            self.assertEqual(mapping.note_to_midi(mapping.midi_to_note(midi)), midi)
        self.assertEqual(mapping.note_to_midi("C4"), 60)
        self.assertEqual(mapping.note_to_midi("A#3"), 58)
        self.assertEqual(mapping.note_to_midi("Bb3"), 58)


class TestParseNotes(unittest.TestCase):
    def test_format_didukung(self):
        expected = [(60, 1.0), (62, 1.0), (64, 1.0)]
        self.assertEqual(mapping.parse_notes("C4 D4 E4"), expected)
        self.assertEqual(mapping.parse_notes("C4:1 D4:1 E4:1"), expected)
        self.assertEqual(mapping.parse_notes("C4,D4;E4"), expected)
        self.assertEqual(mapping.parse_notes("C4>D4|E4"), expected)

    def test_rest_dan_durasi(self):
        notes = mapping.parse_notes("C4:2 rest:0.5 D4")
        self.assertEqual(notes, [(60, 2.0), (None, 0.5), (62, 1.0)])

    def test_not_tidak_valid_ditolak(self):
        with self.assertRaises(ValueError):
            mapping.parse_notes("H4 X9")
        with self.assertRaises(ValueError):
            mapping.parse_notes("")


class TestPlan(unittest.TestCase):
    def test_oktaf_dasar(self):
        plan = mapping.plan(mapping.parse_notes("C4 D4 E4 F4 G4 A4 B4 C5"), bpm=100)
        self.assertEqual(plan["shift"], 0)
        self.assertEqual([s["key"] for s in plan["steps"]], ["t", "y", "u", "i", "o", "p", "a", "s"])

    def test_geser_oktaf_untuk_nada_rendah(self):
        plan = mapping.plan(mapping.parse_notes("C1 E1 G1"), bpm=100)
        self.assertEqual(plan["shift"], 1)
        self.assertTrue(all(s["midi"] >= 36 for s in plan["steps"]))

    def test_tolak_span_lebih_dari_lima_oktaf(self):
        with self.assertRaises(ValueError):
            mapping.plan(mapping.parse_notes("C1 C7"), bpm=100)

    def test_tolak_nada_terlalu_cepat(self):
        with self.assertRaises(ValueError):
            mapping.plan(mapping.parse_notes("C4:0.05"), bpm=100)

    def test_hold_ms_mengikuti_bpm(self):
        plan = mapping.plan(mapping.parse_notes("C4:1 D4:2"), bpm=60)
        self.assertEqual([s["hold_ms"] for s in plan["steps"]], [1000, 2000])

    def test_rest_tetap_dihitung_jeda(self):
        plan = mapping.plan(mapping.parse_notes("C4 rest:1 D4"), bpm=120)
        self.assertEqual(plan["steps"][1]["key"], None)
        self.assertEqual(plan["steps"][1]["hold_ms"], 500)


class TestIntent(unittest.TestCase):
    def test_lagu_dari_teks(self):
        from modules.piano_intent import detect_piano_intent

        intent = detect_piano_intent("Mooie mainkan piano lagu Mrs Magic dong")
        self.assertEqual(intent["action"], "play")
        self.assertEqual(intent["song"], "mrs magic")

    def test_tanpa_nama_lagu(self):
        from modules.piano_intent import detect_piano_intent

        self.assertEqual(detect_piano_intent("mainkan piano dong")["song"], "")
        self.assertEqual(detect_piano_intent("piano ost genshin impact")["song"], "genshin impact")

    def test_perintah_berhenti(self):
        from modules.piano_intent import detect_piano_intent

        self.assertEqual(detect_piano_intent("stop piano")["action"], "stop")

    def test_bukan_perintah_piano(self):
        from modules.piano_intent import detect_piano_intent

        self.assertIsNone(detect_piano_intent("buatkan codingan website"))
        self.assertIsNone(detect_piano_intent("mainkan musik jazz"))
        self.assertIsNone(detect_piano_intent("aku suka suara piano"))

    def test_nama_lagu_dibersihkan_dari_kata_lisan(self):
        """Bug: "mainkan versi piano dari mrs magic itu" dipakai apa adanya ke LLM,
        sehingga notasi yang dihasilkan melenceng dan tersimpan dengan nama sampah."""
        from modules.piano_intent import detect_piano_intent

        intent = detect_piano_intent("nah, coba kamu mainkan versi piano dari mrs magic itu")
        self.assertEqual(intent["song"], "mrs magic")
        self.assertEqual(
            detect_piano_intent("mainkan piano lagu dari strawberry guy")["song"],
            "strawberry guy",
        )

    def test_get_song_tidak_cocok_substring(self):
        """Entri "versi dari mrs magic itu" tidak boleh dipakai untuk "mrs magic"."""
        from unittest.mock import patch

        import modules.piano_intent as piano_intent

        songs = {"versi dari mrs magic itu": {"bpm": 80.0, "notes": ["E4:1"]}}
        with patch.object(piano_intent, "load_songs", return_value=songs):
            self.assertIsNone(piano_intent.get_song("mrs magic"))
            self.assertIsNotNone(piano_intent.get_song("versi dari mrs magic itu"))

    def test_notasi_terlalu_pendek_diminta_ulang(self):
        """Lagu 16 nada (12 detik) bukan lagu utuh: minta sekali lagi yang lebih panjang."""
        from unittest.mock import patch

        import modules.piano_intent as piano_intent

        pendek = (["E4:1"] * 16, 80.0)
        panjang = (["E4:1"] * 40, 80.0)
        with patch.object(piano_intent, "_llm_notation", side_effect=[pendek, panjang]) as fake:
            notes, bpm = piano_intent.transcribe_song("mrs magic")

        self.assertEqual(fake.call_count, 2)
        self.assertEqual(len(notes), 40)
        self.assertEqual(bpm, 80.0)

    def test_improvisasi_selalu_valid(self):
        from modules.piano_intent import random_melody

        for _ in range(20):
            notes, bpm = random_melody()
            plan = mapping.plan(mapping.parse_notes(notes), bpm)
            self.assertTrue(plan["steps"])


class TestPianoSkillFactory(unittest.TestCase):
    """Bug v1: game_watcher punya registri sendiri, jadi piano tidak pernah dapat browser."""

    def test_browser_dibuat_saat_registri_kosong(self):
        from unittest.mock import patch

        import modules.piano_intent as piano_intent
        from skills.registry import get_registry

        registry = get_registry()
        registry.unregister("browser")
        piano_intent._skill = None
        fake_browser = type("FakeBrowser", (), {"name": "browser", "version": "test"})()

        with patch("skills.browser.BrowserSkill", return_value=fake_browser) as fake_cls:
            skill = piano_intent._get_piano_skill()

        self.assertIsNotNone(skill)
        self.assertIs(skill.browser, fake_browser)
        self.assertIs(registry.get("browser"), fake_browser)
        fake_cls.assert_called_once()

        piano_intent._skill = None
        registry.unregister("browser")


if __name__ == "__main__":
    unittest.main()