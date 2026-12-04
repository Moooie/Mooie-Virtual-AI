"""Sistem memori & cache persisten Mooie.

Terintegrasi dengan SQLite files.db:
- Membaca riwayat berkas dari tabel files & file_contents.
- Mendukung pencarian FTS5 (Full-Text Search) untuk menyuntikkan konteks berkas yang relevan.
- Tetap menyinkronkan memory_cache.json untuk kompatibilitas.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from modules.db import (
    clear_files_database,
    get_files_db,
    get_recent_files_memory,
    save_file_content,
    search_files_fts,
    search_chat_messages,
    get_affection,
    get_top_preferences,
    record_dynamic_preference,
    get_pending_tensions,
    resolve_tension,
    add_unresolved_tension,
    save_subconscious_thought,
    get_historical_chat_records,
    get_journal_entries,
    add_journal_entry,
    save_long_term_fact,
    get_long_term_facts,
    search_long_term_facts,
)
from modules.hybrid_search import (
    extract_keywords,
    hybrid_rank,
    normalize_text,
)

# Worker tunggal daemon agar Background Micro-Extractor tidak menambah latensi chat/TTS
# dan tidak membanjiri 9router saat chat berlangsung cepat.
_micro_extractor_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mooie-mem")

try:
    from modules.config import ALLOW_USER_NAME_MENTION, USER_NAME
except ImportError:
    ALLOW_USER_NAME_MENTION = False
    USER_NAME = ""

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_CACHE_FILE = os.path.join(BASE_DIR, "memory_cache.json")
# Arsip hanya ditambah, tidak pernah ditimpa: data lama tetap bisa dicari.
MEMORY_ARCHIVE_FILE = os.path.join(BASE_DIR, "memory_cache_archive.jsonl")

# Batas ukuran cache aktif; sisanya pindah ke arsip.
MEMORY_KEEP_FILES = 30
MEMORY_KEEP_FACTS = 200
JOURNAL_LOOKBACK_DAYS = 30

# Allowlist eksplisit platform privat milik pengguna utama PC (fail-closed untuk platform publik)
_PRIVATE_PLATFORMS = {"web", "desktop", "game_watcher"}


def _is_private_platform(platform: Optional[str]) -> bool:
    return str(platform or "").strip().lower() in _PRIVATE_PLATFORMS


def _read_cache_file() -> dict:
    """Membaca memory_cache.json mentah (tanpa menyentuh database)."""
    if os.path.exists(MEMORY_CACHE_FILE):
        try:
            with open(MEMORY_CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("files", [])
                data.setdefault("facts", [])
                return data
        except Exception as e:
            print(f"Error membaca memory_cache.json: {e}")
    return {"files": [], "facts": []}


def load_memory_cache() -> dict:
    """Memuat cache ingatan berkas (dari database SQLite files.db, fallback ke json)."""
    try:
        db_files = get_recent_files_memory(limit=30)
        if db_files:
            cached = _read_cache_file()
            return {"files": db_files, "facts": cached.get("facts", [])}
    except Exception as e:
        print(f"Error memuat memori dari files.db: {e}")

    # Fallback ke memory_cache.json jika ada
    return _read_cache_file()


# Pelacak waktu pengingat istirahat/tidur terakhir (Cooldown 3 jam agar tidak spam)
_last_sleep_reminder_time: float = 0.0


def save_memory_cache(cache_data: dict):
    """Menyimpan ingatan ke memory_cache.json secara atomik."""
    try:
        tmp_path = MEMORY_CACHE_FILE + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, MEMORY_CACHE_FILE)
    except Exception as e:
        print(f"Error menyimpan memory_cache.json: {e}")


def _archive_keys() -> set:
    """Kunci yang sudah ada di arsip, agar konsolidasi idempoten."""
    keys = set()
    if not os.path.exists(MEMORY_ARCHIVE_FILE):
        return keys
    try:
        with open(MEMORY_ARCHIVE_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    keys.add(json.loads(line).get("key", ""))
                except Exception:
                    continue
    except Exception:
        pass
    return keys


def _append_archive(items: List[Dict[str, Any]]) -> int:
    """Menambahkan entri yang tergeser ke arsip JSONL. Tidak menghapus apa pun."""
    existing = _archive_keys()
    pending = [item for item in items if item.get("key") and item["key"] not in existing]
    if not pending:
        return 0
    try:
        with open(MEMORY_ARCHIVE_FILE, "a", encoding="utf-8") as f:
            for item in pending:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"Error menulis arsip memori: {e}")
        return 0
    return len(pending)


def _journal_facts(days: int = JOURNAL_LOOKBACK_DAYS) -> List[Dict[str, Any]]:
    """Ringkasan jurnal harian sebagai fakta yang bisa dicari kembali."""
    start = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    end = time.strftime("%Y-%m-%d")
    try:
        entries = get_journal_entries(start, end)
    except Exception as e:
        print(f"Error membaca jurnal untuk konsolidasi: {e}")
        return []
    facts = []
    for entry in entries:
        summary = re.sub(r"\s+", " ", entry.get("summary") or "").strip()[:200]
        if not summary:
            continue
        date = entry.get("entry_date") or ""
        facts.append(
            {
                "key": f"journal:{date}:{summary[:40]}",
                "source": "journal",
                "date": date,
                "topics": entry.get("topics") or "",
                "mood": entry.get("mood") or "",
                "summary": summary,
            }
        )
    return facts


def consolidate_memory(
    keep_files: int = MEMORY_KEEP_FILES,
    keep_facts: int = MEMORY_KEEP_FACTS,
) -> dict:
    """Menggabungkan cache berkas + jurnal menjadi ringkasan kecil.

    Idempoten: entri yang sudah ada tidak digandakan, dan yang tergeser dari cache
    aktif dipindahkan ke `memory_cache_archive.jsonl` (tidak pernah dihapus).
    """
    cache = _read_cache_file()

    file_items = []
    for item in cache.get("files", []):
        if not isinstance(item, dict):
            continue
        name = item.get("name") or ""
        stamp = item.get("timestamp") or ""
        file_items.append({**item, "key": item.get("key") or f"file:{name}:{stamp}"})

    merged = {}
    for fact in cache.get("facts", []):
        if not isinstance(fact, dict):
            continue
        key = fact.get("key") or f"fact:{abs(hash(fact.get('summary', ''))) & 0xFFFFFFFF}"
        merged[key] = {**fact, "key": key}
    for fact in _journal_facts():
        merged.setdefault(fact["key"], fact)

    facts = sorted(merged.values(), key=lambda f: f.get("date", ""))
    file_items.sort(key=lambda f: f.get("timestamp", ""))

    archived = _append_archive(file_items[:-keep_files] if keep_files > 0 else file_items)
    archived += _append_archive(facts[:-keep_facts] if keep_facts > 0 else facts)

    consolidated = {
        "files": file_items[-keep_files:] if keep_files > 0 else [],
        "facts": facts[-keep_facts:] if keep_facts > 0 else [],
    }
    save_memory_cache(consolidated)
    print(
        f"[Memory] Konsolidasi: {len(consolidated['files'])} berkas, "
        f"{len(consolidated['facts'])} fakta, {archived} entri baru diarsipkan."
    )
    return consolidated


_last_consolidate_time: float = 0.0


def maybe_consolidate_memory(min_interval: float = 3600.0) -> Optional[dict]:
    """Konsolidasi paling sering sekali per `min_interval` detik. Aman dipanggil sering."""
    global _last_consolidate_time
    now = time.time()
    if now - _last_consolidate_time < min_interval:
        return None
    _last_consolidate_time = now
    try:
        return consolidate_memory()
    except Exception as e:
        print(f"Error konsolidasi memori: {e}")
        return None


def _read_archived_facts() -> List[Dict[str, Any]]:
    """Membaca fakta yang sebelumnya tergeser ke `memory_cache_archive.jsonl` agar tetap bisa dicari."""
    if not os.path.exists(MEMORY_ARCHIVE_FILE):
        return []
    archived_facts: List[Dict[str, Any]] = []
    try:
        with open(MEMORY_ARCHIVE_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                if not isinstance(entry, dict):
                    continue
                # Bedakan fakta/jurnal dari entri berkas (berkas punya `name` dan bukan `source == 'journal'`)
                if entry.get("summary") and (entry.get("source") == "journal" or "name" not in entry):
                    archived_facts.append(entry)
    except Exception:
        return []
    return archived_facts


def recall_facts(query: str, limit: int = 3) -> List[Dict[str, Any]]:
    """Pencarian fakta Hybrid (TF-IDF word+char cosine + sinonim lintas bahasa) pada cache aktif DAN arsip."""
    if not query or len(query.strip()) < 3:
        return []

    # Gabungkan fakta dari cache aktif + arsip JSONL (deduplikasi per key)
    by_key: Dict[str, Dict[str, Any]] = {}
    for fact in _read_cache_file().get("facts", []):
        if isinstance(fact, dict) and fact.get("summary"):
            k = str(fact.get("key") or fact.get("summary")[:60])
            by_key[k] = fact
    for fact in _read_archived_facts():
        k = str(fact.get("key") or fact.get("summary")[:60])
        by_key.setdefault(k, fact)

    if not by_key:
        return []

    candidates = []
    for k, fact in by_key.items():
        haystack = f"{fact.get('summary', '')} {fact.get('topics', '')}".strip()
        candidates.append({
            **fact,
            "_fact_id": k,
            "_search_text": haystack,
        })

    ranked = hybrid_rank(
        query,
        candidates,
        id_key="_fact_id",
        text_key="_search_text",
        limit=max(limit * 2, 6),
        min_vector_score=0.10,
    )
    # Pertahankan pengurutan stabil (skor hybrid utama, lalu tanggal terbaru sebagai tie-breaker)
    ranked.sort(
        key=lambda f: (round(float(f.get("hybrid_score", 0.0)), 4), str(f.get("date", ""))),
        reverse=True,
    )
    cleaned = []
    for item in ranked[:limit]:
        out = {k: v for k, v in item.items() if k not in ("_fact_id", "_search_text", "hybrid_score", "vector_score")}
        cleaned.append(out)
    return cleaned


def build_system_prompt_with_memory(
    base_prompt: str,
    user_query: str = "",
    platform: str = "web",
    session_id: Optional[str] = None,
) -> str:
    """Membangun system prompt dinamis lengkap dengan ingatan berkas, foto, dan topik chat sebelumnya.
    Jika ada user_query yang cocok via FTS5 atau pencarian pesan chat, informasi relevan
    akan disuntikkan secara presisi (Smart Recall / RAG).

    ISOLASI KEPRIBADIAN & MEMORI:
    - Platform PC (Web / Desktop Pet / GameWatcher): Terhubung intim dengan Pengguna Utama PC,
      memiliki tingkat kedekatan (Affection Level), ingatan berkas lokal, memori topik progresif,
      dan unek-unek batin (Curhat Balik).
    - Platform Discord: Menjadi rekan co-host/sahabat ngobrol ramah di server/Voice Channel,
      TIDAK mencampurkan memori pribadi, unek-unek curhat balik, atau tingkat kedekatan intim
      milik Pengguna Utama PC ke publik Discord.
    """
    global _last_sleep_reminder_time
    prompt = base_prompt.strip()

    # 0. Konteks waktu nyata & tingkat kedekatan (Affection & Daily Routine Engine)
    now = time.localtime()
    hour = now.tm_hour
    current_ts = time.time()
    sleep_reminder_cooldown = 10800.0  # Cooldown 3 jam

    if 5 <= hour < 11:
        waktu, sapaan = "pagi", "sapaan ceria pagi hari"
    elif 11 <= hour < 15:
        waktu, sapaan = "siang", "nada santai siang hari"
    elif 15 <= hour < 18:
        waktu, sapaan = "sore", "nada hangat sore hari"
    elif 18 <= hour < 23:
        waktu, sapaan = "malam", "nada santai dan lebih tenang malam hari"
    else:
        waktu = "larut malam"
        if (current_ts - _last_sleep_reminder_time) > sleep_reminder_cooldown:
            _last_sleep_reminder_time = current_ts
            sapaan = (
                "nada santai dan hangat larut malam. "
                "Kamu boleh menyelipkan celetukan manis mengingatkan istirahat CUKUP SATU KALI ini saja (jangan diulang-ulang lagi)."
            )
        else:
            sapaan = (
                "nada santai, hangat, dan tenang larut malam. "
                "PENTING: Pengguna sudah kamu ingatkan sebelumnya. DILARANG KERAS mengulang-ulang menyebut jam atau menyuruh tidur/istirahat lagi! "
                "Fokuslah sepenuhnya menemani obrolannya atau mengomentari apa yang sedang dia kerjakan di layar."
            )

    hari_map = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    nama_hari = hari_map[now.tm_wday]
    tanggal = time.strftime("%d %B %Y")

    is_private = _is_private_platform(platform)
    platform_norm = str(platform or "").strip().lower()

    if platform_norm == "discord":
        # Konteks Komunitas Discord (Menjaga Privasi & Batasan Kepribadian PC)
        prompt += (
            f"\n\n--- Konteks Platform Discord (Server / Voice Channel) ---\n"
            f"- Waktu sekarang: {nama_hari}, {tanggal}, pukul {time.strftime('%H:%M')} ({waktu}).\n"
            f"- Peranmu di Discord: Rekan co-host dan sahabat komunitas Discord yang ramah, seru, ceria, dan cerdas.\n"
            f"- JAGA PRIVASI PENGGUNA UTAMA: Kamu TIDAK BOLEH membocorkan data pribadi, file privat, memori rahasia, atau curhat balik milik pengguna utama PC kepada anggota Discord!\n"
            f"- Berbicaralah santai maksimal 1-3 kalimat yang mengalir alami dan relevan dengan chat/topik obrolan server.\n"
            f"- DILARANG spam jam/istirahat dan DILARANG respon robotik seperti 'Baik ✨'.\n"
        )
    elif not is_private:
        # Konteks Platform Publik (misal YouTube Live Chat) — Terisolasi Penuh dari Data Pribadi PC
        prompt += (
            f"\n\n--- Konteks Platform Publik ({platform_norm or 'public'}) ---\n"
            f"- Waktu sekarang: {nama_hari}, {tanggal}, pukul {time.strftime('%H:%M')} ({waktu}).\n"
            f"- Peranmu: Rekan co-host livestream / obrolan publik yang ramah, ceria, dan santai.\n"
            f"- JAGA PRIVASI PENGGUNA UTAMA: Kamu TIDAK BOLEH membocorkan nama asli, data pribadi, file privat, riwayat obrolan pribadi, jurnal, atau curhat balik milik pengguna utama PC kepada penonton publik!\n"
            f"- DILARANG spam jam/istirahat dan DILARANG respon robotik seperti 'Baik ✨'.\n"
        )
    else:
        # Konteks Intim Pengguna Utama PC (Web, Desktop Pet, GameWatcher)
        aff = {"affection_level": 1, "days_together": 0, "interaction_count": 0}
        try:
            aff = get_affection()
        except Exception:
            pass

        prompt += (
            f"\n\n--- Konteks Waktu & Kedekatan (Selalu Aktif) ---\n"
            f"- Waktu sekarang: {nama_hari}, {tanggal}, pukul {time.strftime('%H:%M')} ({waktu}).\n"
            f"- Suasana: {sapaan}.\n"
            f"- ATURAN ANTI-SPAM WAKTU & TIDUR: JANGAN terus-menerus menyebutkan jam/pukul dan JANGAN berulang-ulang menyuruh tidur/istirahat di setiap kalimat! "
            f"Sebutkan jam atau tidur HANYA jika pengguna yang menanyakannya lebih dulu atau saat celetukan sekali diizinkan.\n"
            f"- Tingkat kedekatanmu dengan pengguna: Level {aff.get('affection_level', 1)} dari 5 "
            f"(sudah {aff.get('days_together', 0)} hari berteman, {aff.get('interaction_count', 0)} interaksi). "
            f"Semakin tinggi level, semakin hangat, akrab, dan terbuka caramu bicara.\n"
        )
        if ALLOW_USER_NAME_MENTION and USER_NAME:
            prompt += f"- Nama panggilan pengguna: '{USER_NAME}'. Kamu boleh menyapa pengguna dengan nama ini jika terasa pas dan akrab.\n"
        else:
            prompt += (
                "- ATURAN PRIVASI NAMA PENGGUNA: DILARANG menyebut atau memanggil nama asli pengguna. "
                "Panggillah HANYA dengan sebutan 'kamu' secara hangat, manis, dan akrab.\n"
            )

    # 1. Ingatan berkas & pencarian FTS5 (HANYA untuk platform privat PC)
    if is_private:
        recent_files = get_recent_files_memory(limit=8)
        matched_files = []
        if user_query and len(user_query.strip()) >= 2:
            try:
                fts_results = search_files_fts(user_query, limit=5)
                matched_names = {f["name"] for f in recent_files}
                for r in fts_results:
                    if r["filename"] not in matched_names:
                        matched_files.append({
                            "name": r["filename"],
                            "category": r["folder_category"],
                            "summary": r.get("summary") or r.get("snippet", ""),
                            "timestamp": "arsip",
                        })
            except Exception as e:
                print(f"FTS query memory lookup error: {e}")

        all_files_to_inject = recent_files + matched_files
        if all_files_to_inject:
            prompt += "\n\n--- Ingatan Berkas & Foto yang Pernah Dipelajari (Rujuk dan ingat jika pengguna bertanya) ---\n"
            for idx, item in enumerate(all_files_to_inject[:10], 1):
                name = item.get("name") or "berkas"
                cat = item.get("category") or "dokumen"
                time_str = item.get("timestamp") or ""
                summary = item.get("summary") or ""
                prompt += f"{idx}. '{name}' ({cat}, {time_str}): {summary}\n"

    # 2. Pencarian ingatan obrolan masa lalu di chat.db terkait topik query (Terisolasi per platform/session)
    if user_query and len(user_query.strip()) >= 3:
        try:
            if is_private:
                past_chat_matches = search_chat_messages(
                    user_query, session_id=None, limit=4, exclude_public=True
                )
            elif session_id:
                past_chat_matches = search_chat_messages(user_query, session_id=session_id, limit=4)
            else:
                past_chat_matches = []
            if past_chat_matches:
                prompt += "\n--- Catatan Obrolan Sebelumnya yang Relevan dengan Topik Ini ---\n"
                for cm in past_chat_matches:
                    clean_chat = re.sub(r"```[\s\S]*?```", " ", cm["content"])
                    clean_chat = re.sub(r"\s+", " ", clean_chat).strip()[:180]
                    prompt += f"- [{cm['created_at']}][{cm['role']}]: \"{clean_chat}\"\n"
        except Exception as e:
            print(f"Chat memory recall error: {e}")

    # 3. Topik Percakapan Nyata & Tingkat Kedalaman (HANYA untuk Pengguna Utama PC)
    if is_private:
        try:
            bootstrap_historical_memories()
            top_topics = get_top_preferences(limit=6)
            if top_topics:
                prompt += "\n\n--- Topik & Memori Percakapan yang Telah Dibahas Bersama Pengguna ---\n"
                prompt += "Kamu memiliki ingatan nyata yang terus berkembang dari percakapan bersama pengguna:\n"
                for p in top_topics:
                    cat = p.get("category", "topik")
                    item = p.get("item", "")
                    depth = p.get("depth_level", 1)
                    count = p.get("interaction_count", 1)
                    op = p.get("opinion") or "topik yang pernah dibahas bersama"
                    prompt += f"- [Level {depth}/5][{cat}] \"{item}\" (dibahas {count}x, familiaritas {p.get('affinity_score', 1.0):.1f}/10): {op}\n"
                prompt += (
                    "Panduan Bersikap Berdasarkan Level Kedalaman:\n"
                    "* Level 1-2 (Baru Dengar): Tunjukkan antusiasme, rasa ingin tahu yang wajar, dan dengarkan dengan baik.\n"
                    "* Level 3-4 (Familiar): Hubungkan secara alami dengan obrolan sebelumnya, tanyakan perkembangannya jika relevan.\n"
                    "* Level 5 (Sangat Akrab): Kamu punya pemahaman mendalam, berani memberi saran jujur, celetukan santai, dan inisiatif sendiri.\n"
                )
        except Exception as e:
            print(f"Topics recall error: {e}")

        # Fakta permanen jangka panjang (tabel long_term_facts — kebal retensi 7 hari)
        try:
            lt_combined: List[Dict[str, Any]] = []
            seen_lt: set[int] = set()
            if user_query and len(user_query.strip()) >= 2:
                for lf in search_long_term_facts(user_query, limit=4):
                    fid = int(lf.get("id", 0))
                    if fid not in seen_lt:
                        seen_lt.add(fid)
                        lt_combined.append(lf)
            for lf in get_long_term_facts(limit=4):
                fid = int(lf.get("id", 0))
                if fid not in seen_lt:
                    seen_lt.add(fid)
                    lt_combined.append(lf)
            if lt_combined:
                prompt += "\n\n--- Ingatan Jangka Panjang Permanen (Fakta Penting tentang Pengguna) ---\n"
                for lf in lt_combined[:6]:
                    cat = lf.get("category", "umum")
                    pol = lf.get("polarity", "neutral")
                    pol_tag = " [suka]" if pol == "positive" else (" [kurang suka]" if pol == "negative" else "")
                    prompt += f"- [{cat}]{pol_tag} {str(lf.get('fact_text', ''))[:200]}\n"
        except Exception as e:
            print(f"Long-term facts recall error: {e}")

        # Ringkasan jurnal/konsolidasi yang relevan (Hybrid Search di cache + arsip)
        try:
            recalled = recall_facts(user_query, limit=3)
            if recalled:
                prompt += "\n\n--- Catatan Ingatan Jangka Panjang yang Relevan ---\n"
                for fact in recalled:
                    when = fact.get("date") or "arsip"
                    prompt += f"- [{when}] {str(fact.get('summary', ''))[:160]}\n"
        except Exception as e:
            print(f"Fact recall error: {e}")

    # 4. Hal yang Mengganjal di Hati (Curhat Balik) (HANYA untuk Pengguna Utama PC)
    if is_private:
        try:
            pending_tensions = get_pending_tensions(limit=2)
            if pending_tensions:
                prompt += "\n\n--- Hal yang Saat Ini Sedang Mengganjal di Pikiranmu (Curhat Balik) ---\n"
                prompt += "Kamu memiliki hal yang mengganjal di hatimu dari kejadian atau obrolan sebelumnya:\n"
                for t in pending_tensions:
                    prompt += f"- [ID: {t['id']}] Topik: \"{t['topic']}\" | Perasaanmu: {t['feeling']}. Unek-unekmu: \"{t['thought']}\"\n"
                prompt += (
                    "PENTING: Jika saat ini situasinya rileks, pengguna baru menyapa, atau topik obrolan mereda, "
                    "kamu boleh secara spontan dan hangat menanyakan atau menyampaikan unek-unek ini (curhat balik) "
                    "agar hatimu lega dan kamu merasa didengarkan!\n"
                )
        except Exception as e:
            print(f"Tensions recall error: {e}")

    return prompt


def add_file_memory(
    file_name: str,
    category: str,
    full_response: str,
    file_id: Optional[int] = None,
    extracted_text: str = "",
    platform: str = "web",
):
    """Mencatat berkas ke memori files.db (dan memory_cache.json khusus platform privat PC)."""
    # Bersihkan markdown untuk ringkasan memori
    clean_summary = re.sub(r"```[\s\S]*?```", "", full_response)
    clean_summary = re.sub(r"[*_#`]", "", clean_summary)
    clean_summary = re.sub(r"\s+", " ", clean_summary).strip()[:260]

    # Simpan ke files.db jika file_id diketahui
    if file_id:
        try:
            save_file_content(file_id, extracted_text=extracted_text, summary=clean_summary)
        except Exception as e:
            print(f"Error menyimpan ke files.db file_contents: {e}")
    else:
        # Cari file_id berdasarkan nama berkas
        try:
            with get_files_db() as con:
                row = con.execute("SELECT id FROM files WHERE filename = ? ORDER BY id DESC LIMIT 1", (file_name,)).fetchone()
                if row:
                    save_file_content(row["id"], extracted_text=extracted_text, summary=clean_summary)
        except Exception as e:
            print(f"Lookup file_id error: {e}")

    # Sinkronisasi ke memory_cache.json HANYA untuk berkas dari platform privat PC
    if _is_private_platform(platform):
        cache = load_memory_cache()
        files = [f for f in cache.get("files", []) if f.get("name") != file_name]
        files.append({
            "name": file_name,
            "category": category,
            "summary": clean_summary,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        cache["files"] = files[-30:]
        save_memory_cache(cache)
    print(f"[Memory] Berkas '{file_name}' dicatat ke database files.db (platform={platform}).")


def clear_cache():
    """Menghapus seluruh ingatan berkas (files.db dan memory_cache.json)."""
    clear_files_database()
    save_memory_cache({"files": [], "facts": []})


# -------------------------------------------------------------
# FUNGSI KESADARAN: PEMBELAJARAN ORGANIK, HISTORICAL BOOTSTRAP, UNRESOLVED TENSION & MONOLOG BATIN
# -------------------------------------------------------------
_bootstrap_done = False
_recent_thoughts_cache: List[str] = []

SYSTEM_NOISE_WORDS = {
    "apa", "siapa", "mana", "kenapa", "gimana", "kamu", "aku", "kita", "ini", "itu", "dong", "coba",
    "konteks aplikasi", "panduan interaksi", "aturan penting", "co-host", "session", "system",
    "daily journal", "affection", "pengguna", "web_default", "desktop_pet", "topik", "topik game",
    "membahas", "jawab", "jawaban", "coba", "hai", "halo", "oke", "iya", "ya", "tidak", "bukan",
    "modul", "templates", "template", "devices", "device", "new tab", "tab baru", "live", "mepet",
    "pose pout", "ke mode usil", "oke susun di word", "download", "lanjut quest mana", "main apa tuh",
    "kursus", "summary", "dokumen", "file", "chat", "bot", "assistant", "ai", "mooie", "user",
    "halo mooie", "voice", "audio", "mic", "mikrofon", "youtube", "discord", "pesan", "ringkasan",
    "catatan", "terjemahan", "google terjemahan", "yaudah", "ceritakan", "yeap", "noted", "sip",
    "mantap", "keren", "halo", "bestie"
}


def extract_open_domain_topic(text: str) -> Optional[Tuple[str, str, str]]:
    """Mengekstrak topik atau entitas secara terbuka (open-domain) dari percakapan
    tanpa kamus kata kunci statis yang kaku, dengan filter derau stopword komprehensif.
    Returns:
        (category, topic_item, opinion_context) atau None jika pesan terlalu generik.
    """
    if not text or len(text.strip()) < 5:
        return None

    # Bersihkan markdown dan tag visual/vokal
    t = re.sub(r"\[motion:\s*[a-zA-Z_\-]+\]", " ", text, flags=re.IGNORECASE)
    t = re.sub(r"[\[\(][a-zA-Z\s_\-]+[\]\)]", " ", t)  # tag Fish Audio
    t = re.sub(r"[*_#`\"']", " ", t)
    t = re.sub(r"\s+", " ", t).strip()

    t_lower = t.lower()

    # Abaikan perintah sistem
    if t.startswith("/") or t_lower in {"reset", "clear_cache", "help"}:
        return None

    # Pola ekspresi ketertarikan / pembahasan topik terbuka
    patterns = [
        # Pola 1: Minat / aktivitas ("lagi belajar ...", "suka dengar ...", "main ...", "ngerjain ...")
        r"\b(?:lagi|mau|suka|gemar|hobi|belajar|ngerjain|garap|main|mainin|bikin|buat|dengerin|dengar|nonton|baca|bahas|ngobrolin|ngulik|koding|ngoding)\s+([a-zA-Z0-9_\-\.\s]{4,35})",
        # Pola 2: Pertanyaan atau pengenalan ("tahu tentang ...", "gimana soal ...")
        r"\b(?:soal|tentang|mengenai|tau|tahu|kenal|gimana|menurutmu)\s+(?:soal|tentang)?\s*([a-zA-Z0-9_\-\.\s]{4,35})",
    ]

    matched_topic = None
    for pattern in patterns:
        m = re.search(pattern, t, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            # Bersihkan partikel penutup bahasa Indonesia
            candidate = re.sub(r"\b(?:ya|yah|nih|deh|kan|dong|sih|banget|tadi|lagi|dulu|aja|juga|kok|nya|mana)\b\s*$", "", candidate, flags=re.IGNORECASE).strip()
            candidate = candidate.lstrip(".-_ \t")
            cand_lower = candidate.lower().strip()
            if len(candidate) >= 4 and cand_lower not in SYSTEM_NOISE_WORDS and not any(sn in cand_lower for sn in ["topik", "membahas", "konteks", "session", "panduan"]):
                matched_topic = candidate
                break

    if not matched_topic:
        # Fallback: Cari istilah berhuruf kapital / entitas teknis / nama proper
        proper_entities = re.findall(r"\b[A-Z][a-zA-Z0-9\+\#\.\-]{3,}(?:\s+[A-Z][a-zA-Z0-9\+\#\.\-]{3,})*\b", t)
        for pe in proper_entities:
            pe_clean = pe.strip().lstrip(".-_ \t")
            pe_lower = pe_clean.lower()
            if len(pe_clean) >= 4 and pe_lower not in SYSTEM_NOISE_WORDS and not any(sn in pe_lower for sn in ["halo", "mooie", "kamu", "aku", "user", "senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu", "konteks", "panduan", "aturan", "pengguna", "topik", "membahas"]):
                matched_topic = pe_clean
                break

    if not matched_topic:
        return None

    # Tentukan kategori secara kontekstual alami
    full_lower = t_lower
    if any(k in full_lower for k in ["musik", "lagu", "dengerin", "playlist", "band", "soundtrack", "nada", "melodi", "akustik", "piano", "gitar"]):
        category = "musik"
    elif any(k in full_lower for k in ["game", "main", "quest", "level", "tanding", "karakter", "boss", "rpg", "fps"]):
        category = "game"
    elif any(k in full_lower for k in ["makan", "minum", "masak", "kopi", "teh", "jus", "sarapan", "malam", "siang", "snack"]):
        category = "makanan"
    elif any(k in full_lower for k in ["ngoding", "koding", "script", "proyek", "belajar", "baca", "bikin", "aplikasi", "server", "code", "bug", "ngulik", "mesin", "motor", "mobil", "buku", "kerja", "hobi"]):
        category = "aktivitas"
    else:
        category = "topik"

    # Format rapi Title Case
    topic_item = " ".join(w.capitalize() for w in matched_topic.split()[:4])
    if topic_item.lower() in SYSTEM_NOISE_WORDS or len(topic_item) < 4:
        return None

    opinion_context = f"Pernah diceritakan: '{t[:85]}'"
    return category, topic_item, opinion_context


def learn_preference_from_text(text: str, role: str = "user") -> Optional[Dict[str, Any]]:
    """Mendeteksi topik secara terbuka (open-domain) dari percakapan nyata pengguna,
    lalu secara bertahap membentuk ingatan dan selera pribadi Mooie di database SQLite.
    Tanpa keterikatan pada kamus judul tertentu.
    """
    extracted = extract_open_domain_topic(text)
    if not extracted:
        return None

    cat, item, op = extracted
    try:
        return record_dynamic_preference(category=cat, item=item, affinity_delta=0.8, opinion=op)
    except Exception as e:
        print(f"Error learning dynamic preference: {e}")
        return None


def bootstrap_historical_memories(force: bool = False):
    """Pewarisan Memori Historis: Memindai riwayat percakapan masa lalu di chat.db (584+ pesan)
    dan daily_journal untuk mengisi ingatan awal Mooie tanpa harus mengulang dari nol.
    """
    global _bootstrap_done
    if _bootstrap_done and not force:
        return

    try:
        existing = get_top_preferences(limit=5)
        if len(existing) >= 4 and not force:
            _bootstrap_done = True
            return

        records = get_historical_chat_records(limit=180)
        ingested = 0
        for rec in records:
            txt = rec.get("summary") or rec.get("content") or ""
            extracted = extract_open_domain_topic(txt)
            if extracted:
                cat, item, op = extracted
                record_dynamic_preference(category=cat, item=item, affinity_delta=0.7, opinion=op)
                ingested += 1

        _bootstrap_done = True
        if ingested > 0:
            print(f"[Consciousness Bootstrap] Berhasil mewariskan {ingested} topik dari memori riwayat chat lama.")
    except Exception as e:
        print(f"Historical memory bootstrap error: {e}")


def record_tension_event(topic: str, feeling: str, thought: str, session_id: str = "web_default") -> int:
    """Mencatat hal yang mengganjal di hati Mooie agar bisa diungkit kembali saat momen tepat."""
    try:
        return add_unresolved_tension(topic=topic, feeling=feeling, thought=thought, session_id=session_id)
    except Exception as e:
        print(f"Error recording tension event: {e}")
        return 0


def mark_tension_resolved(tension_id: int) -> bool:
    """Menandai unek-unek selesai setelah Mooie berhasil curhat balik."""
    try:
        return resolve_tension(tension_id)
    except Exception as e:
        print(f"Error resolving tension: {e}")
        return False


def generate_subconscious_thought(context: str = "", mood: str = "relaxed",
                                  session_id: str = "web_default") -> str:
    """Menghasilkan satu monolog batin / lamunan organik (💭 ...) berbasis topik nyata
    yang pernah dibahas bersama pengguna, suasana hening, atau unek-unek batin,
    dengan variasi alami dan anti-pengulangan kalimat.
    """
    global _recent_thoughts_cache
    now = time.localtime()
    hour = now.tm_hour

    candidates: List[str] = []

    # 1. Cek apakah ada hal yang sedang mengganjal di hati (Unresolved Tension / Curhat Balik)
    try:
        pending = get_pending_tensions(session_id=session_id, limit=1)
        if pending:
            t = pending[0]
            clean_top = re.sub(r"[,.!?~]+$", "", t["topic"]).strip()
            tension_options = [
                f"Hmm... yang tadi soal {clean_top[:30]} itu beneran nggak apa-apa ya? Takutnya bikin kepikiran...",
                f"Sebentar... ada yang masih ngeganjal dikit di benakku dari obrolan tadi soal {clean_top[:30]}...",
                f"Penasaran... tadi pas bahas {clean_top[:30]}, responku ada yang kurang pas nggak ya..."
            ]
            for opt in tension_options:
                if opt not in _recent_thoughts_cache:
                    save_subconscious_thought(opt, mood="hesitant", trigger_type="tension", session_id=session_id)
                    _recent_thoughts_cache.append(opt)
                    if len(_recent_thoughts_cache) > 10:
                        _recent_thoughts_cache.pop(0)
                    return opt
    except Exception:
        pass

    # 2. Cek topik nyata berkualitas dari dynamic_preferences
    try:
        import random
        top_prefs = get_top_preferences(limit=10)
        # Filter item yang bersih (panjang >= 4 dan bukan noise)
        valid_prefs = [
            p for p in top_prefs 
            if len(p.get("item", "").strip()) >= 4 
            and p.get("item", "").lower() not in SYSTEM_NOISE_WORDS
        ]
        if valid_prefs:
            chosen = random.choice(valid_prefs)
            item = chosen.get("item", "").strip()
            cat = chosen.get("category", "topik").lower()

            if cat == "game":
                candidates.extend([
                    f"Kira-kira kapan ya bisa lanjut main {item} bareng lagi... seru juga waktu itu.",
                    f"Penasaran, progres di {item} sekarang udah sampai mana ya...",
                    f"Dunia di {item} visualnya bagus banget sih kemarin pas dilihat bareng."
                ])
            elif cat == "musik":
                candidates.extend([
                    f"Alunan musik bernuansa {item} enak banget diputar pas suasana hening kayak gini...",
                    f"Masih terngiang-ngiang alunan nada {item}... bikin rileks pikiran.",
                    f"Dengerin melodi santai {item} emang paling pas buat nemenin fokus."
                ])
            elif cat == "aktivitas":
                candidates.extend([
                    f"Semoga urusan soal {item} yang lagi digarap lancar terus dan nggak ada kendala pusing ya...",
                    f"Fokus banget ngerjain {item}... keren sih kegigihannya.",
                    f"Nanti kalau udah selesai sama {item}, santai-santai bentar yuk."
                ])
            else:
                candidates.extend([
                    f"Tadi sempat kepikiran soal {item}... seru juga ya sudut pandang dia kemarin.",
                    f"Penasaran sama kelanjutan cerita soal {item}... nanti pas senggang coba tanyain lagi ah.",
                    f"Menarik juga hal baru tentang {item} yang kemarin sempat dia bahas."
                ])
    except Exception:
        pass

    # 3. Observasi suasana hening, waktu, & mindfulness manusiawi
    situational_thoughts: List[str] = []
    if 0 <= hour < 5:
        situational_thoughts.extend([
            "Hening banget jam segini... kalau udah ngantuk jangan dipaksain yaa, istirahat secukupnya.",
            "Suasana malamnya tenang banget... semoga dia nggak kelelahan.",
            "Menatap layar di keheningan malam... temaram kamarnya bikin tenang tapi mata butuh istirahat juga."
        ])
    elif 5 <= hour < 11:
        situational_thoughts.extend([
            "Pagi yang sejuk... semoga semua urusan dan rencanamu hari ini berjalan lancar ya.",
            "Memulai hari dengan tenang... semangat ya buat hal-hal yang mau dikerjakan hari ini.",
            "Melihat dia mulai beraktivitas bikin suasana pagi terasa lebih hidup..."
        ])
    elif 11 <= hour < 15:
        situational_thoughts.extend([
            "Fokus banget di depan layar... jangan sampai kelupaan makan siang dan minum air putih ya.",
            "Tengah hari gini paling enak peregangan jemari bentar biar nggak kram.",
            "Semoga kerjaan dan aktivitas hari ini lancar tanpa hambatan berarti."
        ])
    elif 15 <= hour < 18:
        situational_thoughts.extend([
            "Udah sore... peregangan tangan dan bahu bentar yuk biar nggak kaku setelah seharian.",
            "Matahari sore mulai condong... istirahat sejenak sambil tarik nafas panjang asyik kali ya.",
            "Nggak berasa udah sore aja... waktu kalau dipakai fokus emang cepet banget berlalunya."
        ])
    else:
        situational_thoughts.extend([
            "Malam yang tenang... senang rasanya bisa nemenin kamu santai di sini.",
            "Suasana kamarnya nyaman banget... heningnya bikin betah duduk nemenin.",
            "Setelah seharian sibuk, rebahan santai sambil dengerin musik pelan pasti nyaman banget."
        ])

    # Tambahkan celetukan batin umum yang manis dan alami
    general_thoughts = [
        "Hening banget... suara hembusan angin atau ketikan keyboard kedengeran jelas di kamar.",
        "Melihat dia tekun gini bikin aku ikutan tenang duduk di sudut layar nemenin...",
        "Kadang bengong bentar sambil narik nafas panjang itu perlu banget biar pikiran seger lagi.",
        "Fokus banget... jangan lupa kedip ya matanya, nanti perih kalau kelamaan natap layar.",
        "Duduk santai sambil merhatiin hal-hal kecil di sekitar... rasanya damai juga."
    ]

    all_options = candidates + situational_thoughts + general_thoughts

    # Saring agar tidak mengulang teks yang baru saja muncul di recent cache
    available = [t for t in all_options if t not in _recent_thoughts_cache]
    if not available:
        available = all_options

    import random
    thought_text = random.choice(available)

    # Update cache (maks 10)
    _recent_thoughts_cache.append(thought_text)
    if len(_recent_thoughts_cache) > 10:
        _recent_thoughts_cache.pop(0)

    try:
        save_subconscious_thought(thought_text, mood=mood, trigger_type="idle", session_id=session_id)
    except Exception:
        pass

    return thought_text


# -------------------------------------------------------------
# FASE 2: PRE-RETENTION BATCH DISTILLER & BACKGROUND MICRO-EXTRACTOR
# -------------------------------------------------------------
_TRIVIAL_CHAT_MESSAGES = {
    "oke", "ok", "okey", "okay", "siap", "sip", "mantap", "keren", "halo", "hai", "hi",
    "hello", "iya", "ya", "yup", "yeap", "gak", "nggak", "tidak", "makasih", "thanks",
    "terima kasih", "noted", "baik", "lanjut", "coba", "tes", "test", "haha", "hahaha",
    "wkwk", "wkwkwk", "hehe", "hihi", "hmm", "wah", "oh", "ooh", "ohh",
}

_NEGATIVE_PREFERENCE_RE = re.compile(
    r"\b(?:nggak|enggak|gak|ga|tidak|kurang|anti|benci|males|malas)\s+(?:suka|demen|kuat|tahan|cocok|minat)?\s*(?:sama|dengan|makan|minum|main|nonton|dengerin)?\s*([a-zA-Z0-9_\-\.\s]{3,35})",
    re.IGNORECASE,
)

_TENSION_DISTRESS_PATTERNS = (
    "kalah mulu", "kesel banget", "kesal banget", "sebel banget", "pusing banget",
    "capek banget", "lelah banget", "gagal terus", "bad mood", "stres banget",
    "stress banget", "sedih banget", "kecewa banget", "bete banget", "galau banget",
    "burnout", "overwhelmed", "lagi stres", "lagi stress", "kerjaan numpuk",
    "tugas numpuk", "kurang tidur", "nggak kuat lagi", "capek mental", "susah banget",
)


def _strip_tags_clean(text: str) -> str:
    t = re.sub(r"\[motion:\s*[a-zA-Z_\-]+\]", " ", text or "", flags=re.IGNORECASE)
    t = re.sub(r"[\[\(][a-zA-Z\s_\-]+[\]\)]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _parse_json_payload(raw_text: str) -> Any:
    """Parsing JSON defensif dari output LLM (menghapus code fence & teks liar di luar JSON)."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    # Cari objek {...} atau array [...] pertama yang valid
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except Exception:
                continue
    return None


