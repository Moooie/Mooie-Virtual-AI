"""Database and Storage Manager for Mooie Virtual AI.

Menerapkan arsitektur Hybrid:
1. File fisik disimpan terpisah berdasarkan folder kategori di `storage/`:
   - storage/images/    : Foto & berkas grafis (.png, .jpg, .webp, dll)
   - storage/documents/ : Dokumen teks & perkantoran (.pdf, .docx, .xlsx, .pptx, .csv, dll)
   - storage/code/      : Source code & skrip (.py, .cpp, .html, .js, .json, dll)
   - storage/others/    : Arsip & berkas biner lainnya
   - storage/temp/      : Berkas sementara (audio TTS / temp upload)
2. Database terpisah di `database/`:
   - chat.db  : Sesi, riwayat pesan, profil/preferensi pengguna
   - files.db : Metadata berkas, SHA-256 deduplikasi, teks ekstraksi, ringkasan, dan FTS5 search
3. Deduplikasi SHA-256: mencegah penyimpanan file ganda yang membuang ruang disk.
4. SQLite FTS5 (Full-Text Search): pencarian super cepat pada isi dokumen/kode.
"""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional

from modules.hybrid_search import (
    build_expanded_fts_query,
    hybrid_rank,
    normalize_text,
)

# Path direktori dasar
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE_DIR = os.getenv("DATABASE_DIR", os.path.join(BASE_DIR, "database"))
STORAGE_DIR = os.getenv("STORAGE_DIR", os.path.join(BASE_DIR, "storage"))

# Subdirektori penyimpanan fisik
STORAGE_SUBDIRS = {
    "images": os.path.join(STORAGE_DIR, "images"),
    "documents": os.path.join(STORAGE_DIR, "documents"),
    "code": os.path.join(STORAGE_DIR, "code"),
    "others": os.path.join(STORAGE_DIR, "others"),
    "temp": os.path.join(STORAGE_DIR, "temp"),
    "journals": os.path.join(STORAGE_DIR, "journals"),
}

# Lokasi database terpisah
CHAT_DB_PATH = os.path.join(DATABASE_DIR, "chat.db")
FILES_DB_PATH = os.path.join(DATABASE_DIR, "files.db")

# Ekstensi kategori
IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico", ".tiff", ".tif"
}
DOCUMENT_EXTENSIONS = {
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".tsv",
    ".pptx", ".ppt", ".txt", ".rtf", ".odt", ".ods", ".odp"
}
CODE_EXTENSIONS = {
    ".py", ".cpp", ".c", ".h", ".hpp", ".cs", ".java", ".js", ".jsx",
    ".ts", ".tsx", ".html", ".htm", ".css", ".scss", ".sass", ".less",
    ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".env", ".sql",
    ".sh", ".bash", ".bat", ".cmd", ".ps1", ".php", ".rb", ".go", ".rs",
    ".lua", ".swift", ".kt", ".vue", ".svelte", ".dart", ".md", ".markdown"
}


def _ensure_directories():
    """Memastikan semua direktori database dan penyimpanan fisik tersedia."""
    os.makedirs(DATABASE_DIR, exist_ok=True)
    os.makedirs(STORAGE_DIR, exist_ok=True)
    for folder in STORAGE_SUBDIRS.values():
        os.makedirs(folder, exist_ok=True)


_ensure_directories()


