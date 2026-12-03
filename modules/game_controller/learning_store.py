"""Learning Store (SQLite FTS5 + Hybrid Search + Confidence Decay) untuk Layer 2 Self-Learning RAG.

Menyimpan pengalaman kausalitas otonom (`table_learned_rules`) dan ensiklopedia game (`table_game_knowledge`).
Fase 2 upgrades:
1. Hybrid Retrieval Offline (FTS5 BM25 + TF-IDF word/char n-gram cosine + sinonim Indo<->EN + RRF)
   sehingga query lintas bahasa seperti 'pecahin perisai air' cocok dengan 'shield_hydro'.
2. Metadata & Feedback Loop (`table_rule_meta`): penalti skor saat aksi gagal / `goal_rejected`,
   penguatan saat sukses, peluruhan skor berkala (`apply_confidence_decay`), dan auto-prune aturan usang.
"""

import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from modules.hybrid_search import (
    FTS5_RESERVED,
    build_expanded_fts_query,
    hybrid_rank,
)

logger = logging.getLogger("LearningStore")

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")
DB_PATH = os.path.join(DB_DIR, "game_knowledge.db")


class LearningStore:
    """Manajer memori persisten Hybrid (SQLite FTS5 + TF-IDF Cosine + Confidence Decay) (<5 ms)."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    @contextmanager
    def _db_session(self):
        """Context manager yang memastikan koneksi SQLite selalu di-commit dan ditutup (anti-lock leak)."""
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        """Inisialisasi tabel FTS5 + tabel metadata peluruhan kepercayaan tanpa auto-seeding."""
        with self._db_session() as conn:
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS table_learned_rules USING fts5(
                    ui_or_world_context,
                    causal_rule,
                    confidence_score
                );
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS table_game_knowledge USING fts5(
                    topic,
                    content
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS table_rule_meta (
                    rule_rowid INTEGER PRIMARY KEY,
                    success_count INTEGER NOT NULL DEFAULT 1,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    last_used_at REAL NOT NULL,
                    last_decayed_at REAL NOT NULL
                );
            """)

    def save_learned_rule(
        self,
        ui_or_world_context: str,
        causal_rule: str,
        confidence_score: float = 0.85,
    ) -> Optional[int]:
        """Menyimpan kausalitas aksi baru dengan deduplikasi dan pelacakan metadata."""
        ctx_clean = (ui_or_world_context or "").strip()
        rule_clean = (causal_rule or "").strip()
        if not ctx_clean or not rule_clean:
            return None

        now_ts = time.time()
        conf_clamped = max(0.05, min(0.99, float(confidence_score)))

        try:
            with self._db_session() as conn:
                cur = conn.execute(
                    "SELECT rowid, confidence_score FROM table_learned_rules WHERE ui_or_world_context = ? AND causal_rule = ? LIMIT 1",
                    (ctx_clean, rule_clean),
                )
                existing = cur.fetchone()
                if existing:
                    rid = int(existing["rowid"])
                    old_conf = float(existing["confidence_score"] or 0.85)
                    new_conf = min(0.99, max(old_conf, conf_clamped) + 0.01)
                    conn.execute(
                        "UPDATE table_learned_rules SET confidence_score = ? WHERE rowid = ?",
                        (f"{new_conf:.2f}", rid),
                    )
                    conn.execute(
                        """
                        INSERT INTO table_rule_meta (rule_rowid, success_count, failure_count, created_at, last_used_at, last_decayed_at)
                        VALUES (?, 1, 0, ?, ?, ?)
                        ON CONFLICT(rule_rowid) DO UPDATE SET
                            success_count = success_count + 1,
                            last_used_at = excluded.last_used_at
                        """,
                        (rid, now_ts, now_ts, now_ts),
                    )
                    return rid

                ins = conn.execute(
                    "INSERT INTO table_learned_rules (ui_or_world_context, causal_rule, confidence_score) VALUES (?, ?, ?)",
                    (ctx_clean, rule_clean, f"{conf_clamped:.2f}"),
                )
                rid = int(ins.lastrowid)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO table_rule_meta
                        (rule_rowid, success_count, failure_count, created_at, last_used_at, last_decayed_at)
                    VALUES (?, 1, 0, ?, ?, ?)
                    """,
                    (rid, now_ts, now_ts, now_ts),
                )
            logger.info("[LearningStore] Berhasil menyimpan aturan baru: %s", rule_clean)
            return rid
        except Exception as e:
            logger.error("[LearningStore] Gagal menyimpan aturan: %s", e)
            return None

    def record_rule_outcome(
        self,
        rule_id: Optional[int] = None,
        ui_or_world_context: str = "",
        causal_rule: str = "",
        *,
        success: bool = True,
        reward: float = 0.04,
        penalty: float = 0.15,
        prune_threshold: float = 0.30,
    ) -> Optional[Dict[str, Any]]:
        """Memperbarui confidence_score aturan berdasarkan hasil eksekusi nyata (sukses/gagal/goal_rejected).

        Jika penalti menurunkan skor di bawah `prune_threshold`, aturan otomatis dibuang (pruned)
        agar aturan usang/keliru tidak terus-terusan meracuni saran VLA.
        """
        now_ts = time.time()
        try:
            with self._db_session() as conn:
                row = None
                if rule_id is not None:
                    row = conn.execute(
                        "SELECT rowid, ui_or_world_context, causal_rule, confidence_score FROM table_learned_rules WHERE rowid = ?",
                        (int(rule_id),),
                    ).fetchone()
                elif ui_or_world_context and causal_rule:
                    row = conn.execute(
                        "SELECT rowid, ui_or_world_context, causal_rule, confidence_score FROM table_learned_rules WHERE ui_or_world_context = ? AND causal_rule = ? LIMIT 1",
                        (ui_or_world_context.strip(), causal_rule.strip()),
                    ).fetchone()
                elif ui_or_world_context:
                    row = conn.execute(
                        "SELECT rowid, ui_or_world_context, causal_rule, confidence_score FROM table_learned_rules WHERE ui_or_world_context = ? ORDER BY rowid DESC LIMIT 1",
                        (ui_or_world_context.strip(),),
                    ).fetchone()

                if not row:
                    return None

                rid = int(row["rowid"])
                old_conf = float(row["confidence_score"] or 0.80)
                if success:
                    new_conf = min(0.99, old_conf + abs(float(reward)))
                else:
                    new_conf = max(0.0, old_conf - abs(float(penalty)))

                meta = conn.execute(
                    "SELECT success_count, failure_count, created_at FROM table_rule_meta WHERE rule_rowid = ?",
                    (rid,),
                ).fetchone()
                succ_cnt = int(meta["success_count"]) if meta else 1
                fail_cnt = int(meta["failure_count"]) if meta else 0
                created_at = float(meta["created_at"]) if meta else now_ts

                if success:
                    succ_cnt += 1
                else:
                    fail_cnt += 1

                if not success and new_conf < prune_threshold:
                    conn.execute("DELETE FROM table_learned_rules WHERE rowid = ?", (rid,))
                    conn.execute("DELETE FROM table_rule_meta WHERE rule_rowid = ?", (rid,))
                    logger.info(
                        "[LearningStore] Aturan #%d dibuang (confidence=%.2f < %.2f): %s",
                        rid, new_conf, prune_threshold, row["causal_rule"],
                    )
                    return {
                        "id": rid,
                        "pruned": True,
                        "confidence": round(new_conf, 2),
                        "success_count": succ_cnt,
                        "failure_count": fail_cnt,
                    }

                conn.execute(
                    "UPDATE table_learned_rules SET confidence_score = ? WHERE rowid = ?",
                    (f"{new_conf:.2f}", rid),
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO table_rule_meta
                        (rule_rowid, success_count, failure_count, created_at, last_used_at, last_decayed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (rid, succ_cnt, fail_cnt, created_at, now_ts, now_ts),
                )
                return {
                    "id": rid,
                    "pruned": False,
                    "confidence": round(new_conf, 2),
                    "success_count": succ_cnt,
                    "failure_count": fail_cnt,
                }
        except Exception as e:
            logger.error("[LearningStore] Gagal memperbarui outcome aturan: %s", e)
            return None

    def penalize_rule(
        self,
        rule_id: Optional[int] = None,
        ui_or_world_context: str = "",
        causal_rule: str = "",
        penalty: float = 0.15,
        prune_threshold: float = 0.30,
    ) -> Optional[Dict[str, Any]]:
        """Shorthand untuk menurunkan confidence_score aturan yang gagal/ditolak gatekeeper."""
        return self.record_rule_outcome(
            rule_id=rule_id,
            ui_or_world_context=ui_or_world_context,
            causal_rule=causal_rule,
            success=False,
            penalty=penalty,
            prune_threshold=prune_threshold,
        )

    def apply_confidence_decay(
        self,
        half_life_days: float = 30.0,
        prune_threshold: float = 0.30,
        now_ts: Optional[float] = None,
    ) -> Dict[str, int]:
        """Meluruhkan confidence_score aturan yang lama tidak dipakai secara eksponensial (time decay).

        Aturan yang tidak terpakai > 1 hari diluruhkan dengan rumus: `conf * 0.5^(idle_days / half_life_days)`.
        Aturan yang jatuh di bawah `prune_threshold` otomatis dibersihkan.
        """
        now = float(now_ts) if now_ts is not None else time.time()
        half_life = max(1.0, float(half_life_days))
        stats = {"decayed": 0, "pruned": 0}

        try:
            with self._db_session() as conn:
                rows = conn.execute(
                    """
                    SELECT r.rowid, r.confidence_score,
                           m.last_used_at, m.last_decayed_at, m.success_count, m.failure_count, m.created_at
                    FROM table_learned_rules r
                    LEFT JOIN table_rule_meta m ON m.rule_rowid = r.rowid
                    """
                ).fetchall()
                for row in rows:
                    rid = int(row["rowid"])
                    conf = float(row["confidence_score"] or 0.80)
                    last_used = float(row["last_used_at"]) if row["last_used_at"] is not None else now
                    last_decayed = float(row["last_decayed_at"]) if row["last_decayed_at"] is not None else last_used

                    # Pastikan aturan legacy yang belum punya metadata tercatat rapi
                    if row["last_used_at"] is None:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO table_rule_meta
                                (rule_rowid, success_count, failure_count, created_at, last_used_at, last_decayed_at)
                            VALUES (?, 1, 0, ?, ?, ?)
                            """,
                            (rid, now, now, now),
                        )
                        continue

                    ref_ts = max(last_used, last_decayed)
                    idle_days = (now - ref_ts) / 86400.0
                    if idle_days < 1.0:
                        continue

                    decayed_conf = conf * (0.5 ** (idle_days / half_life))
                    if decayed_conf < prune_threshold:
                        conn.execute("DELETE FROM table_learned_rules WHERE rowid = ?", (rid,))
                        conn.execute("DELETE FROM table_rule_meta WHERE rule_rowid = ?", (rid,))
                        stats["pruned"] += 1
                    else:
                        conn.execute(
                            "UPDATE table_learned_rules SET confidence_score = ? WHERE rowid = ?",
                            (f"{decayed_conf:.2f}", rid),
                        )
                        conn.execute(
                            "UPDATE table_rule_meta SET last_decayed_at = ? WHERE rule_rowid = ?",
                            (now, rid),
                        )
                        stats["decayed"] += 1
        except Exception as e:
            logger.error("[LearningStore] Gagal menerapkan confidence decay: %s", e)

        return stats

    def save_knowledge(self, topic: str, content: str):
        """Menyimpan atau memperbarui pengetahuan game ke dalam database FTS5 tanpa duplikat."""
        t_clean, c_clean = (topic or "").strip(), (content or "").strip()
        if not t_clean or not c_clean:
            return
        try:
            with self._db_session() as conn:
                conn.execute("DELETE FROM table_game_knowledge WHERE topic = ?", (t_clean,))
                conn.execute(
                    "INSERT INTO table_game_knowledge (topic, content) VALUES (?, ?)",
                    (t_clean, c_clean),
                )
            logger.info("[LearningStore] Berhasil menyimpan pengetahuan baru: topic='%s'", t_clean)
        except Exception as e:
            logger.error("[LearningStore] Gagal menyimpan pengetahuan: %s", e)

    def get_knowledge(self, topic: str) -> Optional[Dict[str, Any]]:
        """Mengambil satu entri pengetahuan berdasarkan topik persis (tanpa pencarian FTS)."""
        t_clean = (topic or "").strip()
        if not t_clean:
            return None
        try:
            with self._db_session() as conn:
                row = conn.execute(
                    "SELECT topic, content FROM table_game_knowledge WHERE topic = ? LIMIT 1",
                    (t_clean,),
                ).fetchone()
        except Exception as e:
            logger.error("[LearningStore] Gagal mengambil pengetahuan: %s", e)
            return None
        if not row:
            return None
        return {"topic": row["topic"], "content": row["content"]}

    @staticmethod
    def _build_safe_fts_query(query: str) -> str:
        """Membentuk ekspresi pencarian FTS5 yang aman dan diperkaya sinonim lintas bahasa (Indo<->EN)."""
        expanded = build_expanded_fts_query(query, prefix_match=True, max_terms=16)
        if expanded:
            return expanded
        if not query or not query.strip():
            return ""
        safe_chars = "".join(c if c.isalnum() or c.isspace() else " " for c in query.lower()).strip()
        tokens = []
        for t in safe_chars.split():
            if len(t) > 2 and t not in FTS5_RESERVED and t not in tokens:
                tokens.append(f'"{t}"')
        return " OR ".join(tokens[:12])

    def retrieve_rules(self, query: str, limit: int = 4, min_confidence: float = 0.30) -> List[Dict[str, Any]]:
        """Mencari aturan kausalitas relevan menggunakan Hybrid Search (FTS5 + TF-IDF Cosine + Confidence)."""
        if not query or not query.strip():
            return []

        fts_expression = self._build_safe_fts_query(query)
        fts_ranks: Dict[int, int] = {}
        candidates_by_id: Dict[int, Dict[str, Any]] = {}
        extra_weights: Dict[int, float] = {}

        try:
            with self._db_session() as conn:
                if fts_expression:
                    try:
                        cursor = conn.execute(
                            "SELECT rowid, ui_or_world_context, causal_rule, confidence_score FROM table_learned_rules WHERE table_learned_rules MATCH ? ORDER BY rank LIMIT ?",
                            (fts_expression, max(limit * 4, 24)),
                        )
                        for rank_pos, row in enumerate(cursor.fetchall(), start=1):
                            rid = int(row["rowid"])
                            conf = float(row["confidence_score"] or 0.8)
                            if conf < min_confidence:
                                continue
                            fts_ranks[rid] = rank_pos
                            candidates_by_id[rid] = {
                                "id": rid,
                                "context": row["ui_or_world_context"],
                                "rule": row["causal_rule"],
                                "confidence": conf,
                                "_search_text": f"{row['ui_or_world_context']} {row['causal_rule']}",
                            }
                            extra_weights[rid] = max(0.2, conf)
                    except Exception as e:
                        logger.debug("[LearningStore] FTS5 query error (%s): %s", fts_expression, e)

                # Tarik aturan untuk rerank TF-IDF char/word cosine (mengatasi typo & beda bahasa)
                all_rows = conn.execute(
                    "SELECT rowid, ui_or_world_context, causal_rule, confidence_score FROM table_learned_rules LIMIT 400"
                ).fetchall()
                for row in all_rows:
                    rid = int(row["rowid"])
                    conf = float(row["confidence_score"] or 0.8)
                    if conf < min_confidence:
                        continue
                    if rid not in candidates_by_id:
                        candidates_by_id[rid] = {
                            "id": rid,
                            "context": row["ui_or_world_context"],
                            "rule": row["causal_rule"],
                            "confidence": conf,
                            "_search_text": f"{row['ui_or_world_context']} {row['causal_rule']}",
                        }
                        extra_weights[rid] = max(0.2, conf)
        except Exception as e:
            logger.debug("[LearningStore] Hybrid retrieve_rules error: %s", e)
            return []

        if not candidates_by_id:
            return []

        ranked = hybrid_rank(
            query,
            list(candidates_by_id.values()),
            id_key="id",
            text_key="_search_text",
            fts_ranks=fts_ranks,
            extra_weights=extra_weights,
            limit=limit,
            min_vector_score=0.09,
        )
        return [
            {
                "id": item["id"],
                "context": item["context"],
                "rule": item["rule"],
                "confidence": item["confidence"],
            }
            for item in ranked
        ]

    def retrieve_knowledge(self, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        """Mencari fakta ensiklopedia game melalui Hybrid Search (FTS5 + Sinonim Indo<->EN + TF-IDF Cosine)."""
        if not query or not query.strip():
            return []

        fts_expression = self._build_safe_fts_query(query)
        fts_ranks: Dict[int, int] = {}
        candidates_by_id: Dict[int, Dict[str, Any]] = {}

        try:
            with self._db_session() as conn:
                if fts_expression:
                    try:
                        cursor = conn.execute(
                            "SELECT rowid, topic, content FROM table_game_knowledge WHERE table_game_knowledge MATCH ? ORDER BY rank LIMIT ?",
                            (fts_expression, max(limit * 4, 20)),
                        )
                        for rank_pos, row in enumerate(cursor.fetchall(), start=1):
                            rid = int(row["rowid"])
                            fts_ranks[rid] = rank_pos
                            candidates_by_id[rid] = {
                                "id": rid,
                                "topic": row["topic"],
                                "content": row["content"],
                                "_search_text": f"{row['topic']} {row['content']}",
                            }
                    except Exception as e:
                        logger.debug("[LearningStore] Knowledge FTS5 error: %s", e)

                all_rows = conn.execute(
                    "SELECT rowid, topic, content FROM table_game_knowledge LIMIT 400"
                ).fetchall()
                for row in all_rows:
                    rid = int(row["rowid"])
                    if rid not in candidates_by_id:
                        candidates_by_id[rid] = {
                            "id": rid,
                            "topic": row["topic"],
                            "content": row["content"],
                            "_search_text": f"{row['topic']} {row['content']}",
                        }
        except Exception as e:
            logger.debug("[LearningStore] Hybrid retrieve_knowledge error: %s", e)
            return []

        if not candidates_by_id:
            return []

        ranked = hybrid_rank(
            query,
            list(candidates_by_id.values()),
            id_key="id",
            text_key="_search_text",
            fts_ranks=fts_ranks,
            limit=limit,
            min_vector_score=0.09,
        )
        return [{"topic": item["topic"], "content": item["content"]} for item in ranked]
