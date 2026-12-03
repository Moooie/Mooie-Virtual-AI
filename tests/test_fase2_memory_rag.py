"""Unit Test Suite untuk Fase 2 — Upgrade Memori, RAG Hybrid (Opsi A), & Kesadaran.

Menguji:
1. Tabel permanen `long_term_facts` + FTS5 + deduplikasi & penguatan (reinforcement).
2. Pre-Retention Batch Distiller (LLM JSON + fallback heuristik offline) menyelamatkan fakta
   penting sebelum `cleanup_old_database_data` menghapus pesan >7 hari (terisolasi dari Discord).
3. Background Semantic Micro-Extractor (LLM JSON + filter pesan singkat + fallback heuristik):
   - Polaritas preferensi (`positive` vs `negative` — suka vs kurang suka).
   - Deteksi & resolusi `unresolved_tensions` secara akurat (ANTI false-resolve hanya karena kata 'gimana').
   - Isolasi ketat: pesan Discord tidak pernah masuk memori PC.
4. Hybrid Search Offline (Opsi A: FTS5 + Sinonim Indo<->Inggris + TF-IDF word/char cosine + RRF):
   - `LearningStore.retrieve_knowledge`: query 'pecahin perisai air' cocok dengan 'shield_hydro'.
   - `LearningStore.retrieve_rules`: typo ringan & imbuhan Indonesia tetap ditemukan.
   - `db.search_files_fts`: query 'gambar kucing' cocok dengan berkas 'cat_photo.png'.
   - `memory.recall_facts`: juga mencari fakta yang sudah tergeser ke `memory_cache_archive.jsonl`.
5. `LearningStore` Confidence Decay, penalti `goal_rejected`, dan auto-prune aturan di bawah ambang.
"""

import gc
import json
import os
import sqlite3
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from modules import db as db_mod
from modules import memory as mem_mod
from modules.hybrid_search import expand_query_terms, hybrid_rank, tfidf_cosine_scores
from modules.game_controller.learning_store import LearningStore
from modules.game_controller.cognitive_agent import CognitiveAutonomousAgent


def _fake_llm_client(json_payload):
    """Membuat mock OpenAI-compatible client yang mengembalikan JSON string."""
    content = json.dumps(json_payload, ensure_ascii=False)
    choice = SimpleNamespace(message=SimpleNamespace(content=content))
    resp = SimpleNamespace(choices=[choice])
    client = MagicMock()
    client.chat.completions.create.return_value = resp
    return client