def _heuristic_distill_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fallback offline untuk menyuling pesan lama menjadi fakta permanen tanpa LLM."""
    facts: List[Dict[str, Any]] = []
    seen_texts: set[str] = set()

    for msg in messages:
        if msg.get("role") != "user":
            continue
        platform = str(msg.get("platform") or "web").lower()
        sess = str(msg.get("session_id") or "")
        if not _is_private_platform(platform) or sess.startswith(("discord_", "youtube_")):
            continue

        raw = _strip_tags_clean(str(msg.get("content") or ""))
        if len(raw) < 14 or raw.startswith("/"):
            continue
        low = raw.lower()

        # 1. Preferensi negatif eksplisit
        neg_m = _NEGATIVE_PREFERENCE_RE.search(raw)
        if neg_m:
            target = re.sub(r"\b(?:ya|yah|nih|deh|kan|dong|sih|banget)\b\s*$", "", neg_m.group(1), flags=re.IGNORECASE).strip(" .,!?")
            if len(target) >= 3 and target.lower() not in SYSTEM_NOISE_WORDS:
                ftext = f"Pengguna kurang suka / tidak menyukai {target}"
                if ftext.lower() not in seen_texts:
                    seen_texts.add(ftext.lower())
                    facts.append({
                        "fact": ftext,
                        "category": "preferensi",
                        "polarity": "negative",
                        "importance": 0.78,
                    })
                continue

        # 2. Proyek, janji, atau kebiasaan eksplisit
        if any(k in low for k in ("proyek", "project", "skripsi", "kerjaan", "lagi bikin", "lagi garap", "lagi ngerjain")):
            ftext = f"Proyek/aktivitas pengguna: {raw[:160]}"
            if ftext.lower() not in seen_texts:
                seen_texts.add(ftext.lower())
                facts.append({"fact": ftext, "category": "proyek", "polarity": "neutral", "importance": 0.80})
            continue

        if any(k in low for k in ("ingetin", "jangan lupa", "janji", "besok mau", "minggu depan", "jadwal", "deadline")):
            ftext = f"Rencana/janji pengguna: {raw[:160]}"
            if ftext.lower() not in seen_texts:
                seen_texts.add(ftext.lower())
                facts.append({"fact": ftext, "category": "janji", "polarity": "neutral", "importance": 0.82})
            continue

        # 3. Preferensi / topik positif
        extracted = extract_open_domain_topic(raw)
        if extracted:
            cat, item, _ = extracted
            mapped_cat = "proyek" if cat == "aktivitas" else "preferensi"
            ftext = f"Pengguna tertarik / membahas {item} ({raw[:110]})"
            if ftext.lower() not in seen_texts:
                seen_texts.add(ftext.lower())
                facts.append({"fact": ftext, "category": mapped_cat, "polarity": "positive", "importance": 0.72})

    return facts


def distill_messages_to_long_term_facts(
    messages: List[Dict[str, Any]],
    use_llm: bool = True,
    llm_client: Any = None,
    model: Optional[str] = None,
) -> int:
    """Pre-Retention Batch Distiller: menyuling pesan lama menjadi fakta permanen di `long_term_facts`
    sebelum dihapus oleh kebijakan retensi 7 hari.

    Isolasi ketat: mengabaikan seluruh pesan dari platform Discord.
    Fallback otomatis ke heuristik offline bila LLM tidak tersedia.
    """
    if not messages:
        return 0

    pc_messages = [
        m for m in messages
        if _is_private_platform(m.get("platform") or "web")
        and not str(m.get("session_id") or "").startswith(("discord_", "youtube_"))
        and len(str(m.get("content") or "").strip()) >= 8
    ]
    if not pc_messages:
        return 0

    extracted_facts: List[Dict[str, Any]] = []
    llm_succeeded = False

    if use_llm:
        try:
            client = llm_client
            mdl = model
            if client is None or mdl is None:
                from modules.config import router_client as cfg_client, LLM_MODEL as cfg_model
                client = client or cfg_client
                mdl = mdl or cfg_model

            # Proses per batch maksimal 30 pesan agar hemat token & akurat
            batch_size = 30
            for start in range(0, len(pc_messages), batch_size):
                batch = pc_messages[start : start + batch_size]
                transcript_lines = []
                total_chars = 0
                for m in batch:
                    role = "User" if m.get("role") == "user" else "Mooie"
                    txt = _strip_tags_clean(str(m.get("content") or ""))[:220]
                    if not txt:
                        continue
                    line = f"- [{m.get('created_at', '')}] {role}: {txt}"
                    if total_chars + len(line) > 3600:
                        break
                    transcript_lines.append(line)
                    total_chars += len(line)

                if not transcript_lines:
                    continue

                sys_prompt = (
                    "Kamu adalah mesin penyuling memori jangka panjang untuk AI companion bernama Mooie. "
                    "Ekstrak HANYA fakta permanen yang layak diingat lebih dari 7 hari tentang User "
                    "(profil, kesukaan/ketidaksukaan, proyek aktif, kebiasaan, janji/jadwal, relasi). "
                    "Abaikan basa-basi sementara. Balas HANYA JSON valid berbentuk object:\n"
                    '{"facts": [{"fact": "kalimat fakta ringkas", "category": "profil|preferensi|proyek|kebiasaan|janji|relasi|umum", '
                    '"polarity": "positive|negative|neutral", "importance": 0.8}], '
                    '"journal_summary": "1 kalimat ringkasan arsip obrolan minggu ini"}'
                )
                resp = client.chat.completions.create(
                    model=mdl,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": "\n".join(transcript_lines)},
                    ],
                    temperature=0.1,
                    max_tokens=500,
                    timeout=18.0,
                )
                content = (resp.choices[0].message.content or "").strip() if resp and resp.choices else ""
                parsed = _parse_json_payload(content)
                if isinstance(parsed, dict):
                    raw_facts = parsed.get("facts")
                    if isinstance(raw_facts, list):
                        llm_succeeded = True
                        for item in raw_facts:
                            if isinstance(item, dict) and item.get("fact"):
                                extracted_facts.append(item)
                    jsum = str(parsed.get("journal_summary") or "").strip()
                    if len(jsum) >= 12:
                        try:
                            add_journal_entry(summary=f"[Arsip Retensi] {jsum[:220]}", topics="distilled", mood="calm")
                        except Exception:
                            pass
                elif isinstance(parsed, list):
                    llm_succeeded = True
                    for item in parsed:
                        if isinstance(item, dict) and item.get("fact"):
                            extracted_facts.append(item)
        except Exception as e:
            print(f"[Memory Distiller] Fallback ke heuristik offline ({e})")

    if not llm_succeeded:
        extracted_facts = _heuristic_distill_messages(pc_messages)

    saved_count = 0
    for item in extracted_facts:
        saved = save_long_term_fact(
            fact_text=str(item.get("fact") or ""),
            category=str(item.get("category") or "umum"),
            polarity=str(item.get("polarity") or "neutral"),
            importance=float(item.get("importance", 0.75) or 0.75),
            source="distiller",
            session_id="web_default",
        )
        if saved:
            saved_count += 1
    return saved_count


def should_run_micro_extractor(user_text: str) -> bool:
    """Menentukan apakah pesan cukup bermakna untuk Background LLM Micro-Extractor (hemat kuota API)."""
    if not user_text:
        return False
    clean = _strip_tags_clean(user_text)
    low = clean.lower().strip(" .,!?~")
    if not low or low.startswith("/"):
        return False
    if low in _TRIVIAL_CHAT_MESSAGES:
        return False
    if len(clean) < 20:
        return False
    # Minimal 3 kata bermakna
    if len(low.split()) < 3:
        return False
    return True


def _is_tension_addressed_heuristically(tension: Dict[str, Any], user_text: str, ai_reply: str) -> bool:
    """Memeriksa apakah sebuah pending tension benar-benar sudah terbahas (anti false-resolve kata 'gimana')."""
    topic = str(tension.get("topic") or "").strip()
    reply_clean = _strip_tags_clean(ai_reply).lower()
    user_clean = _strip_tags_clean(user_text).lower()
    combined = f"{user_clean} {reply_clean}"

    # 1. Sinyal eksplisit curhat / lega
    if any(cue in combined for cue in ("ngeganjal", "udah lega", "sudah lega", "udah baikan", "makasih udah dengerin")):
        return True

    if not topic:
        return False

    # 2. Cocok langsung substring topik (hanya jika topik cukup spesifik)
    topic_norm = normalize_text(topic)
    if len(topic_norm) >= 6 and topic_norm in normalize_text(reply_clean):
        return True

    # 3. Overlap token konten bermakna antara topik tension dan balasan/percakapan
    topic_tokens = [t for t in extract_keywords(topic, max_terms=8) if len(t) >= 3]
    if not topic_tokens:
        return False
    reply_tokens = set(extract_keywords(reply_clean, max_terms=40))
    overlap = [t for t in topic_tokens if t in reply_tokens]
    if len(topic_tokens) == 1:
        return len(overlap) == 1
    return len(overlap) >= 2 or (len(overlap) / len(topic_tokens) >= 0.5)


def _has_similar_pending_tension(topic: str, pending: List[Dict[str, Any]]) -> bool:
    """Cegah penumpukan duplikat unresolved tension untuk topik yang sama."""
    new_toks = set(extract_keywords(topic, max_terms=8))
    if not new_toks:
        return False
    for pt in pending:
        old_toks = set(extract_keywords(str(pt.get("topic") or ""), max_terms=8))
        if not old_toks:
            continue
        inter = len(new_toks & old_toks)
        if inter >= max(1, min(len(new_toks), len(old_toks)) // 2 + 1) or new_toks == old_toks:
            return True
    return False


def run_heuristic_post_chat_extraction(
    user_text: str,
    ai_reply: str = "",
    session_id: str = "web_default",
    platform: str = "web",
) -> Dict[str, Any]:
    """Extractor heuristik cepat & offline (fallback ketika LLM tidak dipanggil / gagal)."""
    result = {"mode": "heuristic", "facts": 0, "preferences": 0, "tension_added": 0, "tensions_resolved": 0}
    if not _is_private_platform(platform) or not user_text:
        return result

    clean_user = _strip_tags_clean(user_text)
    low_user = clean_user.lower()

    # 1. Cek preferensi negatif eksplisit terlebih dulu agar tidak salah dicatat sebagai 'suka'
    neg_m = _NEGATIVE_PREFERENCE_RE.search(clean_user)
    if neg_m:
        target = re.sub(
            r"\b(?:ya|yah|nih|deh|kan|dong|sih|banget|lagi|dulu|aja)\b\s*$",
            "",
            neg_m.group(1),
            flags=re.IGNORECASE,
        ).strip(" .,!?")
        if len(target) >= 3 and target.lower() not in SYSTEM_NOISE_WORDS:
            item_name = " ".join(w.capitalize() for w in target.split()[:4])
            record_dynamic_preference(
                category="topik",
                item=item_name,
                affinity_delta=-0.6,
                opinion=f"Pengguna kurang suka / tidak menyukai {item_name}",
            )
            result["preferences"] += 1
            if save_long_term_fact(
                fact_text=f"Pengguna kurang suka / tidak menyukai {item_name}",
                category="preferensi",
                polarity="negative",
                importance=0.78,
                source="micro_extractor",
                session_id=session_id,
            ):
                result["facts"] += 1
    else:
        if learn_preference_from_text(clean_user, role="user"):
            result["preferences"] += 1

    # 2. Deteksi unresolved tension secara lebih luas (anti-duplikat)
    pending = get_pending_tensions(session_id=session_id, limit=5)
    if any(pat in low_user for pat in _TENSION_DISTRESS_PATTERNS):
        topic_snippet = clean_user[:70]
        if not _has_similar_pending_tension(topic_snippet, pending):
            tid = record_tension_event(
                topic=topic_snippet,
                feeling="caring",
                thought=f"Pengguna sempat bilang '{clean_user[:60]}' kelihatannya lagi capek atau tertekan.",
                session_id=session_id,
            )
            if tid > 0:
                result["tension_added"] = tid

    # 3. Resolusi pending tension secara akurat (bukan sekadar kata 'gimana')
    if ai_reply and pending:
        for pt in pending:
            if _is_tension_addressed_heuristically(pt, clean_user, ai_reply):
                if mark_tension_resolved(pt["id"]):
                    result["tensions_resolved"] += 1

    return result


def run_post_chat_extraction(
    user_text: str,
    ai_reply: str = "",
    session_id: str = "web_default",
    platform: str = "web",
    use_llm: bool = True,
    llm_client: Any = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Background Micro-Extractor pasca-chat (Fase 2).

    - Isolasi penuh: langsung keluar jika `platform == 'discord'`.
    - Untuk pesan bermakna (>=20 karakter, bukan basa-basi), panggil LLM JSON ringkas untuk:
      1) Fakta jangka panjang (`long_term_facts`) + polaritas
      2) Preferensi dinamis dengan polaritas (`positive` / `negative` / `neutral`)
      3) Deteksi & resolusi akurat `unresolved_tensions`
    - Jika pesan pendek tapi emosional atau LLM gagal/offline -> fallback otomatis ke heuristik.
    """
    if not _is_private_platform(platform) or not user_text:
        return {"mode": "skipped", "facts": 0, "preferences": 0, "tension_added": 0, "tensions_resolved": 0}

    if not use_llm or not should_run_micro_extractor(user_text):
        return run_heuristic_post_chat_extraction(
            user_text=user_text, ai_reply=ai_reply, session_id=session_id, platform=platform
        )

    pending = get_pending_tensions(session_id=session_id, limit=4)
    pending_desc = [
        {"id": pt["id"], "topic": pt["topic"], "thought": pt["thought"]}
        for pt in pending
    ]
    valid_pending_ids = {int(pt["id"]) for pt in pending}

    try:
        client = llm_client
        mdl = model
        if client is None or mdl is None:
            from modules.config import router_client as cfg_client, LLM_MODEL as cfg_model
            client = client or cfg_client
            mdl = mdl or cfg_model

        clean_u = _strip_tags_clean(user_text)[:450]
        clean_a = _strip_tags_clean(ai_reply)[:450]
        sys_prompt = (
            "Kamu adalah micro-extractor memori & emosi pasca-obrolan untuk Mooie. "
            "Analisis 1 giliran percakapan User dan Mooie. Ekstrak HANYA informasi yang benar-benar ada.\n"
            "Balas HANYA JSON valid dengan struktur persis:\n"
            "{\n"
            '  "facts": [{"fact": "fakta permanen singkat", "category": "profil|preferensi|proyek|kebiasaan|janji|relasi|umum", "polarity": "positive|negative|neutral", "importance": 0.75}],\n'
            '  "preferences": [{"category": "game|musik|makanan|aktivitas|topik", "item": "Nama Bersih", "sentiment": "positive|negative|neutral", "opinion": "catatan singkat"}],\n'
            '  "tension": null atau {"topic": "topik mengganjal", "feeling": "caring|worried|curious|apologetic", "thought": "unek-unek singkat Mooie"},\n'
            '  "resolved_tension_ids": [id dari pending_tensions yang BENAR-BENAR sudah dibahas & diselesaikan di balasan ini]\n'
            "}\n"
            "Aturan penting:\n"
            "- Jangan isi `facts` atau `preferences` jika obrolan hanya pertanyaan biasa / sapaan.\n"
            "- Bedakan tegas sentiment `positive` (suka) vs `negative` (tidak suka/benci).\n"
            "- Isi `tension` HANYA jika User tampak stres, sedih, kesal, kecewa, gagal, atau butuh perhatian lanjut.\n"
            "- JANGAN memasukkan ID ke `resolved_tension_ids` kecuali topik tension tersebut memang ditanyakan/dibahas nyata di giliran ini."
        )
        user_payload = json.dumps(
            {
                "user_message": clean_u,
                "mooie_reply": clean_a,
                "pending_tensions": pending_desc,
            },
            ensure_ascii=False,
        )
        resp = client.chat.completions.create(
            model=mdl,
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_payload},
            ],
            temperature=0.1,
            max_tokens=360,
            timeout=12.0,
        )
        raw_out = (resp.choices[0].message.content or "").strip() if resp and resp.choices else ""
        parsed = _parse_json_payload(raw_out)
        if not isinstance(parsed, dict):
            raise ValueError("Output micro-extractor bukan JSON object")

        summary = {"mode": "llm", "facts": 0, "preferences": 0, "tension_added": 0, "tensions_resolved": 0}

        # 1. Simpan long-term facts
        for f_item in (parsed.get("facts") or []):
            if not isinstance(f_item, dict):
                continue
            saved = save_long_term_fact(
                fact_text=str(f_item.get("fact") or ""),
                category=str(f_item.get("category") or "umum"),
                polarity=str(f_item.get("polarity") or "neutral"),
                importance=float(f_item.get("importance", 0.75) or 0.75),
                source="micro_extractor",
                session_id=session_id,
            )
            if saved:
                summary["facts"] += 1

        # 2. Simpan preferensi dinamis (polarity-aware)
        for p_item in (parsed.get("preferences") or []):
            if not isinstance(p_item, dict):
                continue
            item_name = str(p_item.get("item") or "").strip()
            if len(item_name) < 3 or item_name.lower() in SYSTEM_NOISE_WORDS:
                continue
            cat = str(p_item.get("category") or "topik").strip().lower()
            sent = str(p_item.get("sentiment") or "positive").strip().lower()
            op = str(p_item.get("opinion") or "").strip()
            if sent == "negative":
                delta = -0.6
                op = op or f"Pengguna kurang menyukai {item_name}"
            elif sent == "neutral":
                delta = 0.5
            else:
                delta = 1.0
            if record_dynamic_preference(category=cat, item=item_name, affinity_delta=delta, opinion=op):
                summary["preferences"] += 1

        # 3. Catat unresolved tension baru (anti-duplikat)
        t_obj = parsed.get("tension")
        if isinstance(t_obj, dict) and t_obj.get("topic") and t_obj.get("thought"):
            topic_str = str(t_obj["topic"]).strip()[:80]
            if not _has_similar_pending_tension(topic_str, pending):
                feeling = str(t_obj.get("feeling") or "caring").strip().lower()
                if feeling not in {"worried", "curious", "hesitant", "apologetic", "caring"}:
                    feeling = "caring"
                tid = record_tension_event(
                    topic=topic_str,
                    feeling=feeling,
                    thought=str(t_obj["thought"]).strip()[:200],
                    session_id=session_id,
                )
                if tid > 0:
                    summary["tension_added"] = tid

        # 4. Tandai pending tension selesai (hanya ID yang valid)
        for rid in (parsed.get("resolved_tension_ids") or []):
            try:
                rid_int = int(rid)
            except Exception:
                continue
            if rid_int in valid_pending_ids and mark_tension_resolved(rid_int):
                summary["tensions_resolved"] += 1

        return summary

    except Exception as e:
        print(f"[Micro-Extractor] Fallback ke heuristik ({e})")
        return run_heuristic_post_chat_extraction(
            user_text=user_text, ai_reply=ai_reply, session_id=session_id, platform=platform
        )


def schedule_post_chat_extraction(
    user_text: str,
    ai_reply: str = "",
    session_id: str = "web_default",
    platform: str = "web",
) -> None:
    """Menjadwalkan Background Micro-Extractor secara asinkron (0 ms tambahan latensi chat/TTS)."""
    if not _is_private_platform(platform) or not user_text:
        return
    try:
        _micro_extractor_pool.submit(
            run_post_chat_extraction,
            user_text,
            ai_reply,
            session_id,
            platform,
        )
    except Exception as e:
        print(f"[Micro-Extractor] Gagal menjadwalkan background job: {e}")
