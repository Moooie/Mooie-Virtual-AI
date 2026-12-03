"""Tes konsolidasi memori jangka panjang: cache + jurnal, idempoten, tidak menghapus data."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from modules import memory as mem


class TestMemoryConsolidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_path = os.path.join(self.tmp.name, "memory_cache.json")
        self.archive_path = os.path.join(self.tmp.name, "memory_cache_archive.jsonl")
        self._orig = (mem.MEMORY_CACHE_FILE, mem.MEMORY_ARCHIVE_FILE)
        mem.MEMORY_CACHE_FILE = self.cache_path
        mem.MEMORY_ARCHIVE_FILE = self.archive_path

    def tearDown(self):
        mem.MEMORY_CACHE_FILE, mem.MEMORY_ARCHIVE_FILE = self._orig
        self.tmp.cleanup()

    def _seed(self, files=40, facts=3):
        payload = {
            "files": [
                {"name": f"file{i}.txt", "category": "dokumen", "summary": f"isi {i}",
                 "timestamp": f"2026-01-{i % 28 + 1:02d} 10:00:00"}
                for i in range(files)
            ],
            "facts": [
                {"key": f"f{i}", "date": f"2026-02-{i + 1:02d}", "summary": f"fakta lama {i}"}
                for i in range(facts)
            ],
        }
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)

    def _archive(self):
        if not os.path.exists(self.archive_path):
            return []
        return [json.loads(line) for line in pathlib.Path(self.archive_path).read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_consolidation_bounds_size_and_keeps_data(self):
        self._seed()
        journal = [{"entry_date": "2026-03-01", "summary": "Belajar shading blender",
                    "topics": "blender", "mood": "cheerful"}]
        with patch.object(mem, "get_journal_entries", return_value=journal):
            result = mem.consolidate_memory(keep_files=30, keep_facts=200)

        self.assertEqual(len(result["files"]), 30)
        self.assertIn("blender", " ".join(f.get("summary", "") for f in result["facts"]))

        archived = self._archive()
        self.assertEqual(len(archived), 10, "10 berkas tergeser harus masuk arsip")
        self.assertTrue(all(a.get("key") for a in archived))

        with open(self.cache_path, encoding="utf-8") as f:
            on_disk = json.load(f)
        self.assertEqual(len(on_disk["files"]), 30)

    def test_consolidation_is_idempotent(self):
        self._seed(files=10, facts=2)
        journal = [{"entry_date": "2026-03-02", "summary": "Ngobrol soal genshin",
                    "topics": "genshin", "mood": "happy"}]
        with patch.object(mem, "get_journal_entries", return_value=journal):
            first = mem.consolidate_memory(keep_files=5)
            second = mem.consolidate_memory(keep_files=5)

        self.assertEqual(first["facts"], second["facts"])
        self.assertEqual(self._archive(), self._archive())
        self.assertEqual(len(self._archive()), 5)

        journal_facts = [f for f in second["facts"] if f.get("source") == "journal"]
        self.assertEqual(len(journal_facts), 1)

    def test_requested_entries_still_findable_after_consolidation(self):
        self._seed(files=35, facts=0)
        with patch.object(mem, "get_journal_entries", return_value=[]):
            mem.consolidate_memory(keep_files=30)
        names = {a["name"] for a in self._archive()}
        self.assertEqual(len(names), 5)
        self.assertTrue(all(n.endswith(".txt") for n in names))

    def test_recall_facts_by_keyword(self):
        self._seed(files=0, facts=0)
        journal = [
            {"entry_date": "2026-03-01", "summary": "Belajar shading blender dasar",
             "topics": "blender", "mood": "cheerful"},
            {"entry_date": "2026-03-02", "summary": "Membahas strategi genshin abyss",
             "topics": "genshin", "mood": "happy"},
        ]
        with patch.object(mem, "get_journal_entries", return_value=journal):
            mem.consolidate_memory()

        hits = mem.recall_facts("gimana strategi genshin?")
        self.assertEqual(len(hits), 1)
        self.assertIn("genshin", hits[0]["summary"])

    def test_cache_returns_facts_when_files_db_empty(self):
        self._seed(files=0, facts=2)
        with patch.object(mem, "get_recent_files_memory", return_value=[]):
            loaded = mem.load_memory_cache()
        self.assertEqual(len(loaded["facts"]), 2)

    def test_throttled_consolidation_runs_once_per_interval(self):
        self._seed(files=10, facts=0)
        orig = mem._last_consolidate_time
        mem._last_consolidate_time = 0.0
        try:
            with patch.object(mem, "get_journal_entries", return_value=[]):
                first = mem.maybe_consolidate_memory(min_interval=3600)
                second = mem.maybe_consolidate_memory(min_interval=3600)
        finally:
            mem._last_consolidate_time = orig
        self.assertIsNotNone(first)
        self.assertIsNone(second)


if __name__ == "__main__":
    unittest.main()