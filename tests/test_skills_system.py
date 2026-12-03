"""Test suite untuk Sistem Skill Mooie (Fitur No. 1, No. 5, No. 7, No. 8).
Memverifikasi:
1. Skill Registry & Dynamic Permissions & Audit Log
2. Weekly Automated Backup & Windows DPAPI Encryption & Retention Rotation
3. Browser Playwright Automation Privacy Guard & Killswitch Ctrl+Alt+X
4. Voice Full-Duplex Synthesis Prefetching & Adaptive Barge-in
"""
import os
import sys
import time
import zipfile
import json
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from skills.base import SkillBase, SkillContext, SkillResult, SkillPermission
from skills.registry import SkillRegistry
from skills.backup.dpapi import protect_data, unprotect_data
from skills.backup.skill import BackupSkill
from skills.browser.privacy import is_domain_forbidden, is_safe_input_selector, redact_pii
from skills.browser.killswitch import BrowserKillSwitch
from skills.browser.skill import BrowserSkill


class DummySensitiveSkill(SkillBase):
    name = "sensitive_op"
    version = "1.0.0"
    permissions = {SkillPermission.SYSTEM_COMMAND}

    def execute(self, context: SkillContext, **kwargs) -> SkillResult:
        return SkillResult(success=True, message="Sensitive operation succeeded.")


class DummyWriteSkill(SkillBase):
    name = "write_op"
    version = "1.0.0"
    permissions = {SkillPermission.FILESYSTEM_WRITE}

    def execute(self, context: SkillContext, **kwargs) -> SkillResult:
        return SkillResult(success=True, message="Write operation succeeded.")