class TestFase2MemoryAndHybridRAG(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.orig_chat_db = db_mod.CHAT_DB_PATH
        self.orig_files_db = db_mod.FILES_DB_PATH
        self.orig_cache = mem_mod.MEMORY_CACHE_FILE
        self.orig_archive = mem_mod.MEMORY_ARCHIVE_FILE

        db_mod.CHAT_DB_PATH = os.path.join(self.tmp.name, "chat.db")
        db_mod.FILES_DB_PATH = os.path.join(self.tmp.name, "files.db")
        mem_mod.MEMORY_CACHE_FILE = os.path.join(self.tmp.name, "memory_cache.json")
        mem_mod.MEMORY_ARCHIVE_FILE = os.path.join(self.tmp.name, "memory_cache_archive.jsonl")
        db_mod.init_databases()

        self.store = LearningStore(db_path=os.path.join(self.tmp.name, "game_knowledge.db"))

    def tearDown(self):
        db_mod.CHAT_DB_PATH = self.orig_chat_db
        db_mod.FILES_DB_PATH = self.orig_files_db
        mem_mod.MEMORY_CACHE_FILE = self.orig_cache
        mem_mod.MEMORY_ARCHIVE_FILE = self.orig_archive
        gc.collect()
        self.tmp.cleanup()

    # ---------------------------------------------------------
    # 1. LONG-TERM FACTS & PRE-RETENTION DISTILLER (ANTI-AMNESIA)
    # ---------------------------------------------------------
    def test_01_long_term_facts_dedup_reinforce_and_hybrid_search(self):
        f1 = db_mod.save_long_term_fact(
            "Pengguna sedang mengembangkan proyek aplikasi desktop Mooie memakai Rust Tauri.",
            category="proyek",
            polarity="positive",
            importance=0.80,
            source="distiller",
        )
        self.assertIsNotNone(f1)
        self.assertEqual(f1["mention_count"], 1)

        # Simpan fakta identik -> harus memperkuat, bukan membuat duplikat
        f2 = db_mod.save_long_term_fact(
            "Pengguna sedang mengembangkan proyek aplikasi desktop Mooie memakai Rust Tauri.",
            category="proyek",
            polarity="positive",
            importance=0.80,
            source="distiller",
        )
        self.assertEqual(f1["id"], f2["id"])
        self.assertEqual(f2["mention_count"], 2)
        self.assertGreater(f2["importance"], 0.80)

        # Pencarian lintas bahasa & typo ringan ('project aplikasi mooie tauri')
        hits = db_mod.search_long_term_facts("project desktop mooie", limit=3)
        self.assertTrue(len(hits) >= 1)
        self.assertIn("Tauri", hits[0]["fact_text"])

        # Hapus fakta -> hilang dari DB & FTS5
        self.assertTrue(db_mod.delete_long_term_fact(f1["id"]))
        self.assertEqual(db_mod.search_long_term_facts("Tauri", limit=3), [])

    def test_02_pre_retention_distiller_saves_facts_before_7day_delete(self):
        # Tanam pesan berumur 10 hari (1 pesan PC penting + 1 pesan Discord yang harus diisolasi)
        db_mod.save_chat_message("web_default", "user", "Aku nggak suka film horor, lebih suka kopi pahit pas ngoding proyek Mooie", platform="web")
        db_mod.save_chat_message("discord_999", "user", "Aku suka main catur rahasia di server publik", platform="discord")

        with db_mod.get_chat_db() as con:
            con.execute("UPDATE messages SET created_at = datetime('now', '-10 days')")
            con.commit()

        fake_client = _fake_llm_client({
            "facts": [
                {
                    "fact": "Pengguna tidak suka film horor dan suka kopi pahit saat ngoding proyek Mooie",
                    "category": "preferensi",
                    "polarity": "negative",
                    "importance": 0.85,
                }
            ],
            "journal_summary": "Minggu lalu membahas kebiasaan ngoding ditemani kopi pahit.",
        })

        stats = db_mod.cleanup_old_database_data(
            days=7,
            distill_before_delete=True,
            distiller_fn=lambda msgs: mem_mod.distill_messages_to_long_term_facts(
                msgs, use_llm=True, llm_client=fake_client, model="test-model"
            ),
        )

        # Pesan lama terhapus, namun faktanya selamat di long_term_facts!
        self.assertEqual(stats["messages"], 2)
        self.assertEqual(stats["distilled_facts"], 1)
        self.assertEqual(db_mod.get_chat_history("web_default", limit=10), [])

        facts = db_mod.get_long_term_facts(limit=10)
        self.assertEqual(len(facts), 1)
        self.assertIn("horor", facts[0]["fact_text"])

        # Verifikasi payload yang dikirim ke distiller TIDAK berisi pesan Discord
        sent_user_prompt = fake_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
        self.assertNotIn("catur rahasia", sent_user_prompt)

    def test_03_pre_retention_distiller_offline_heuristic_fallback(self):
        msgs = [
            {"session_id": "web_default", "platform": "web", "role": "user", "content": "Aku nggak suka durian sama sekali deh"},
            {"session_id": "web_default", "platform": "web", "role": "user", "content": "Ingetin aku besok mau kumpul tugas skripsi jam 9"},
            {"session_id": "discord_123", "platform": "discord", "role": "user", "content": "Aku lagi garap proyek rahasia discord"},
        ]
        # Simulasikan LLM gagal/offline -> harus otomatis jatuh ke heuristik offline
        broken_client = MagicMock()
        broken_client.chat.completions.create.side_effect = RuntimeError("9router offline")

        saved = mem_mod.distill_messages_to_long_term_facts(msgs, use_llm=True, llm_client=broken_client, model="x")
        self.assertGreaterEqual(saved, 2)
        facts = db_mod.get_long_term_facts(limit=10)
        joined = " | ".join(f["fact_text"].lower() for f in facts)
        self.assertIn("durian", joined)
        self.assertIn("skripsi", joined)
        self.assertNotIn("discord", joined)

    # ---------------------------------------------------------
    # 2. BACKGROUND SEMANTIC MICRO-EXTRACTOR & TENSION ACCURACY
    # ---------------------------------------------------------
    def test_04_micro_extractor_filter_and_llm_polarity(self):
        # Pesan singkat/basa-basi tidak memanggil LLM
        self.assertFalse(mem_mod.should_run_micro_extractor("oke"))
        self.assertFalse(mem_mod.should_run_micro_extractor("halo mooie"))
        self.assertFalse(mem_mod.should_run_micro_extractor("/reset"))
        self.assertTrue(mem_mod.should_run_micro_extractor("Hari ini aku stres banget kerjaan numpuk dan gagal gacha"))

        # Tambah 1 pending tension
        tid = db_mod.add_unresolved_tension(
            topic="Gagal gacha banner Furina",
            feeling="caring",
            thought="Pengguna sedih karena kalah 50/50.",
            session_id="web_default",
        )

        fake_client = _fake_llm_client({
            "facts": [
                {
                    "fact": "Pengguna sangat suka kopi Americano dingin tanpa gula",
                    "category": "preferensi",
                    "polarity": "positive",
                    "importance": 0.85,
                },
                {
                    "fact": "Pengguna tidak suka makanan pedas level tinggi",
                    "category": "preferensi",
                    "polarity": "negative",
                    "importance": 0.80,
                },
            ],
            "preferences": [
                {"category": "makanan", "item": "Americano Dingin", "sentiment": "positive", "opinion": "Minuman favorit saat kerja"},
                {"category": "makanan", "item": "Makanan Pedas", "sentiment": "negative", "opinion": "Kurang kuat makan pedas"},
            ],
            "tension": None,
            "resolved_tension_ids": [tid],
        })

        res = mem_mod.run_post_chat_extraction(
            user_text="Aku suka banget kopi Americano dingin tapi nggak kuat makanan pedas. Soal gacha Furina kemarin udah ikhlas kok.",
            ai_reply="Syukurlah kamu udah ikhlas soal gacha Furina kemarin~",
            session_id="web_default",
            platform="web",
            use_llm=True,
            llm_client=fake_client,
            model="test-model",
        )
        self.assertEqual(res["mode"], "llm")
        self.assertEqual(res["facts"], 2)
        self.assertEqual(res["preferences"], 2)
        self.assertEqual(res["tensions_resolved"], 1)

        # Verifikasi polaritas di long_term_facts & system prompt
        injected = mem_mod.build_system_prompt_with_memory(
            "Base prompt", user_query="kopi americano atau makanan pedas?", platform="web"
        )
        self.assertIn("Ingatan Jangka Panjang Permanen", injected)
        self.assertIn("[suka]", injected)
        self.assertIn("[kurang suka]", injected)

        # Discord harus tetap 100% terisolasi (tidak bocorkan long_term_facts & tidak ekstrak)
        discord_prompt = mem_mod.build_system_prompt_with_memory(
            "Base prompt", user_query="kopi americano", platform="discord", session_id="discord_42"
        )
        self.assertNotIn("Ingatan Jangka Panjang Permanen", discord_prompt)
        discord_res = mem_mod.run_post_chat_extraction(
            user_text="Aku stres banget dan nggak suka kopi pahit nih hari ini",
            ai_reply="Sabar ya!",
            session_id="discord_42",
            platform="discord",
            use_llm=True,
            llm_client=fake_client,
        )
        self.assertEqual(discord_res["mode"], "skipped")

    def test_05_tension_not_falsely_resolved_by_word_gimana(self):
        tid = db_mod.add_unresolved_tension(
            topic="Stres deadline laporan skripsi",
            feeling="worried",
            thought="Pengguna tertekan menghadapi deadline laporan skripsi.",
            session_id="web_default",
        )
        # Balasan Mooie mengandung kata 'gimana' pada topik lain -> TIDAK BOLEH menutup tension skripsi!
        res_unrelated = mem_mod.run_heuristic_post_chat_extraction(
            user_text="Hari ini cuaca cerah",
            ai_reply="Iya cerah banget! Gimana makan siangmu tadi enak nggak?",
            session_id="web_default",
            platform="web",
        )
        self.assertEqual(res_unrelated["tensions_resolved"], 0)
        pending_still = db_mod.get_pending_tensions(session_id="web_default", limit=5)
        self.assertTrue(any(t["id"] == tid for t in pending_still))

        # Balasan Mooie yang benar-benar membahas deadline laporan skripsi -> BARU boleh resolved!
        res_addressed = mem_mod.run_heuristic_post_chat_extraction(
            user_text="Iya nih baru beres revisi",
            ai_reply="Syukurlah kalau deadline laporan skripsi kamu sudah mulai beres!",
            session_id="web_default",
            platform="web",
        )
        self.assertEqual(res_addressed["tensions_resolved"], 1)
        self.assertEqual(db_mod.get_pending_tensions(session_id="web_default", limit=5), [])

    # ---------------------------------------------------------
    # 3. HYBRID SEARCH (OPSI A) & LEARNING STORE CONFIDENCE DECAY
    # ---------------------------------------------------------
    def test_06_hybrid_search_bilingual_and_typos_in_learning_store(self):
        self.store.save_knowledge("shield_hydro", "Perisai Hydro efektif dipecahkan oleh Dendro.")
        self.store.save_knowledge("boss_pyro", "Gunakan elemen Hydro untuk memadamkan tameng api.")
        self.store.save_learned_rule(
            ui_or_world_context="overworld shiny_ore",
            causal_rule="Menyerang ore batu mineral dengan Claymore menghancurkannya dalam 3 pukulan.",
            confidence_score=0.92,
        )

        # Query lintas bahasa murni Indonesia ('pecahin perisai air') -> harus menemukan 'shield_hydro'!
        hits_kn = self.store.retrieve_knowledge("pecahin perisai air", limit=2)
        self.assertTrue(len(hits_kn) >= 1)
        self.assertEqual(hits_kn[0]["topic"], "shield_hydro")

        # Query lintas bahasa + typo ringan ('hancurin batu minral') -> harus menemukan aturan Claymore!
        hits_rule = self.store.retrieve_rules("hancurin batu minral", limit=2)
        self.assertTrue(len(hits_rule) >= 1)
        self.assertIn("Claymore", hits_rule[0]["rule"])

    def test_07_hybrid_search_files_cross_lingual_and_archived_facts(self):
        # Simpan berkas dengan nama Inggris -> cari dengan query Bahasa Indonesia ('gambar kucing')
        with db_mod.get_files_db() as con:
            cur = con.execute(
                """
                INSERT INTO files (sha256, filename, stored_path, folder_category, file_type, extension, mime_type, size_bytes)
                VALUES ('abc123', 'cat_photo.png', '/tmp/cat_photo.png', 'images', 'image', '.png', 'image/png', 1024)
                """
            )
            fid = cur.lastrowid
            con.execute(
                "INSERT INTO file_contents (file_id, extracted_text, summary, char_count) VALUES (?, ?, ?, ?)",
                (fid, "Cute orange cat sleeping on desk", "Picture of an orange cat", 32),
            )
            con.commit()

        file_hits = db_mod.search_files_fts("gambar kucing tidur", limit=3)
        self.assertTrue(len(file_hits) >= 1)
        self.assertEqual(file_hits[0]["filename"], "cat_photo.png")

        # recall_facts harus juga bisa menemukan fakta yang sudah tergeser ke memory_cache_archive.jsonl
        with open(mem_mod.MEMORY_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"files": [], "facts": [{"key": "active:1", "date": "2026-11-28", "summary": "Membahas cuaca cerah"}]}, f)
        with open(mem_mod.MEMORY_ARCHIVE_FILE, "w", encoding="utf-8") as f:
            f.write(json.dumps({"key": "arch:1", "source": "journal", "date": "2026-10-01", "summary": "Belajar chord piano akustik lagu anime"}) + "\n")

        recalled = mem_mod.recall_facts("lagu piano anime", limit=2)
        self.assertTrue(len(recalled) >= 1)
        self.assertIn("piano", recalled[0]["summary"].lower())

    def test_08_learning_store_confidence_penalty_decay_and_prune(self):
        rid = self.store.save_learned_rule(
            ui_or_world_context="domain_menu",
            causal_rule="Klik pojok kanan atas untuk masuk domain.",
            confidence_score=0.55,
        )
        self.assertIsNotNone(rid)

        # Penalti pertama: 0.55 - 0.15 = 0.40 (masih bertahan)
        out1 = self.store.penalize_rule(rule_id=rid, penalty=0.15, prune_threshold=0.30)
        self.assertFalse(out1["pruned"])
        self.assertAlmostEqual(out1["confidence"], 0.40, places=2)
        self.assertEqual(out1["failure_count"], 1)

        # Penalti kedua: 0.40 - 0.15 = 0.25 (< 0.30) -> OTOMATIS DIBUANG (pruned)!
        out2 = self.store.penalize_rule(rule_id=rid, penalty=0.15, prune_threshold=0.30)
        self.assertTrue(out2["pruned"])
        self.assertEqual(self.store.retrieve_rules("domain pojok kanan", limit=3), [])

        # Uji exponential time decay: aturan lama (60 hari tak terpakai) meluruh & dibuang jika < threshold
        rid_old = self.store.save_learned_rule(
            ui_or_world_context="event_lama",
            causal_rule="Klik banner event 2025 untuk klaim hadiah.",
            confidence_score=0.60,
        )
        future_ts = time.time() + 45 * 86400  # 45 hari berlalu (half_life=30 -> 0.60 * 0.5^1.5 = ~0.21 < 0.30)
        decay_stats = self.store.apply_confidence_decay(half_life_days=30.0, prune_threshold=0.30, now_ts=future_ts)
        self.assertEqual(decay_stats["pruned"], 1)
        self.assertEqual(self.store.retrieve_rules("banner event klaim", limit=3), [])

    def test_09_cognitive_agent_penalizes_hint_on_goal_rejected(self):
        rid = self.store.save_learned_rule(
            ui_or_world_context="teleport mondstadt",
            causal_rule="Klik langsung tengah layar untuk teleport.",
            confidence_score=0.70,
        )
        agent = CognitiveAutonomousAgent(
            controller=MagicMock(),
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.learning_store = self.store
        agent.debug_viewer = MagicMock()
        with patch.object(agent, "_autonomous_worker", return_value=None):
            agent.set_goal("teleport mondstadt")
        try:
            self.assertTrue(len(agent._goal_hints) >= 1)

            # Simulasikan penalti langsung saat gatekeeper menolak goal_reached
            agent._feedback_goal_hints(success=False, penalty=0.15)
            rules_after = self.store.retrieve_rules("teleport mondstadt", limit=2)
            self.assertTrue(len(rules_after) >= 1)
            self.assertAlmostEqual(rules_after[0]["confidence"], 0.55, places=2)
            self.assertEqual(rules_after[0]["id"], rid)
        finally:
            agent.cancel_goal(silent=True)


if __name__ == "__main__":
    unittest.main()
