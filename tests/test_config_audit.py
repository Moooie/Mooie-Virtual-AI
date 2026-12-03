"""Audit config: setiap variabel `getenv` di modules/config.py harus benar-benar dipakai.

Flag mati tidak berbahaya saat runtime, tapi menyesatkan: `.env` terlihat aktif
padahal tidak berpengaruh. Tes ini gagal jika ada kunci yang hanya dideklarasikan.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "modules" / "config.py"

# Kunci yang sah walau tidak muncul di file lain:
# - NINEROUTER_BASE_URL dipakai di dalam config.py sendiri untuk membuat klien.
# - GAMEWATCHER_REALTIME_SPEAK diteruskan lewat alias REALTIME_SPEAK.
ALLOWLIST = {"NINEROUTER_BASE_URL", "GAMEWATCHER_REALTIME_SPEAK"}


def _config_keys() -> set:
    text = CONFIG.read_text(encoding="utf-8")
    return set(re.findall(r"getenv\(\s*[\"']([A-Z0-9_]+)[\"']", text))


def _used_keys() -> str:
    parts = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).parts
        if ".venv" in rel or "node_modules" in rel or "backup" in str(path):
            continue
        if path == CONFIG or path.name.startswith("test_"):
            continue
        parts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


class TestConfigAudit(unittest.TestCase):
    def test_every_config_key_is_used(self):
        body = _used_keys()
        unused = sorted(
            key
            for key in _config_keys()
            if key not in ALLOWLIST and not re.search(r"\b" + key + r"\b", body)
        )
        self.assertEqual(unused, [], f"Kunci config tidak terpakai: {unused}")

    def test_no_known_dead_flags(self):
        keys = _config_keys()
        self.assertNotIn("TTS_PROVIDER", keys)
        self.assertNotIn("BROWSER_LLM_MODE", keys)


if __name__ == "__main__":
    unittest.main()