class TestSkillSystemAndRoadmap(unittest.TestCase):

    # -------------------------------------------------------------
    # SUITE 1: SKILL BASE, REGISTRY, AUDIT, & PERMISSION MODEL (NO. 8)
    # -------------------------------------------------------------
    def test_registry_registration_and_list(self):
        reg = SkillRegistry()
        dummy = DummySensitiveSkill()
        reg.register(dummy)
        self.assertIsNotNone(reg.get("sensitive_op"))
        skills = reg.list_skills()
        self.assertTrue(any(s["name"] == "sensitive_op" for s in skills))

    def test_permission_guard_blocks_unauthorized_call(self):
        reg = SkillRegistry()
        reg.register(DummySensitiveSkill())

        # Caller biasa tanpa flag is_admin harus ditolak
        user_ctx = SkillContext(caller="guest", is_admin=False)
        res = reg.execute("sensitive_op", user_ctx)
        self.assertFalse(res.success)
        self.assertIn("Izin ditolak", res.error)

        # Admin caller harus diizinkan
        admin_ctx = SkillContext(caller="admin", is_admin=True)
        res_admin = reg.execute("sensitive_op", admin_ctx)
        self.assertTrue(res_admin.success)

    def test_audit_log_recorded_in_db(self):
        reg = SkillRegistry()
        reg.register(DummySensitiveSkill())
        admin_ctx = SkillContext(caller="test_runner", platform="test_suite", is_admin=True)
        res = reg.execute("sensitive_op", admin_ctx)
        self.assertTrue(res.success)

        from modules.db import get_chat_db
        with get_chat_db() as conn:
            row = conn.execute(
                "SELECT skill_name, caller, success FROM skill_audit WHERE caller = 'test_runner' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "sensitive_op")
            self.assertEqual(row[2], 1)

    def test_filesystem_write_requires_admin(self):
        skill = DummyWriteSkill()
        self.assertFalse(skill.can_execute(SkillContext(caller="guest", is_admin=False)))
        self.assertTrue(skill.can_execute(SkillContext(caller="local", is_admin=True)))

    # -------------------------------------------------------------
    # SUITE 2: WEEKLY AUTOMATED BACKUP & DPAPI ENCRYPTION (NO. 1)
    # -------------------------------------------------------------
    def test_dpapi_encrypt_decrypt_roundtrip(self):
        original = b"TEST_SECRET_KEY=abcdef1234567890;DISCORD_TOKEN=xyz987"
        encrypted = protect_data(original, "Test DPAPI")
        self.assertNotEqual(original, encrypted)
        self.assertGreater(len(encrypted), 100)

        decrypted = unprotect_data(encrypted)
        self.assertEqual(original, decrypted)

    def test_backup_archive_generation_and_manifest(self):
        test_backup_dir = os.path.join(ROOT_DIR, "berisi backup file", "test_weekly_tmp")
        os.makedirs(test_backup_dir, exist_ok=True)
        backup_skill = BackupSkill(backup_dir=test_backup_dir, interval_days=7, max_keep=3)

        ctx = SkillContext(caller="test", is_admin=True)
        res = backup_skill.execute(ctx, force=True)
        self.assertTrue(res.success)
        archive_path = res.data.get("archive_path")
        self.assertTrue(os.path.exists(archive_path))

        # Verifikasi isi zip
        with zipfile.ZipFile(archive_path, "r") as zf:
            files_in_zip = zf.namelist()
            self.assertIn("manifest.sha256.json", files_in_zip)
            if os.path.exists(os.path.join(ROOT_DIR, ".env")):
                self.assertIn("env.dpapi.bin", files_in_zip)
                enc_data = zf.read("env.dpapi.bin")
                dec_data = unprotect_data(enc_data)
                self.assertIn(b"PORT=", dec_data)

            # Verifikasi manifest JSON
            manifest_content = json.loads(zf.read("manifest.sha256.json").decode("utf-8"))
            self.assertGreater(len(manifest_content), 10)

        # Bersihkan folder test
        try:
            for f in os.listdir(test_backup_dir):
                os.remove(os.path.join(test_backup_dir, f))
            os.rmdir(test_backup_dir)
        except Exception:
            pass

    def test_backup_retention_rotation(self):
        test_backup_dir = os.path.join(ROOT_DIR, "berisi backup file", "test_weekly_rot")
        os.makedirs(test_backup_dir, exist_ok=True)
        backup_skill = BackupSkill(backup_dir=test_backup_dir, interval_days=7, max_keep=2)

        # Buat 4 dummy file zip
        for i in range(4):
            dummy_path = os.path.join(test_backup_dir, f"mooie_backup_20261031_{i:02d}0000.zip")
            with open(dummy_path, "wb") as f:
                f.write(b"dummy zip data")
            time.sleep(0.05)

        backup_skill._clean_old_backups()
        remaining = [f for f in os.listdir(test_backup_dir) if f.endswith(".zip")]
        self.assertEqual(len(remaining), 2)

        # Bersihkan
        for f in remaining:
            os.remove(os.path.join(test_backup_dir, f))
        os.rmdir(test_backup_dir)

    def test_backup_includes_database_dumps(self):
        from modules.db import CHAT_DB_PATH

        work_dir = tempfile.mkdtemp(prefix="mooie_backup_db_", dir=os.path.join(ROOT_DIR, "berisi backup file"))
        source_dir = os.path.join(work_dir, "project")
        backup_dir = os.path.join(work_dir, "out")
        os.makedirs(source_dir, exist_ok=True)
        with open(os.path.join(source_dir, "sample.py"), "w", encoding="utf-8") as f:
            f.write("print('hello')\n")

        backup_skill = BackupSkill(
            base_dir=source_dir,
            backup_dir=backup_dir,
            interval_days=7,
            max_keep=2,
            db_paths=[CHAT_DB_PATH],
        )
        res = backup_skill.execute(SkillContext(caller="test", is_admin=True), force=True)
        self.assertTrue(res.success, res.error)

        with zipfile.ZipFile(res.data["archive_path"], "r") as zf:
            names = zf.namelist()
            self.assertIn("data_dumps/chat.db.sql", names)
            dump = zf.read("data_dumps/chat.db.sql").decode("utf-8", errors="replace")
            self.assertIn("CREATE TABLE", dump.upper())
            manifest = json.loads(zf.read("manifest.sha256.json").decode("utf-8"))
            self.assertIn("data_dumps/chat.db.sql", manifest)

        shutil.rmtree(work_dir, ignore_errors=True)

    # -------------------------------------------------------------
    # SUITE 3: BROWSER AUTOMATION & PRIVACY GUARD & KILLSWITCH (NO. 5)
    # -------------------------------------------------------------
    def test_browser_forbidden_domains(self):
        blocked_urls = [
            "https://m.klikbca.com/banking",
            "https://ib.bankmandiri.co.id/retail",
            "https://accounts.google.com/signin",
            "https://www.binance.com/id/login",
            "https://myaccount.google.com/security",
            "https://paypal.com/signin",
        ]
        for url in blocked_urls:
            forbidden, reason = is_domain_forbidden(url)
            self.assertTrue(forbidden, f"Harusnya diblokir: {url}")
            self.assertGreater(len(reason), 5)

        allowed_urls = [
            "https://en.wikipedia.org/wiki/Artificial_intelligence",
            "https://html.duckduckgo.com/html/?q=genshin+impact",
            "https://github.com/trending",
        ]
        for url in allowed_urls:
            forbidden, _ = is_domain_forbidden(url)
            self.assertFalse(forbidden, f"Harusnya diizinkan: {url}")

    def test_browser_url_scheme_and_private_host_blocked(self):
        blocked_urls = [
            "file:///C:/Windows/win.ini",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "ftp://example.com/file",
            "http://127.0.0.1:8000/api/skills/list",
            "http://localhost:8000/",
            "http://192.168.1.10/",
            "http://10.0.0.5/",
            "http://169.254.1.1/",
            "http://router.local/",
            "http://intranet.internal/",
        ]
        for url in blocked_urls:
            forbidden, reason = is_domain_forbidden(url)
            self.assertTrue(forbidden, f"Harusnya diblokir: {url}")
            self.assertGreater(len(reason), 5)

        allowed_urls = [
            "https://www.google.com",
            "https://github.com/trending",
            "http://example.com/path?q=1",
        ]
        for url in allowed_urls:
            forbidden, reason = is_domain_forbidden(url)
            self.assertFalse(forbidden, f"Harusnya diizinkan: {url} ({reason})")

    def test_browser_password_input_rejection(self):
        safe, reason = is_safe_input_selector("input#password", "password")
        self.assertFalse(safe)
        self.assertIn("bidang rahasia/sensitif", reason)

        safe2, _ = is_safe_input_selector("input.creditcard-cvv", "text")
        self.assertFalse(safe2)

        safe_text, _ = is_safe_input_selector("input#search", "text")
        self.assertTrue(safe_text)

    def test_browser_pii_redaction(self):
        sample_text = (
            "Kirim email ke mooi.developer@gmail.com atau telepon ke 081234567890. "
            "Nomor KTP 3201234567890123 dan CC 4532-1234-5678-9012."
        )
        redacted = redact_pii(sample_text)
        self.assertNotIn("mooi.developer@gmail.com", redacted)
        self.assertNotIn("081234567890", redacted)
        self.assertNotIn("3201234567890123", redacted)
        self.assertIn("[REDACTED_EMAIL]", redacted)
        self.assertIn("[REDACTED_PHONE]", redacted)
        self.assertIn("[REDACTED_CREDIT_CARD]", redacted)

    def test_browser_pii_nik_labeled_redaction(self):
        redacted = redact_pii("NIK: 3201234567890123")
        self.assertEqual(redacted, "NIK: [REDACTED_NIK]")
        self.assertNotIn("[REDACTED_CREDIT_CARD]", redacted)

        redacted_cc = redact_pii("CC: 4532-1234-5678-9012")
        self.assertIn("[REDACTED_CREDIT_CARD]", redacted_cc)

        secret = "api_key=abcdefghijklmnop1234"
        redacted_secret = redact_pii(secret)
        self.assertNotIn("abcdefghijklmnop1234", redacted_secret)
        self.assertIn("[REDACTED_SECRET]", redacted_secret)

    def test_web_open_intent_detection_and_privacy(self):
        from modules.automation import detect_web_open_request, open_url_in_default_browser

        self.assertEqual(detect_web_open_request("buka website google"), "https://www.google.com")
        self.assertEqual(detect_web_open_request("buka situs github.com"), "https://github.com")
        self.assertEqual(detect_web_open_request("open https://example.com"), "https://example.com")
        self.assertIsNone(detect_web_open_request("buka google cari resep"))
        self.assertIsNone(detect_web_open_request("buka vscode"))
        self.assertIsNone(detect_web_open_request("buka cmd"))
        self.assertIsNone(detect_web_open_request("buka website"))

        # URL lokal/privat harus ditolak sebelum browser diluncurkan.
        result = open_url_in_default_browser("http://127.0.0.1:8000/api/skills/list")
        self.assertIn("tidak bisa membuka", result)

    def test_browser_killswitch_trigger_and_reset(self):
        ks = BrowserKillSwitch(hotkey="ctrl+alt+shift+f12")  # gunakan dummy hotkey agar tidak bentrok
        callback_called = []
        ks.register_callback(lambda: callback_called.append(True))

        self.assertFalse(ks.is_aborted)
        ks.trigger_abort()
        self.assertTrue(ks.is_aborted)
        self.assertEqual(len(callback_called), 1)

        ks.reset()
        self.assertFalse(ks.is_aborted)

    # -------------------------------------------------------------
    # SUITE 4: VOICE FULL-DUPLEX & PREFETCHING PIPELINE (NO. 7)
    # -------------------------------------------------------------
    def test_voice_speech_item_preparation_and_cleaner(self):
        from game_watcher.game_watcher import prepare_speech_item

        raw = "[motion: playful] [happy] Wah, seru banget bermain game ini! [pause]"
        item = prepare_speech_item(raw)
        self.assertIsNotNone(item)
        self.assertEqual(item["motion_tag"], "playful")
        self.assertEqual(item["expression"], "happy")
        self.assertNotIn("hehe", item["clean_display_text"].lower())

        # Pastikan kata hehe disensor jika ada
        raw_hehe = "[motion: playful] Hehe, asyik sekali! [pause]"
        item_hehe = prepare_speech_item(raw_hehe)
        self.assertIsNotNone(item_hehe)
        self.assertNotIn("hehe", item_hehe["clean_display_text"].lower())
        self.assertNotIn("hehe", item_hehe["voice_clean"].lower())

        # Tolak konfirmasi robotik
        robot_chunk = "Baiklah ✨"
        item_robot = prepare_speech_item(robot_chunk)
        self.assertIsNone(item_robot)

    def test_voice_full_duplex_prefetch_pipeline_streaming(self):
        import game_watcher.game_watcher as gw

        test_sentences = [
            "[motion: talk] Selamat siang semuanya.",
            "[motion: playful] Hari ini cuacanya cerah sekali.",
            "[motion: excited] Ayo kita mulai petualangan baru!",
        ]

        # Mock synthesize_fish_audio dan play_speech_item agar cepat & tidak memanggil API eksternal
        synth_mock = MagicMock(return_value=b"fake_mp3_audio_data" * 20)
        play_mock = MagicMock(return_value={"success": True, "est_duration": 1.0})

        with patch.object(gw, "synthesize_fish_audio", synth_mock), \
             patch.object(gw, "play_speech_item", play_mock):

            played_any, chunks = gw.play_sentence_stream(test_sentences)
            self.assertTrue(played_any)
            self.assertEqual(len(chunks), 3)
            # Pastikan fungsi sintesis terpanggil untuk setiap kalimat
            self.assertEqual(synth_mock.call_count, 3)

    def test_voice_prefetch_skips_invalid_middle_chunk(self):
        import game_watcher.game_watcher as gw

        sentences = [
            "[motion: talk] Kalimat pertama tetap diputar.",
            "Baiklah ✨",
            "[motion: excited] Kalimat ketiga juga harus diputar.",
        ]
        played = []

        def fake_play(item):
            played.append(item["clean_display_text"])
            return {"success": True, "est_duration": 1.0}

        with patch.object(gw, "synthesize_fish_audio", return_value=b"fake_mp3" * 20), \
             patch.object(gw, "play_speech_item", side_effect=fake_play):
            played_any, chunks = gw.play_sentence_stream(sentences)

        self.assertTrue(played_any)
        self.assertEqual(len(played), 2)
        self.assertIn("Kalimat pertama tetap diputar.", played[0])
        self.assertIn("Kalimat ketiga juga harus diputar.", played[1])
        # Chunk robotik tetap tercatat untuk ditampilkan, tetapi tidak disuarakan.
        self.assertEqual(len(chunks), 3)

    def test_voice_prefetch_continues_after_synthesis_failure(self):
        import game_watcher.game_watcher as gw

        sentences = [
            "[motion: talk] Kalimat pertama aman.",
            "[motion: talk] Kalimat kedua gagal disintesis.",
            "[motion: talk] Kalimat ketiga tetap harus berbunyi.",
        ]
        played = []

        def fake_play(item):
            played.append(item["clean_display_text"])
            return {"success": True, "est_duration": 1.0}

        # Sintesis kalimat kedua mengembalikan audio kosong (gagal), bukan exception.
        synth_results = [b"fake_mp3" * 20, b"", b"fake_mp3" * 20]
        with patch.object(gw, "synthesize_fish_audio", side_effect=synth_results), \
             patch.object(gw, "play_speech_item", side_effect=fake_play):
            played_any, _ = gw.play_sentence_stream(sentences)

        self.assertTrue(played_any)
        self.assertEqual(len(played), 2)
        self.assertIn("Kalimat pertama aman.", played[0])
        self.assertIn("Kalimat ketiga tetap harus berbunyi.", played[1])

    def test_voice_first_synthesis_failure_still_plays_next(self):
        import game_watcher.game_watcher as gw

        sentences = [
            "[motion: talk] Kalimat pertama gagal disintesis.",
            "[motion: talk] Kalimat kedua harus tetap berbunyi.",
            "[motion: talk] Kalimat ketiga juga berbunyi.",
        ]
        played = []

        def fake_play(item):
            played.append(item["clean_display_text"])
            return {"success": True, "est_duration": 1.0}

        synth_results = [b"", b"fake_mp3" * 20, b"fake_mp3" * 20]
        with patch.object(gw, "synthesize_fish_audio", side_effect=synth_results), \
             patch.object(gw, "play_speech_item", side_effect=fake_play):
            played_any, _ = gw.play_sentence_stream(sentences)

        self.assertTrue(played_any)
        self.assertEqual(len(played), 2)
        self.assertIn("Kalimat kedua harus tetap berbunyi.", played[0])
        self.assertIn("Kalimat ketiga juga berbunyi.", played[1])

    def test_voice_full_duplex_bargein_aborts_streaming(self):
        import game_watcher.game_watcher as gw

        test_sentences = [
            "[motion: talk] Kalimat pertama sedang dibaca panjang lebar.",
            "[motion: explain] Kalimat kedua seharusnya tidak pernah selesai karena dipotong.",
        ]

        # Simulasikan barge-in tercetus di tengah streaming
        def simulate_play_with_bargein(item):
            gw.barge_in_triggered = True
            return {"success": False}

        with patch.object(gw, "synthesize_fish_audio", return_value=b"fake_mp3" * 20), \
             patch.object(gw, "play_speech_item", side_effect=simulate_play_with_bargein):

            gw.barge_in_triggered = False
            played_any, chunks = gw.play_sentence_stream(test_sentences)
            # Setelah kalimat 1 memicu barge-in, loop harus langsung berhenti
            self.assertFalse(played_any)
            gw.barge_in_triggered = False


if __name__ == "__main__":
    unittest.main()