# -------------------------------------------------------------
# DATABASE KONEKSI & INISIALISASI
# -------------------------------------------------------------
def get_chat_db() -> sqlite3.Connection:
    """Membuka koneksi ke chat.db dengan WAL mode aktif."""
    con = sqlite3.connect(CHAT_DB_PATH, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL;")
    con.execute("PRAGMA synchronous = NORMAL;")
    con.execute("PRAGMA foreign_keys = ON;")
    return con


def get_files_db() -> sqlite3.Connection:
    """Membuka koneksi ke files.db dengan WAL mode aktif."""
    con = sqlite3.connect(FILES_DB_PATH, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL;")
    con.execute("PRAGMA synchronous = NORMAL;")
    con.execute("PRAGMA foreign_keys = ON;")
    return con


def init_databases():
    """Membuat skema tabel untuk chat.db dan files.db."""
    _ensure_directories()

    # 1. Inisialisasi chat.db
    with get_chat_db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            platform TEXT NOT NULL DEFAULT 'web',
            user_id TEXT DEFAULT 'default',
            user_name TEXT DEFAULT 'User',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES sessions (session_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, platform, key)
        );

        CREATE TABLE IF NOT EXISTS session_states (
            session_id TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (session_id, key)
        );

        CREATE TABLE IF NOT EXISTS user_affection (
            user_id TEXT NOT NULL,
            platform TEXT NOT NULL DEFAULT 'web',
            interaction_count INTEGER DEFAULT 0,
            affection_score INTEGER DEFAULT 10,
            affection_level INTEGER DEFAULT 1,
            last_interaction TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, platform)
        );

        CREATE TABLE IF NOT EXISTS daily_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_date TEXT NOT NULL,
            summary TEXT NOT NULL,
            topics TEXT,
            mood TEXT DEFAULT 'cheerful',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_journal_date ON daily_journal(entry_date);

        -- Kesadaran & Selera Dinamis (Dynamic Evolving Preferences & Topics)
        CREATE TABLE IF NOT EXISTS dynamic_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,          -- 'topik', 'aktivitas', 'minat', 'hiburan', dll
            item TEXT NOT NULL,              -- nama topik/entitas bebas
            affinity_score REAL DEFAULT 1.0, -- skor familiaritas & ketertarikan (naik seiring interaksi)
            opinion TEXT DEFAULT '',         -- opini/konteks pemahaman Mooie
            last_mentioned TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            interaction_count INTEGER DEFAULT 1,
            depth_level INTEGER DEFAULT 1,   -- level kedalaman pemahaman (1 s/d 5)
            UNIQUE(category, item)
        );

        CREATE INDEX IF NOT EXISTS idx_preferences_cat ON dynamic_preferences(category);

        -- Buffer Hal yang Mengganjal di Hati (Unresolved Tensions / Curhat Balik)
        CREATE TABLE IF NOT EXISTS unresolved_tensions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL DEFAULT 'web_default',
            topic TEXT NOT NULL,             -- topik/kejadian yang mengganjal
            feeling TEXT NOT NULL,           -- perasaan Mooie: 'worried', 'curious', 'hesitant', 'apologetic', 'caring'
            thought TEXT NOT NULL,           -- apa yang ada di benak Mooie
            status TEXT NOT NULL DEFAULT 'pending', -- 'pending' | 'resolved' | 'dismissed'
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_tensions_status ON unresolved_tensions(status);

        -- Riwayat Pikiran Bawah Sadar & Melamun (Subconscious Thoughts / Thought Bubbles)
        CREATE TABLE IF NOT EXISTS subconscious_thoughts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL DEFAULT 'web_default',
            thought TEXT NOT NULL,           -- teks balon pikiran (💭 ...)
            mood TEXT DEFAULT 'relaxed',
            trigger_type TEXT DEFAULT 'idle',-- 'idle', 'screen_observed', 'after_chat', 'tension'
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Fakta Jangka Panjang Permanen (Kebal Retensi 7 Hari + Hybrid Search FTS5)
        CREATE TABLE IF NOT EXISTS long_term_facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fact_key TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL DEFAULT 'umum',    -- profil|preferensi|proyek|kebiasaan|janji|relasi|umum
            fact_text TEXT NOT NULL,
            polarity TEXT NOT NULL DEFAULT 'neutral', -- positive|negative|neutral
            importance REAL NOT NULL DEFAULT 0.7,     -- 0.1 .. 1.0
            source TEXT NOT NULL DEFAULT 'distiller', -- distiller|micro_extractor|manual|journal
            session_id TEXT NOT NULL DEFAULT 'web_default',
            mention_count INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_reinforced TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_ltf_category ON long_term_facts(category);
        CREATE INDEX IF NOT EXISTS idx_ltf_importance ON long_term_facts(importance DESC, last_reinforced DESC);

        CREATE VIRTUAL TABLE IF NOT EXISTS long_term_facts_fts USING fts5(
            fact_id UNINDEXED,
            category,
            fact_text
        );

        CREATE TRIGGER IF NOT EXISTS trg_ltf_ai AFTER INSERT ON long_term_facts BEGIN
            INSERT INTO long_term_facts_fts(fact_id, category, fact_text)
            VALUES (new.id, new.category, new.fact_text);
        END;

        CREATE TRIGGER IF NOT EXISTS trg_ltf_au AFTER UPDATE ON long_term_facts BEGIN
            DELETE FROM long_term_facts_fts WHERE fact_id = old.id;
            INSERT INTO long_term_facts_fts(fact_id, category, fact_text)
            VALUES (new.id, new.category, new.fact_text);
        END;

        CREATE TRIGGER IF NOT EXISTS trg_ltf_ad AFTER DELETE ON long_term_facts BEGIN
            DELETE FROM long_term_facts_fts WHERE fact_id = old.id;
        END;
        """)

        # Migrasi aman untuk database yang sudah ada sebelumnya
        try:
            con.execute("ALTER TABLE dynamic_preferences ADD COLUMN depth_level INTEGER DEFAULT 1")
        except Exception:
            pass

    # 2. Inisialisasi files.db (dengan FTS5 & Triggers)
    with get_files_db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sha256 TEXT NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            folder_category TEXT NOT NULL,
            file_type TEXT NOT NULL,
            extension TEXT NOT NULL,
            mime_type TEXT,
            size_bytes INTEGER NOT NULL,
            uploader_id TEXT DEFAULT 'default',
            platform TEXT DEFAULT 'web',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_files_sha ON files(sha256);
        CREATE INDEX IF NOT EXISTS idx_files_category ON files(folder_category);

        CREATE TABLE IF NOT EXISTS file_contents (
            file_id INTEGER PRIMARY KEY,
            extracted_text TEXT,
            summary TEXT,
            char_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE CASCADE
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS file_fts USING fts5(
            file_id UNINDEXED,
            filename,
            folder_category,
            extracted_text,
            summary
        );

        CREATE TRIGGER IF NOT EXISTS trg_file_contents_ai AFTER INSERT ON file_contents BEGIN
            INSERT INTO file_fts(file_id, filename, folder_category, extracted_text, summary)
            SELECT new.file_id, f.filename, f.folder_category, new.extracted_text, new.summary
            FROM files f WHERE f.id = new.file_id;
        END;

        CREATE TRIGGER IF NOT EXISTS trg_file_contents_au AFTER UPDATE ON file_contents BEGIN
            DELETE FROM file_fts WHERE file_id = old.file_id;
            INSERT INTO file_fts(file_id, filename, folder_category, extracted_text, summary)
            SELECT new.file_id, f.filename, f.folder_category, new.extracted_text, new.summary
            FROM files f WHERE f.id = new.file_id;
        END;

        CREATE TRIGGER IF NOT EXISTS trg_file_contents_ad AFTER DELETE ON file_contents BEGIN
            DELETE FROM file_fts WHERE file_id = old.file_id;
        END;
        """)


def sanitize_dynamic_preferences() -> int:
    """Membersihkan entitas artefak, kata percakapan, atau noise teknis dari tabel dynamic_preferences."""
    noise_items = [
        'topik game', 'membahas', 'jawab', 'coba', 'hai', 'halo', 'oke', 'iya', 'modul',
        'templates', 'template', 'devices', 'device', 'new tab', 'tab baru', 'live', 'mepet',
        'pose pout', 'ke mode usil', 'oke susun di word', 'download', 'lanjut quest mana',
        'main apa tuh', 'kursus', 'chat', 'summary', 'dokumen', 'file', 'user', 'pengguna',
        'system', 'halo mooie', 'voice', 'audio', 'mikrofon', 'mic', 'youtube', 'discord',
        'ringkasan', 'catatan', 'terjemahan', 'google terjemahan', 'ngeklik dan ngetik langsung',
        'bukain aplikasinya', 'oke ringkas di word', 'oke, tolong buatkan link',
        'hahaha, lucu tapi agak', 'gak gue buat tim', 'sebuah develop karakter yang',
        'mode usil', 'santai', 'bicara', 'ngobrol'
    ]
    try:
        with get_chat_db() as con:
            placeholders = ','.join('?' for _ in noise_items)
            cur = con.execute(
                f"""
                DELETE FROM dynamic_preferences
                WHERE LOWER(TRIM(item)) IN ({placeholders})
                   OR LENGTH(TRIM(item)) < 4
                   OR LOWER(item) LIKE '%topik game%'
                   OR LOWER(item) LIKE 'membahas%'
                   OR LOWER(item) LIKE 'oke %'
                   OR LOWER(item) LIKE '%buatkan%'
                   OR LOWER(item) LIKE '%hahaha%'
                   OR LOWER(item) LIKE 'ke mode %'
                """,
                noise_items,
            )
            deleted = cur.rowcount
            con.commit()
            return deleted
    except Exception:
        return 0


init_databases()
sanitize_dynamic_preferences()


# -------------------------------------------------------------
# FUNGSI MANAJEMEN PENYIMPANAN BERKAS & DEDUPLIKASI SHA-256
# -------------------------------------------------------------
def sanitize_filename(name: str) -> str:
    """Membersihkan nama file dari karakter berbahaya."""
    clean = re.sub(r"[^a-zA-Z0-9_\.\-]", "_", os.path.basename(name))
    return clean or "uploaded_file"


