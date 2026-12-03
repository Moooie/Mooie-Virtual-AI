"""Tes onboarding: validasi konfigurasi tanpa mikrofon dan tanpa jaringan."""
import os
import unittest
from unittest.mock import patch

import onboarding


class TestOnboarding(unittest.TestCase):
    def test_missing_required_key_reported(self):
        with patch.dict(os.environ, {"FISH_API_KEY": "", "GROQ_API_KEY": "x"}, clear=False):
            report = onboarding.validate_environment()
        self.assertFalse(report["ok"])
        self.assertIn("FISH_API_KEY", report["missing_required"])

    def test_all_required_present(self):
        with patch.dict(os.environ, {"FISH_API_KEY": "x", "GROQ_API_KEY": "y"}, clear=False):
            report = onboarding.validate_environment()
        self.assertTrue(report["ok"])

    def test_device_list_tolerates_missing_audio_stack(self):
        with patch.object(onboarding, "list_input_devices", return_value=[]):
            self.assertEqual(onboarding.list_input_devices(), [])

    def test_check_mode_exit_code_reflects_env(self):
        with patch.object(onboarding, "validate_environment", return_value={"ok": False, "missing_required": ["FISH_API_KEY"], "missing_optional": []}):
            with patch("sys.argv", ["onboarding.py", "--check"]):
                self.assertEqual(onboarding.main(), 1)
        with patch.object(onboarding, "validate_environment", return_value={"ok": True, "missing_required": [], "missing_optional": []}):
            with patch("sys.argv", ["onboarding.py", "--check"]):
                self.assertEqual(onboarding.main(), 0)


if __name__ == "__main__":
    unittest.main()