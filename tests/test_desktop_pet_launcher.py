"""Unit tests untuk Desktop Pet Launcher (Tauri v2 default + Electron fallback)."""

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP_PET_DIR = os.path.join(REPO_ROOT, "desktop_pet")
if DESKTOP_PET_DIR not in sys.path:
    sys.path.insert(0, DESKTOP_PET_DIR)

import desktop_pet  # noqa: E402


class TestDesktopPetLauncher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pet_dir = os.path.join(self.tmp.name, "desktop_pet")
        self.tauri_exe = os.path.join(self.pet_dir, "src-tauri", "target", "release", "mooie-desktop-pet.exe")
        self.electron_exe = os.path.join(self.pet_dir, "node_modules", "electron", "dist", "electron.exe")
        os.makedirs(self.pet_dir, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _touch(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"MZ")

    def test_default_prefers_tauri_over_electron(self):
        self._touch(self.tauri_exe)
        self._touch(self.electron_exe)
        key, name, cmd, cwd = desktop_pet.resolve_runtime(self.pet_dir, [])
        self.assertEqual(key, "tauri")
        self.assertIn("TAURI", name)
        self.assertEqual(cmd, [self.tauri_exe])
        self.assertEqual(cwd, self.pet_dir)

    def test_falls_back_to_electron_when_tauri_absent(self):
        self._touch(self.electron_exe)
        key, _, cmd, _ = desktop_pet.resolve_runtime(self.pet_dir, [])
        self.assertEqual(key, "electron")
        self.assertEqual(cmd, [self.electron_exe, self.pet_dir])

    def test_explicit_flags_override_default(self):
        self._touch(self.tauri_exe)
        self._touch(self.electron_exe)
        self.assertEqual(desktop_pet.resolve_runtime(self.pet_dir, ["--electron"])[0], "electron")
        self.assertEqual(desktop_pet.resolve_runtime(self.pet_dir, ["--tauri"])[0], "tauri")

    def test_force_missing_tauri_raises(self):
        with self.assertRaises(FileNotFoundError):
            desktop_pet.resolve_runtime(self.pet_dir, ["--tauri"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