def get_folder_category(filename: str, mime_type: str = "") -> str:
    """Menentukan subdirektori penyimpanan fisik berdasarkan jenis berkas:
    - 'images'
    - 'documents'
    - 'code'
    - 'others'
    """
    ext = os.path.splitext(filename)[1].lower()
    mime = (mime_type or "").lower()

    if ext in IMAGE_EXTENSIONS or mime.startswith("image/"):
        return "images"
    elif ext in DOCUMENT_EXTENSIONS or mime in {
        "application/pdf", "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "text/plain", "text/csv"
    }:
        return "documents"
    elif ext in CODE_EXTENSIONS or mime in {
        "text/html", "text/css", "text/javascript", "application/json",
        "application/xml", "text/x-python"
    }:
        return "code"
    return "others"


def save_file_hybrid(
    filename: str,
    file_bytes: bytes,
    mime_type: str = "",
    uploader_id: str = "default",
    platform: str = "web",
) -> Dict[str, Any]:
    """Menyimpan berkas dengan pendekatan Hybrid:
    1. Hitung SHA-256 berkas.
    2. Cek apakah berkas identik sudah ada di files.db.
    3. Jika SUDAH ADA (duplikasi): gunakan berkas fisik yang ada, hemat ruang disk.
    4. Jika BELUM ADA: simpan fisik ke folder kategori terpisah (images/documents/code/others),
       lalu catat metadata ke files.db.
    """
    _ensure_directories()
    sha256 = hashlib.sha256(file_bytes).hexdigest()
    folder_cat = get_folder_category(filename, mime_type)
    ext = os.path.splitext(filename)[1].lower()
    size_bytes = len(file_bytes)

    with get_files_db() as con:
        # Cek deduplikasi
        row = con.execute("SELECT * FROM files WHERE sha256 = ?", (sha256,)).fetchone()
        if row and os.path.exists(row["stored_path"]):
            file_id = row["id"]
            stored_path = row["stored_path"]
            # Ambil konten ekstraksi yang sudah ada jika ada
            content_row = con.execute(
                "SELECT extracted_text, summary FROM file_contents WHERE file_id = ?",
                (file_id,),
            ).fetchone()
            existing_text = content_row["extracted_text"] if content_row else None
            existing_summary = content_row["summary"] if content_row else None

            print(f"[Deduplikasi] Berkas '{filename}' identik dengan id={file_id} ({row['filename']}). Menggunakan berkas fisik yang ada.")
            return {
                "id": file_id,
                "filename": filename,
                "stored_path": stored_path,
                "folder_category": row["folder_category"],
                "file_type": row["file_type"],
                "extension": row["extension"],
                "mime_type": row["mime_type"],
                "size_bytes": size_bytes,
                "sha256": sha256,
                "is_duplicate": True,
                "extracted_text": existing_text,
                "summary": existing_summary,
            }

        # Simpan file fisik baru ke folder kategori masing-masing
        safe_name = sanitize_filename(filename)
        unique_name = f"{int(time.time())}_{secrets.token_hex(3)}_{safe_name}"
        target_dir = STORAGE_SUBDIRS.get(folder_cat, STORAGE_SUBDIRS["others"])
        stored_path = os.path.join(target_dir, unique_name)

        with open(stored_path, "wb") as f:
            f.write(file_bytes)

        # Simpan metadata ke tabel files
        cursor = con.execute(
            """
            INSERT INTO files (
                sha256, filename, stored_path, folder_category,
                file_type, extension, mime_type, size_bytes,
                uploader_id, platform
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sha256, filename, stored_path, folder_cat,
                folder_cat, ext, mime_type, size_bytes,
                uploader_id, platform,
            ),
        )
        file_id = cursor.lastrowid
        con.commit()

        print(f"[Storage] Berkas baru '{filename}' disimpan di '{folder_cat}/' (id={file_id}, size={size_bytes} bytes).")
        return {
            "id": file_id,
            "filename": filename,
            "stored_path": stored_path,
            "folder_category": folder_cat,
            "file_type": folder_cat,
            "extension": ext,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "is_duplicate": False,
            "extracted_text": None,
            "summary": None,
        }


def save_file_content(file_id: int, extracted_text: str, summary: str = ""):
    """Menyimpan hasil ekstraksi teks dan ringkasan ke tabel file_contents.
    Otomatis disinkronkan ke FTS5 via database trigger.
    """
    char_count = len(extracted_text or "")
    with get_files_db() as con:
        con.execute(
            """
            INSERT INTO file_contents (file_id, extracted_text, summary, char_count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(file_id) DO UPDATE SET
                extracted_text = excluded.extracted_text,
                summary = excluded.summary,
                char_count = excluded.char_count,
                created_at = CURRENT_TIMESTAMP
            """,
            (file_id, extracted_text, summary, char_count),
        )
        con.commit()


STOPWORDS = {
    "apakah", "kamu", "ingat", "masih", "apa", "yang", "dan", "di", "ke", "dari",
    "ini", "itu", "kemarin", "malam", "tadi", "dong", "ya", "kan", "lah", "pun",
    "ada", "bisa", "tolong", "coba", "tunjukkan", "sebutkan", "tentang", "soal",
    "mengenai", "sama", "aku", "saya", "kita", "dia", "mereka", "kok", "sih",
    "siapa", "gimana", "bagaimana", "kenapa", "mengapa", "kapan", "dimana",
    "the", "is", "at", "which", "on", "in", "a", "an", "and", "or", "to", "for"
}


def extract_search_keywords(text: str) -> List[str]:
    """Mengekstrak kata-kata kunci penting dari kalimat, membuang stopwords percakapan."""
    clean = re.sub(r"[^\w\s\-]", " ", text.lower())
    words = [w.strip() for w in clean.split() if len(w.strip()) >= 2]
    keywords = [w for w in words if w not in STOPWORDS]
    return keywords if keywords else words[:4]


def _escape_like(term: str) -> str:
    """Escape karakter wildcard LIKE SQLite (\\, %, _) agar diperlakukan literal."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_files_fts(query: str, limit: int = 5, include_public: bool = False) -> List[Dict[str, Any]]:
    """Mencari berkas menggunakan Hybrid Search (SQLite FTS5 + Ekspansi Sinonim Indo<->EN + TF-IDF Cosine).
    Kebal typo ringan, variasi imbuhan Indonesia, dan beda bahasa (mis. 'gambar kucing' <-> 'cat_photo.png').
    Secara default mengecualikan berkas unggahan publik ('discord', 'youtube_chat') demi isolasi PC.
    """
    keywords = extract_search_keywords(query)
    fts_match_query = build_expanded_fts_query(query, prefix_match=True, max_terms=14)
    if not keywords and not fts_match_query:
        return []

    fts_ranks: Dict[int, int] = {}
    candidates_by_id: Dict[int, Dict[str, Any]] = {}
    public_filter_and = "" if include_public else "AND LOWER(COALESCE(f.platform, 'web')) NOT IN ('discord', 'youtube_chat')"
    public_filter_where = "" if include_public else "WHERE LOWER(COALESCE(f.platform, 'web')) NOT IN ('discord', 'youtube_chat')"

    with get_files_db() as con:
        # 1. Tahap Lexical: FTS5 dengan ekspansi sinonim dwibahasa
        if fts_match_query:
            try:
                rows = con.execute(
                    f"""
                    SELECT fts.file_id, f.filename, f.folder_category, f.stored_path,
                           COALESCE(c.summary, '') as summary,
                           COALESCE(c.extracted_text, '') as extracted_text,
                           snippet(file_fts, 3, '<b>', '</b>', '...', 15) as snippet
                    FROM file_fts fts
                    JOIN files f ON f.id = fts.file_id
                    LEFT JOIN file_contents c ON c.file_id = f.id
                    WHERE file_fts MATCH ? {public_filter_and}
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_match_query, max(limit * 4, 20)),
                ).fetchall()
                for rank_pos, r in enumerate(rows, start=1):
                    fid = int(r["file_id"])
                    fts_ranks[fid] = rank_pos
                    candidates_by_id[fid] = {
                        "file_id": fid,
                        "filename": r["filename"],
                        "folder_category": r["folder_category"],
                        "stored_path": r["stored_path"],
                        "summary": r["summary"],
                        "snippet": r["snippet"],
                        "_search_text": f"{r['filename']} {r['folder_category']} {r['summary']} {str(r['extracted_text'])[:1200]}",
                    }
            except Exception as e:
                print(f"Error FTS5 query ({query}): {e}")

        # 2. Tahap Semantic/Fuzzy Offline: tarik berkas terbaru untuk rerank TF-IDF char+word cosine
        try:
            recent_rows = con.execute(
                f"""
                SELECT f.id as file_id, f.filename, f.folder_category, f.stored_path,
                       COALESCE(c.summary, '') as summary,
                       COALESCE(c.extracted_text, '') as extracted_text
                FROM files f
                LEFT JOIN file_contents c ON c.file_id = f.id
                {public_filter_where}
                ORDER BY f.id DESC
                LIMIT 200
                """
            ).fetchall()
            for r in recent_rows:
                fid = int(r["file_id"])
                if fid not in candidates_by_id:
                    summary = r["summary"]
                    extracted = str(r["extracted_text"] or "")
                    candidates_by_id[fid] = {
                        "file_id": fid,
                        "filename": r["filename"],
                        "folder_category": r["folder_category"],
                        "stored_path": r["stored_path"],
                        "summary": summary,
                        "snippet": (summary or extracted[:160]),
                        "_search_text": f"{r['filename']} {r['folder_category']} {summary} {extracted[:1200]}",
                    }
        except Exception as e:
            print(f"Error hybrid file candidate fetch ({query}): {e}")

    if not candidates_by_id:
        return []

    ranked = hybrid_rank(
        query,
        list(candidates_by_id.values()),
        id_key="file_id",
        text_key="_search_text",
        fts_ranks=fts_ranks,
        limit=limit,
        min_vector_score=0.09,
    )
    results = []
    for item in ranked:
        results.append({
            "file_id": item["file_id"],
            "filename": item["filename"],
            "folder_category": item["folder_category"],
            "stored_path": item["stored_path"],
            "summary": item["summary"],
            "snippet": item["snippet"],
        })
    return results


def get_recent_files_memory(limit: int = 12, include_public: bool = False) -> List[Dict[str, Any]]:
    """Mengambil daftar berkas terbaru beserta ringkasannya untuk konteks memori LLM (terisolasi dari publik)."""
    results = []
    public_filter_where = "" if include_public else "WHERE LOWER(COALESCE(f.platform, 'web')) NOT IN ('discord', 'youtube_chat')"
    with get_files_db() as con:
        rows = con.execute(
            f"""
            SELECT f.id, f.filename, f.folder_category, f.created_at,
                   COALESCE(c.summary, '') as summary
            FROM files f
            LEFT JOIN file_contents c ON c.file_id = f.id
            {public_filter_where}
            ORDER BY f.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        for r in rows:
            results.append({
                "id": r["id"],
                "name": r["filename"],
                "category": r["folder_category"],
                "timestamp": str(r["created_at"]),
                "summary": r["summary"],
            })
    return results


def clear_files_database():
    """Mengosongkan database berkas dan menghapus berkas fisik."""
    with get_files_db() as con:
        rows = con.execute("SELECT stored_path FROM files").fetchall()
        for r in rows:
            try:
                if os.path.exists(r["stored_path"]):
                    os.remove(r["stored_path"])
            except Exception:
                pass
        con.execute("DELETE FROM file_contents;")
        con.execute("DELETE FROM files;")
        con.commit()
    print("[Database] files.db dan berkas fisik dibersihkan.")


# -------------------------------------------------------------
# FUNGSI MANAJEMEN CHAT DATABASE (chat.db)
# -------------------------------------------------------------
def save_chat_message(
    session_id: str,
    role: str,
    content: str,
    platform: str = "web",
    user_id: str = "default",
    user_name: str = "User",
    metadata: Optional[Dict[str, Any]] = None,
):
    """Menyimpan pesan obrolan ke chat.db dengan isolasi per sesi/platform."""
    meta_json = json.dumps(metadata) if metadata else None
    with get_chat_db() as con:
        # Update sesi
        con.execute(
            """
            INSERT INTO sessions (session_id, platform, user_id, user_name, last_active)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                user_name = excluded.user_name,
                last_active = CURRENT_TIMESTAMP
            """,
            (session_id, platform, user_id, user_name),
        )
        # Simpan pesan
        con.execute(
            """
            INSERT INTO messages (session_id, role, content, metadata)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, content, meta_json),
        )
        con.commit()


def get_chat_history(session_id: str, limit: int = 10) -> List[Dict[str, str]]:
    """Mengambil riwayat pesan terakhir untuk sesi tertentu."""
    results = []
    with get_chat_db() as con:
        rows = con.execute(
            """
            SELECT role, content FROM messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        for r in reversed(rows):
            results.append({"role": r["role"], "content": r["content"]})
    return results


def search_chat_messages(
    query: str,
    session_id: Optional[str] = None,
    limit: int = 5,
    days: int = 7,
    exclude_public: bool = False,
) -> List[Dict[str, Any]]:
    """Mencari kutipan obrolan masa lalu di chat.db berdasarkan kata kunci yang relevan
    dalam rentang waktu retensi (default: 7 hari terakhir), diurutkan berdasarkan skor relevansi.
    """
    keywords = extract_search_keywords(query)[:16]
    if not keywords:
        return []

    score_expr = " + ".join("(CASE WHEN m.content LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END)" for _ in keywords)
    where_clause = " OR ".join("m.content LIKE ? ESCAPE '\\'" for _ in keywords)

    escaped_patterns = [f"%{_escape_like(k)}%" for k in keywords]
    params: List[Any] = escaped_patterns * 2
    params.append(f"-{max(1, int(days))} days")

    extra_session = ""
    if session_id:
        extra_session = "AND m.session_id = ? "
        params.append(session_id)
    elif exclude_public:
        extra_session = (
            "AND LOWER(COALESCE(s.platform, 'web')) IN ('web', 'desktop', 'game_watcher') "
            "AND m.session_id NOT LIKE 'discord_%' "
            "AND m.session_id NOT LIKE 'youtube_%' "
        )

    params.append(int(limit))

    results = []
    with get_chat_db() as con:
        try:
            rows = con.execute(
                f"""
                SELECT m.id, m.session_id, m.role, m.content, m.created_at, ({score_expr}) as relevance
                FROM messages m
                LEFT JOIN sessions s ON s.session_id = m.session_id
                WHERE ({where_clause}) AND m.created_at >= datetime('now', ?) {extra_session}
                ORDER BY relevance DESC, m.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            for r in rows:
                results.append({
                    "id": r["id"],
                    "session_id": r["session_id"],
                    "role": r["role"],
                    "content": r["content"],
                    "created_at": str(r["created_at"]),
                    "relevance": r["relevance"],
                })
        except Exception as e:
            print(f"Error search_chat_messages ({query}): {e}")
    return results


def clear_chat_history(session_id: Optional[str] = None):
    """Menghapus riwayat pesan (sesi tertentu atau seluruhnya)."""
    with get_chat_db() as con:
        if session_id:
            con.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        else:
            con.execute("DELETE FROM messages;")
            con.execute("DELETE FROM sessions;")
        con.commit()


def set_user_preference(user_id: str, platform: str, key: str, value: str):
    """Menyimpan preferensi pengguna."""
    with get_chat_db() as con:
        con.execute(
            """
            INSERT INTO user_profiles (user_id, platform, key, value, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, platform, key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, platform, key, value),
        )
        con.commit()


def get_user_preferences(user_id: str, platform: str) -> Dict[str, str]:
    """Mengambil semua preferensi pengguna."""
    prefs = {}
    with get_chat_db() as con:
        rows = con.execute(
            "SELECT key, value FROM user_profiles WHERE user_id = ? AND platform = ?",
            (user_id, platform),
        ).fetchall()
        for r in rows:
            prefs[r["key"]] = r["value"]
    return prefs


# -------------------------------------------------------------
# FUNGSI MANAJEMEN SESSION STATES (State Kontekstual Sesi)
# -------------------------------------------------------------
def set_session_state(session_id: str, key: str, value: str):
    """Menyimpan state kontekstual untuk sesi tertentu (misal: last_summary_text)."""
    with get_chat_db() as con:
        con.execute(
            """
            INSERT INTO session_states (session_id, key, value, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id, key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session_id, key, value),
        )
        con.commit()


def get_session_state(session_id: str, key: str) -> Optional[str]:
    """Mengambil state kontekstual dari sesi tertentu."""
    with get_chat_db() as con:
        row = con.execute(
            "SELECT value FROM session_states WHERE session_id = ? AND key = ?",
            (session_id, key),
        ).fetchone()
        return row["value"] if row else None


def clear_session_state(session_id: str, key: Optional[str] = None):
    """Menghapus state sesi tertentu."""
    with get_chat_db() as con:
        if key:
            con.execute("DELETE FROM session_states WHERE session_id = ? AND key = ?", (session_id, key))
        else:
            con.execute("DELETE FROM session_states WHERE session_id = ?", (session_id,))
        con.commit()


# -------------------------------------------------------------
# FUNGSI AFFECTION METER & DAILY JOURNAL (chat.db)
# -------------------------------------------------------------
def record_interaction(user_id: str = "default", platform: str = "web", amount: int = 1) -> Dict[str, Any]:
    """Mencatat interaksi pengguna dan menaikkan skor kedekatan (affection) secara bertahap."""
    amount = max(1, int(amount))
    with get_chat_db() as con:
        con.execute(
            """
            INSERT INTO user_affection (user_id, platform, interaction_count, affection_score, affection_level, last_interaction)
            VALUES (?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, platform) DO UPDATE SET
                interaction_count = interaction_count + ?,
                affection_score = affection_score + ?,
                last_interaction = CURRENT_TIMESTAMP
            """,
            (user_id, platform, amount, 10, amount, amount),
        )
        row = con.execute(
            "SELECT interaction_count, affection_score FROM user_affection WHERE user_id = ? AND platform = ?",
            (user_id, platform),
        ).fetchone()
        score = row["affection_score"]
        level = min(5, 1 + score // 40)  # Level 1 (baru) s.d. 5 (sangat dekat)
        con.execute(
            "UPDATE user_affection SET affection_level = ? WHERE user_id = ? AND platform = ?",
            (level, user_id, platform),
        )
        con.commit()
        return {
            "interaction_count": row["interaction_count"],
            "affection_score": score,
            "affection_level": level,
        }


def get_affection(user_id: str = "default", platform: str = "web") -> Dict[str, Any]:
    """Mengambil status kedekatan pengguna (default level 1 jika belum pernah berinteraksi)."""
    with get_chat_db() as con:
        row = con.execute(
            "SELECT interaction_count, affection_score, affection_level, last_interaction "
            "FROM user_affection WHERE user_id = ? AND platform = ?",
            (user_id, platform),
        ).fetchone()
        days = 0
        try:
            d = con.execute("SELECT COUNT(DISTINCT date(created_at)) AS days FROM messages").fetchone()
            days = d["days"] if d else 0
        except Exception:
            days = 0
        if not row:
            return {"interaction_count": 0, "affection_score": 0, "affection_level": 1,
                    "days_together": days, "last_interaction": None}
        return {
            "interaction_count": row["interaction_count"],
            "affection_score": row["affection_score"],
            "affection_level": row["affection_level"],
            "days_together": days,
            "last_interaction": str(row["last_interaction"]),
        }


def add_journal_entry(summary: str, topics: str = "", mood: str = "cheerful",
                      entry_date: Optional[str] = None) -> int:
    """Menyimpan satu entri catatan harian Mooie ke tabel daily_journal."""
    if not summary or not summary.strip():
        return 0
    d = entry_date or time.strftime("%Y-%m-%d")
    with get_chat_db() as con:
        cur = con.execute(
            "INSERT INTO daily_journal (entry_date, summary, topics, mood) VALUES (?, ?, ?, ?)",
            (d, summary.strip(), topics, mood),
        )
        con.commit()
        return cur.lastrowid


def get_journal_entries(start_date: str, end_date: str) -> List[Dict[str, Any]]:
    """Mengambil entri catatan harian pada rentang tanggal (format YYYY-MM-DD)."""
    results = []
    with get_chat_db() as con:
        rows = con.execute(
            """
            SELECT entry_date, summary, topics, mood, created_at
            FROM daily_journal
            WHERE entry_date >= ? AND entry_date <= ?
            ORDER BY entry_date ASC, id ASC
            """,
            (start_date, end_date),
        ).fetchall()
        for r in rows:
            results.append({
                "entry_date": r["entry_date"],
                "summary": r["summary"],
                "topics": r["topics"],
                "mood": r["mood"],
                "created_at": str(r["created_at"]),
            })
    return results


# -------------------------------------------------------------
# FITUR KESADARAN: SELERA DINAMIS, UNRESOLVED TENSION & PIKIRAN BAWAH SADAR
# -------------------------------------------------------------
def _calc_depth_level(count: int, affinity: float) -> int:
    """Menghitung tingkat kedalaman pemahaman topik (1 s/d 5):
    Level 1: Baru dengar / penasaran
    Level 2: Mulai menghubungkan konteks
    Level 3: Familiar & menyimak detail
    Level 4: Paham kebiasaan pengguna terkait topik ini
    Level 5: Ikatan erat & punya opini/saran jujur mandiri
    """
    if count >= 8 or affinity >= 8.0:
        return 5
    elif count >= 5 or affinity >= 5.5:
        return 4
    elif count >= 3 or affinity >= 3.5:
        return 3
    elif count >= 2 or affinity >= 2.0:
        return 2
    return 1


def record_dynamic_preference(category: str, item: str, affinity_delta: float = 1.0,
                              opinion: str = "", depth_level: Optional[int] = None) -> Dict[str, Any]:
    """Mencatat atau memperbarui preferensi/topik Mooie yang berkembang organik.
    Jika item sudah ada, naikkan skor ketertarikan (affinity_score), frekuensi interaksi,
    dan perbarui level kedalaman pemahaman (depth_level).
    """
    cat = (category or "topik").strip().lower()
    it = (item or "").strip()
    if not it:
        return {}

    with get_chat_db() as con:
        cur = con.execute(
            "SELECT id, affinity_score, opinion, interaction_count, depth_level FROM dynamic_preferences WHERE category = ? AND item = ?",
            (cat, it),
        )
        row = cur.fetchone()
        if row:
            pref_id = row["id"]
            new_affinity = max(0.1, min(10.0, float(row["affinity_score"]) + affinity_delta))
            new_count = int(row["interaction_count"]) + 1
            new_op = opinion.strip() if opinion.strip() else (row["opinion"] or "")
            new_depth = depth_level if depth_level is not None else _calc_depth_level(new_count, new_affinity)
            con.execute(
                """
                UPDATE dynamic_preferences
                SET affinity_score = ?, opinion = ?, interaction_count = ?, depth_level = ?, last_mentioned = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (new_affinity, new_op, new_count, new_depth, pref_id),
            )
        else:
            init_affinity = (
                max(0.2, min(10.0, 1.0 + affinity_delta))
                if affinity_delta < 0
                else max(1.0, min(10.0, affinity_delta))
            )
            init_depth = depth_level if depth_level is not None else _calc_depth_level(1, init_affinity)
            cur_ins = con.execute(
                """
                INSERT INTO dynamic_preferences (category, item, affinity_score, opinion, interaction_count, depth_level)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (cat, it, init_affinity, opinion.strip(), init_depth),
            )
            pref_id = cur_ins.lastrowid
        con.commit()

        # Ambil state terbaru
        res = con.execute("SELECT * FROM dynamic_preferences WHERE id = ?", (pref_id,)).fetchone()
        return dict(res) if res else {}


def get_top_preferences(category: Optional[str] = None, limit: int = 6) -> List[Dict[str, Any]]:
    """Mengambil daftar topik/preferensi tertinggi Mooie (berdasarkan affinity_score, depth_level, & interaction_count)."""
    results = []
    with get_chat_db() as con:
        if category:
            rows = con.execute(
                """
                SELECT category, item, affinity_score, opinion, last_mentioned, interaction_count, depth_level
                FROM dynamic_preferences
                WHERE category = ?
                ORDER BY depth_level DESC, affinity_score DESC, interaction_count DESC
                LIMIT ?
                """,
                (category.strip().lower(), limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT category, item, affinity_score, opinion, last_mentioned, interaction_count, depth_level
                FROM dynamic_preferences
                ORDER BY depth_level DESC, affinity_score DESC, interaction_count DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        for r in rows:
            results.append({
                "category": r["category"],
                "item": r["item"],
                "affinity_score": r["affinity_score"],
                "opinion": r["opinion"],
                "last_mentioned": str(r["last_mentioned"]),
                "interaction_count": r["interaction_count"],
                "depth_level": r["depth_level"] if "depth_level" in r.keys() else 1,
            })
    return results


def get_historical_chat_records(limit: int = 150) -> List[Dict[str, Any]]:
    """Mengambil riwayat percakapan masa lalu (user messages dan daily_journal)
    untuk pewarisan memori historis (Historical Memory Bootstrap).
    """
    records = []
    with get_chat_db() as con:
        # 1. Dari daily_journal
        try:
            j_rows = con.execute(
                """
                SELECT entry_date, summary, topics, mood, created_at
                FROM daily_journal
                ORDER BY id DESC
                LIMIT 50
                """
            ).fetchall()
            for r in j_rows:
                records.append({
                    "type": "journal",
                    "date": r["entry_date"],
                    "summary": r["summary"],
                    "topics": r["topics"] or "",
                })
        except Exception:
            pass

        # 2. Dari messages (role='user', khusus platform privat PC)
        try:
            m_rows = con.execute(
                """
                SELECT m.id, m.role, m.content, m.created_at
                FROM messages m
                LEFT JOIN sessions s ON s.session_id = m.session_id
                WHERE m.role = 'user' AND length(m.content) >= 8
                  AND LOWER(COALESCE(s.platform, 'web')) IN ('web', 'desktop', 'game_watcher')
                  AND m.session_id NOT LIKE 'discord_%'
                  AND m.session_id NOT LIKE 'youtube_%'
                ORDER BY m.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            for r in m_rows:
                records.append({
                    "type": "message",
                    "id": r["id"],
                    "content": r["content"],
                    "created_at": str(r["created_at"]),
                })
        except Exception:
            pass
    return records


def add_unresolved_tension(topic: str, feeling: str, thought: str,
                           session_id: str = "web_default") -> int:
    """Mencatat hal yang mengganjal di hati/pikiran Mooie (Unresolved Tension / Curhat Balik)."""
    if not thought or not thought.strip():
        return 0
    with get_chat_db() as con:
        cur = con.execute(
            """
            INSERT INTO unresolved_tensions (session_id, topic, feeling, thought, status)
            VALUES (?, ?, ?, ?, 'pending')
            """,
            (session_id, topic.strip(), feeling.strip(), thought.strip()),
        )
        con.commit()
        return cur.lastrowid


def get_pending_tensions(session_id: str = "web_default", limit: int = 2) -> List[Dict[str, Any]]:
    """Mengambil hal-hal yang masih mengganjal di hati Mooie yang berstatus 'pending'."""
    results = []
    with get_chat_db() as con:
        rows = con.execute(
            """
            SELECT id, topic, feeling, thought, created_at
            FROM unresolved_tensions
            WHERE session_id = ? AND status = 'pending'
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        for r in rows:
            results.append({
                "id": r["id"],
                "topic": r["topic"],
                "feeling": r["feeling"],
                "thought": r["thought"],
                "created_at": str(r["created_at"]),
            })
    return results


def resolve_tension(tension_id: int, note: str = "") -> bool:
    """Menandai hal yang mengganjal telah terselesaikan (resolved) setelah diungkapkan."""
    with get_chat_db() as con:
        cur = con.execute(
            """
            UPDATE unresolved_tensions
            SET status = 'resolved', resolved_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (tension_id,),
        )
        con.commit()
        return cur.rowcount > 0


def save_subconscious_thought(thought: str, mood: str = "relaxed", trigger_type: str = "idle",
                              session_id: str = "web_default") -> int:
    """Menyimpan rekaman monolog batin / pikiran melamun Mooie ke subconscious_thoughts."""
    if not thought or not thought.strip():
        return 0
    with get_chat_db() as con:
        cur = con.execute(
            """
            INSERT INTO subconscious_thoughts (session_id, thought, mood, trigger_type)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, thought.strip(), mood, trigger_type),
        )
        con.commit()
        return cur.lastrowid


def get_recent_subconscious_thoughts(session_id: str = "web_default", limit: int = 3) -> List[Dict[str, Any]]:
    """Mengambil riwayat pikiran bawah sadar terakhir."""
    results = []
    with get_chat_db() as con:
        rows = con.execute(
            """
            SELECT id, thought, mood, trigger_type, created_at
            FROM subconscious_thoughts
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        for r in rows:
            results.append({
                "id": r["id"],
                "thought": r["thought"],
                "mood": r["mood"],
                "trigger_type": r["trigger_type"],
                "created_at": str(r["created_at"]),
            })
    return results


# -------------------------------------------------------------
# FAKTA JANGKA PANJANG PERMANEN (KEBAL RETENSI 7 HARI + HYBRID SEARCH)
# -------------------------------------------------------------
VALID_FACT_CATEGORIES = {"profil", "preferensi", "proyek", "kebiasaan", "janji", "relasi", "umum"}
VALID_FACT_POLARITIES = {"positive", "negative", "neutral"}


def _make_fact_key(category: str, fact_text: str) -> str:
    """Membuat kunci normalisasi yang stabil untuk deduplikasi fakta permanen."""
    norm = normalize_text(fact_text)
    tokens = norm.split()[:12]
    stem = " ".join(tokens)
    digest = hashlib.sha1(f"{category}:{stem}".encode("utf-8")).hexdigest()[:16]
    return f"{category}:{digest}"


def save_long_term_fact(
    fact_text: str,
    category: str = "umum",
    polarity: str = "neutral",
    importance: float = 0.7,
    source: str = "distiller",
    session_id: str = "web_default",
) -> Optional[Dict[str, Any]]:
    """Menyimpan atau memperkuat fakta permanen pengguna ke tabel `long_term_facts`.

    Tahan terhadap retensi otomatis 7 hari, terindeks FTS5 otomatis lewat trigger,
    dan melakukan deduplikasi berbasis kunci ternormalisasi.
    """
    clean_text = re.sub(r"\s+", " ", (fact_text or "")).strip()[:280]
    if len(clean_text) < 6:
        return None

    cat = (category or "umum").strip().lower()
    if cat not in VALID_FACT_CATEGORIES:
        cat = "umum"

    pol = (polarity or "neutral").strip().lower()
    if pol not in VALID_FACT_POLARITIES:
        pol = "neutral"

    try:
        imp = max(0.1, min(1.0, float(importance)))
    except Exception:
        imp = 0.7

    fact_key = _make_fact_key(cat, clean_text)

    with get_chat_db() as con:
        existing = con.execute(
            "SELECT id, fact_text, importance, mention_count FROM long_term_facts WHERE fact_key = ?",
            (fact_key,),
        ).fetchone()
        if existing:
            fid = int(existing["id"])
            new_imp = min(1.0, max(float(existing["importance"] or 0.7), imp) + 0.04)
            new_mentions = int(existing["mention_count"] or 1) + 1
            best_text = clean_text if len(clean_text) >= len(existing["fact_text"] or "") else existing["fact_text"]
            con.execute(
                """
                UPDATE long_term_facts
                SET fact_text = ?, polarity = ?, importance = ?, mention_count = ?, last_reinforced = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (best_text, pol, round(new_imp, 3), new_mentions, fid),
            )
        else:
            cur = con.execute(
                """
                INSERT INTO long_term_facts
                    (fact_key, category, fact_text, polarity, importance, source, session_id, mention_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (fact_key, cat, clean_text, pol, round(imp, 3), source, session_id),
            )
            fid = int(cur.lastrowid)
        con.commit()
        row = con.execute("SELECT * FROM long_term_facts WHERE id = ?", (fid,)).fetchone()
        return dict(row) if row else None


def get_long_term_facts(category: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
    """Mengambil daftar fakta permanen terbaru/terpenting dari `long_term_facts`."""
    with get_chat_db() as con:
        if category:
            rows = con.execute(
                """
                SELECT id, fact_key, category, fact_text, polarity, importance, source,
                       mention_count, created_at, last_reinforced
                FROM long_term_facts
                WHERE category = ?
                ORDER BY importance DESC, last_reinforced DESC, id DESC
                LIMIT ?
                """,
                (category.strip().lower(), limit),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT id, fact_key, category, fact_text, polarity, importance, source,
                       mention_count, created_at, last_reinforced
                FROM long_term_facts
                ORDER BY importance DESC, last_reinforced DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def delete_long_term_fact(fact_id: int) -> bool:
    """Menghapus satu fakta permanen berdasarkan ID (otomatis membersihkan indeks FTS5 via trigger)."""
    with get_chat_db() as con:
        cur = con.execute("DELETE FROM long_term_facts WHERE id = ?", (int(fact_id),))
        con.commit()
        return cur.rowcount > 0


def search_long_term_facts(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Mencari fakta permanen di `long_term_facts` via Hybrid Search (FTS5 + TF-IDF Cosine + Importance)."""
    if not query or len(query.strip()) < 2:
        return []

    fts_query = build_expanded_fts_query(query, prefix_match=True, max_terms=14)
    fts_ranks: Dict[int, int] = {}
    candidates_by_id: Dict[int, Dict[str, Any]] = {}
    extra_weights: Dict[int, float] = {}

    with get_chat_db() as con:
        if fts_query:
            try:
                rows = con.execute(
                    """
                    SELECT f.id, f.fact_key, f.category, f.fact_text, f.polarity,
                           f.importance, f.source, f.mention_count, f.created_at, f.last_reinforced
                    FROM long_term_facts_fts fts
                    JOIN long_term_facts f ON f.id = fts.fact_id
                    WHERE long_term_facts_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, max(limit * 4, 24)),
                ).fetchall()
                for rank_pos, r in enumerate(rows, start=1):
                    fid = int(r["id"])
                    fts_ranks[fid] = rank_pos
                    d = dict(r)
                    d["_search_text"] = f"{r['category']} {r['fact_text']}"
                    candidates_by_id[fid] = d
                    extra_weights[fid] = 0.75 + 0.5 * float(r["importance"] or 0.7)
            except Exception as e:
                print(f"[LongTermFacts] FTS5 error ({query}): {e}")

        try:
            all_rows = con.execute(
                """
                SELECT id, fact_key, category, fact_text, polarity, importance,
                       source, mention_count, created_at, last_reinforced
                FROM long_term_facts
                ORDER BY importance DESC, last_reinforced DESC
                LIMIT 300
                """
            ).fetchall()
            for r in all_rows:
                fid = int(r["id"])
                if fid not in candidates_by_id:
                    d = dict(r)
                    d["_search_text"] = f"{r['category']} {r['fact_text']}"
                    candidates_by_id[fid] = d
                    extra_weights[fid] = 0.75 + 0.5 * float(r["importance"] or 0.7)
        except Exception as e:
            print(f"[LongTermFacts] Candidate load error: {e}")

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
    for item in ranked:
        item.pop("_search_text", None)
    return ranked


def get_expiring_messages(days: int = 7, limit: int = 160) -> List[Dict[str, Any]]:
    """Mengambil pesan platform privat PC yang akan kedaluwarsa (> `days` hari) sebelum dihapus retensi."""
    days = max(1, int(days))
    with get_chat_db() as con:
        rows = con.execute(
            """
            SELECT m.id, m.session_id, m.role, m.content, m.created_at,
                   COALESCE(s.platform, 'web') as platform
            FROM messages m
            LEFT JOIN sessions s ON s.session_id = m.session_id
            WHERE m.created_at < datetime('now', ?)
              AND LOWER(COALESCE(s.platform, 'web')) IN ('web', 'desktop', 'game_watcher')
              AND m.session_id NOT LIKE 'discord_%'
              AND m.session_id NOT LIKE 'youtube_%'
            ORDER BY m.created_at ASC, m.id ASC
            LIMIT ?
            """,
            (f"-{days} days", limit),
        ).fetchall()
        return [dict(r) for r in rows]


# -------------------------------------------------------------
# RETENSI DATABASE OTOMATIS & CLEANUP BERKAS SEMENTARA
# -------------------------------------------------------------
def cleanup_old_database_data(
    days: int = 7,
    distill_before_delete: bool = True,
    distiller_fn: Optional[Callable[[List[Dict[str, Any]]], int]] = None,
) -> Dict[str, int]:
    """Menghapus otomatis data obrolan dan berkas database/fisik yang lebih dari `days` hari (default: 7 hari).

    FASE 2 — ANTI-AMNESIA:
    Sebelum baris `messages` lama dihapus, jalankan Pre-Retention Batch Distiller untuk
    mengekstrak fakta permanen ke `long_term_facts` agar Mooie tidak melupakan hal penting
    setelah lewat 7 hari.
    """
    days = max(1, int(days))
    stats = {"messages": 0, "session_states": 0, "files": 0, "temp_files": 0, "distilled_facts": 0}

    # 0. Pre-Retention Batch Distiller: selamatkan fakta permanen dari pesan yang akan dihapus
    if distill_before_delete:
        try:
            expiring = get_expiring_messages(days=days, limit=180)
            if expiring:
                if distiller_fn is not None:
                    stats["distilled_facts"] = int(distiller_fn(expiring) or 0)
                else:
                    from modules.memory import distill_messages_to_long_term_facts
                    stats["distilled_facts"] = int(distill_messages_to_long_term_facts(expiring) or 0)
        except Exception as e:
            print(f"[Pre-Retention Distiller Warning] {e}")

    # 1. Bersihkan chat.db (pesan dan status sesi yang lebih tua dari batas hari)
    try:
        with get_chat_db() as con:
            cur = con.execute("DELETE FROM messages WHERE created_at < datetime('now', ?)", (f"-{days} days",))
            stats["messages"] = cur.rowcount
            cur_st = con.execute("DELETE FROM session_states WHERE updated_at < datetime('now', ?)", (f"-{days} days",))
            stats["session_states"] = cur_st.rowcount
            con.commit()
    except Exception as e:
        print(f"[Retention Error] chat.db: {e}")

    # 2. Bersihkan files.db dan berkas fisik terkait di storage/ yang lebih tua dari batas hari
    try:
        with get_files_db() as con:
            rows = con.execute(
                "SELECT id, stored_path FROM files WHERE created_at < datetime('now', ?)",
                (f"-{days} days",),
            ).fetchall()
            for r in rows:
                try:
                    if os.path.exists(r["stored_path"]):
                        os.remove(r["stored_path"])
                except Exception:
                    pass
                con.execute("DELETE FROM files WHERE id = ?", (r["id"],))
            stats["files"] = len(rows)
            con.commit()
    except Exception as e:
        print(f"[Retention Error] files.db: {e}")

    # 3. Bersihkan berkas sementara di storage/temp/ yang lebih tua dari 24 jam
    try:
        temp_dir = STORAGE_SUBDIRS.get("temp")
        if temp_dir and os.path.exists(temp_dir):
            now = time.time()
            cnt = 0
            for fname in os.listdir(temp_dir):
                fpath = os.path.join(temp_dir, fname)
                if os.path.isfile(fpath) and (now - os.path.getmtime(fpath) > 86400):
                    try:
                        os.remove(fpath)
                        cnt += 1
                    except Exception:
                        pass
            stats["temp_files"] = cnt
    except Exception as e:
        print(f"[Retention Error] temp: {e}")

    if stats["messages"] > 0 or stats["files"] > 0 or stats["temp_files"] > 0 or stats["distilled_facts"] > 0:
        print(
            f"[Auto-Retention {days} Hari] Disuling: {stats['distilled_facts']} fakta permanen | "
            f"Dibersihkan: {stats['messages']} pesan lama, {stats['files']} berkas lama, {stats['temp_files']} berkas temp."
        )

    return stats


def cleanup_temp_files(max_age_seconds: int = 86400):
    """Membersihkan berkas sementara dan menjalankan retensi data."""
    cleanup_old_database_data(days=7)


# Alias kompatibilitas
load_memory_cache = get_recent_files_memory
clear_cache = clear_files_database
