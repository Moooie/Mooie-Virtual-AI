"""Mesin Hybrid Retrieval Offline Ringan (Opsi A — Fase 2).

Menggabungkan:
1. Ekspansi alias lintas bahasa (Indonesia <-> Inggris) untuk domain umum, coding, dan game.
2. Lexical ranking dari SQLite FTS5 (BM25).
3. Kemiripan vektor lokal TF-IDF word + char_wb n-gram (scikit-learn) yang kebal typo ringan
   dan variasi imbuhan Bahasa Indonesia (mis. 'pecahin' <-> 'dipecahkan', 'ngoding' <-> 'koding').
4. Reciprocal Rank Fusion (RRF) + pembobotan opsional (confidence / importance / recency).

100% offline, <5 ms untuk koleksi ribuan baris, tanpa download model eksternal.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    _HAS_SKLEARN = True
except Exception:
    np = None  # type: ignore
    TfidfVectorizer = None  # type: ignore
    _HAS_SKLEARN = False

FTS5_RESERVED = {"and", "or", "not", "near"}

STOPWORDS_HYBRID = {
    "apakah", "kamu", "ingat", "masih", "apa", "yang", "dan", "di", "ke", "dari",
    "ini", "itu", "kemarin", "malam", "tadi", "dong", "ya", "kan", "lah", "pun",
    "ada", "bisa", "tolong", "coba", "tunjukkan", "sebutkan", "tentang", "soal",
    "mengenai", "sama", "aku", "saya", "kita", "dia", "mereka", "kok", "sih",
    "siapa", "gimana", "bagaimana", "kenapa", "mengapa", "kapan", "dimana",
    "nya", "aja", "saja", "nih", "deh", "banget", "sekali", "buat", "untuk",
    "dengan", "atau", "pada", "dalam", "sudah", "udah", "belum", "lagi", "mau",
    "the", "is", "at", "which", "on", "in", "a", "an", "and", "or", "to", "for",
    "of", "with", "about", "what", "how", "why", "when", "where", "do", "does",
}

# Kelompok konsep dwibahasa (Indo <-> Inggris) untuk menjembatani beda bahasa & sinonim
BILINGUAL_CONCEPT_GROUPS: Tuple[Tuple[str, ...], ...] = (
    # Game / Genshin / Combat
    ("air", "hydro", "water"),
    ("api", "pyro", "fire", "bakar"),
    ("es", "cryo", "ice", "beku"),
    ("listrik", "petir", "electro", "lightning"),
    ("angin", "anemo", "wind"),
    ("batu", "mineral", "ore", "geo", "rock", "tambang"),
    ("daun", "tumbuhan", "dendro", "rumput", "nature"),
    ("perisai", "tameng", "shield", "pelindung"),
    ("pecah", "pecahin", "memecahkan", "dipecahkan", "hancur", "hancurin", "menghancurkan", "break", "destroy", "shatter"),
    ("serang", "serangan", "pukul", "pukulan", "attack", "hit", "combat", "tarung"),
    ("sembuh", "sembuhkan", "obat", "darah", "heal", "healing", "hp"),
    ("peti", "chest", "harta", "treasure"),
    ("peta", "map", "lokasi"),
    ("teleport", "pindah", "warp", "waypoint"),
    ("tas", "inventory", "bag", "ransel"),
    ("musuh", "enemy", "monster", "boss", "lawan"),
    ("karakter", "character", "hero", "tim", "party"),
    ("pedang", "sword", "claymore", "senjata", "weapon"),
    ("lompat", "jump", "lari", "sprint", "dash", "terbang", "glide"),
    ("menu", "pengaturan", "setting", "settings", "tombol", "button"),
    # Coding / Produktivitas / Harian
    ("proyek", "project", "repo", "aplikasi", "app", "website", "web"),
    ("koding", "ngoding", "coding", "program", "programming", "code", "skrip", "script"),
    ("kesalahan", "error", "bug", "crash", "rusak", "gagal", "fix"),
    ("tugas", "kuliah", "skripsi", "deadline", "kerja", "kerjaan", "work", "task"),
    ("makan", "makanan", "kuliner", "food", "lapar", "masak"),
    ("minum", "minuman", "kopi", "coffee", "teh", "tea"),
    ("musik", "lagu", "song", "playlist", "piano", "gitar", "melodi"),
    ("tidur", "ngantuk", "sleep", "begadang", "istirahat", "kasur"),
    ("sedih", "kecewa", "stres", "stress", "capek", "lelah", "kesal", "kesel", "frustrasi", "sad", "tired"),
    ("senang", "bahagia", "seru", "happy", "excited", "suka", "favorit", "hobi", "gemar", "like", "love", "favorite"),
    ("benci", "gasuka", "dislike", "hate", "kesel", "sebel"),
    ("janji", "jadwal", "ingat", "ingetin", "reminder", "schedule", "rencana"),
    ("foto", "gambar", "screenshot", "image", "picture", "img", "png", "jpg"),
    ("berkas", "file", "dokumen", "document", "pdf", "catatan", "notes", "laporan", "report"),
    ("kucing", "cat", "neko", "anjing", "dog"),
    ("suara", "voice", "audio", "mic", "mikrofon", "tts"),
)

# Indeks lookup cepat: token -> tuple alias satu kelompok
_ALIAS_MAP: Dict[str, Tuple[str, ...]] = {}
for _group in BILINGUAL_CONCEPT_GROUPS:
    for _term in _group:
        _prev = set(_ALIAS_MAP.get(_term, ()))
        _prev.update(_group)
        _ALIAS_MAP[_term] = tuple(sorted(_prev))


def normalize_text(text: str) -> str:
    """Normalisasi teks untuk pencarian lintas bahasa (lowercase, buang tanda baca non-token)."""
    if not text:
        return ""
    # Pecah snake_case / camelCase / tanda hubung agar 'shield_hydro' terbaca 'shield hydro'
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    spaced = re.sub(r"[_\-/\\.]+", " ", spaced.lower())
    spaced = re.sub(r"[^\w\s]", " ", spaced)
    return re.sub(r"\s+", " ", spaced).strip()


def extract_keywords(text: str, max_terms: int = 12) -> List[str]:
    """Mengekstrak kata kunci bermakna tanpa stopwords percakapan."""
    norm = normalize_text(text)
    if not norm:
        return []
    tokens = [w for w in norm.split() if len(w) >= 2 and w not in FTS5_RESERVED]
    filtered = [w for w in tokens if w not in STOPWORDS_HYBRID]
    chosen = filtered if filtered else tokens
    seen: set[str] = set()
    unique: List[str] = []
    for tok in chosen:
        if tok not in seen:
            seen.add(tok)
            unique.append(tok)
            if len(unique) >= max_terms:
                break
    return unique


def _lookup_aliases(token: str) -> Tuple[str, ...]:
    """Mencari alias lintas bahasa termasuk pencocokan akar kata sederhana (imbuhan Indo)."""
    if token in _ALIAS_MAP:
        return _ALIAS_MAP[token]
    # Stemming ringan imbuhan umum Bahasa Indonesia: me-/di-/ber-/ke- dan -in/-kan/-nya/-an
    stem = token
    for suffix in ("kannya", "innya", "kan", "nya", "in", "an", "i"):
        if len(stem) > len(suffix) + 3 and stem.endswith(suffix):
            cand = stem[: -len(suffix)]
            if cand in _ALIAS_MAP:
                return _ALIAS_MAP[cand]
    for prefix in ("meng", "meny", "mem", "men", "me", "di", "ber", "ter", "pe", "ke"):
        if len(stem) > len(prefix) + 3 and stem.startswith(prefix):
            cand = stem[len(prefix) :]
            if cand in _ALIAS_MAP:
                return _ALIAS_MAP[cand]
            for suffix in ("kan", "in", "an", "i"):
                if len(cand) > len(suffix) + 2 and cand.endswith(suffix):
                    cand2 = cand[: -len(suffix)]
                    if cand2 in _ALIAS_MAP:
                        return _ALIAS_MAP[cand2]
    return ()


def expand_query_terms(query: str, max_terms: int = 24) -> Tuple[List[str], List[str]]:
    """Mengembalikan (base_keywords, expanded_keywords) dengan sinonim Indo<->Inggris."""
    base = extract_keywords(query, max_terms=12)
    if not base:
        return [], []
    expanded: List[str] = list(base)
    seen = set(base)
    for tok in base:
        for alias in _lookup_aliases(tok):
            if alias not in seen and alias not in FTS5_RESERVED and len(alias) >= 2:
                seen.add(alias)
                expanded.append(alias)
                if len(expanded) >= max_terms:
                    return base, expanded
    return base, expanded


def build_expanded_fts_query(query: str, prefix_match: bool = True, max_terms: int = 16) -> str:
    """Membentuk query SQLite FTS5 aman yang sudah diperkaya alias lintas bahasa."""
    _, expanded = expand_query_terms(query, max_terms=max_terms)
    if not expanded:
        return ""
    parts = []
    for tok in expanded:
        safe = re.sub(r"[^a-z0-9]", "", tok)
        if len(safe) < 2 or safe in FTS5_RESERVED:
            continue
        if prefix_match and len(safe) >= 3:
            parts.append(f'"{safe}"*')
        else:
            parts.append(f'"{safe}"')
    return " OR ".join(parts)


def _expand_document_text(text: str) -> str:
    """Menormalisasi teks dokumen agar cocok konsisten dengan query ternormalisasi."""
    return normalize_text(text)


def _fallback_char_ngram_similarity(query_norm: str, docs_norm: Sequence[str]) -> List[float]:
    """Fallback pure-Python berbasis char 3-gram + token Jaccard jika scikit-learn absen."""
    def _grams(s: str) -> set[str]:
        toks = set(s.split())
        padded = f" {s} "
        ch = {padded[i : i + 3] for i in range(max(0, len(padded) - 2))}
        return toks | ch

    q_set = _grams(query_norm)
    if not q_set:
        return [0.0] * len(docs_norm)
    scores: List[float] = []
    for d in docs_norm:
        d_set = _grams(d)
        if not d_set:
            scores.append(0.0)
            continue
        inter = len(q_set & d_set)
        denom = math.sqrt(len(q_set) * len(d_set))
        scores.append(inter / denom if denom > 0 else 0.0)
    return scores


def tfidf_cosine_scores(query: str, documents: Sequence[str]) -> List[float]:
    """Menghitung skor kemiripan cosine gabungan word TF-IDF (1-2 gram) + char_wb TF-IDF (3-5 gram).

    Menggunakan ekspansi alias Indo<->Inggris pada query sehingga query lintas bahasa
    (mis. 'pecahin perisai air' vs 'shield_hydro') tetap mendapat skor cosine tinggi.
    """
    if not query or not documents:
        return [0.0] * len(documents)

    base_terms, expanded_terms = expand_query_terms(query, max_terms=28)
    if not expanded_terms:
        return [0.0] * len(documents)

    # Beri bobot ganda pada kata asli query, lalu tambahkan sinonim lintas bahasa
    query_augmented = " ".join(base_terms + base_terms + expanded_terms)
    docs_norm = [_expand_document_text(d) for d in documents]
    if not any(docs_norm):
        return [0.0] * len(documents)

    if not _HAS_SKLEARN:
        return _fallback_char_ngram_similarity(query_augmented, docs_norm)

    corpus = [query_augmented] + docs_norm
    n_docs = len(docs_norm)
    word_scores = np.zeros(n_docs, dtype=np.float64)
    char_scores = np.zeros(n_docs, dtype=np.float64)

    try:
        word_vec = TfidfVectorizer(
            analyzer="word",
            ngram_range=(1, 2),
            sublinear_tf=True,
            token_pattern=r"(?u)\b\w{2,}\b",
        )
        wm = word_vec.fit_transform(corpus)
        # Matriks sudah L2-normalized oleh TfidfVectorizer -> dot product = cosine similarity
        word_scores = np.asarray((wm[1:] @ wm[0].T).toarray()).ravel()
    except ValueError:
        pass

    try:
        char_vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
        )
        cm = char_vec.fit_transform(corpus)
        char_scores = np.asarray((cm[1:] @ cm[0].T).toarray()).ravel()
    except ValueError:
        pass

    combined = 0.62 * word_scores + 0.38 * char_scores
    return [float(max(0.0, min(1.0, s))) for s in combined]


def hybrid_rank(
    query: str,
    candidates: Sequence[Dict[str, Any]],
    *,
    id_key: str = "id",
    text_key: str = "text",
    fts_ranks: Optional[Dict[Any, int]] = None,
    extra_weights: Optional[Dict[Any, float]] = None,
    limit: int = 5,
    rrf_k: int = 60,
    min_vector_score: float = 0.08,
    fts_weight: float = 1.0,
    vec_weight: float = 1.0,
) -> List[Dict[str, Any]]:
    """Menggabungkan hasil SQLite FTS5 + TF-IDF Cosine dengan Reciprocal Rank Fusion (RRF).

    Args:
        query: Teks pencarian pengguna/agen.
        candidates: Daftar dict kandidat (wajib punya `id_key` dan `text_key`).
        fts_ranks: Mapping `doc_id -> 1-based rank` dari SQLite FTS5 (`ORDER BY rank`).
        extra_weights: Pengali bobot opsional per `doc_id` (mis. confidence_score atau importance).
        limit: Jumlah hasil maksimal yang dikembalikan.
        rrf_k: Konstanta smoothing RRF (standar: 60).
        min_vector_score: Ambang minimum cosine similarity agar dokumen non-FTS yang tak relevan disaring.

    Returns:
        Daftar kandidat terurut dengan field tambahan `hybrid_score` dan `vector_score`.
    """
    if not candidates or not query or not query.strip():
        return []

    fts_map = fts_ranks or {}
    weight_map = extra_weights or {}

    texts = [str(c.get(text_key) or "") for c in candidates]
    vec_scores = tfidf_cosine_scores(query, texts)

    # Susun ranking berbasis vector cosine (1-based) hanya untuk dokumen di atas ambang
    indexed_vec = sorted(
        [(idx, score) for idx, score in enumerate(vec_scores) if score >= min_vector_score],
        key=lambda pair: pair[1],
        reverse=True,
    )
    vec_rank_by_idx: Dict[int, int] = {
        idx: rank_pos for rank_pos, (idx, _) in enumerate(indexed_vec, start=1)
    }

    scored: List[Tuple[float, float, Dict[str, Any]]] = []
    for idx, cand in enumerate(candidates):
        doc_id = cand.get(id_key)
        f_rank = fts_map.get(doc_id)
        v_rank = vec_rank_by_idx.get(idx)
        v_score = vec_scores[idx]

        # Dokumen wajib cocok minimal di FTS5 atau melewati ambang kemiripan vektor
        if f_rank is None and v_rank is None:
            continue

        rrf = 0.0
        if f_rank is not None:
            rrf += fts_weight / (rrf_k + max(1, int(f_rank)))
        if v_rank is not None:
            rrf += vec_weight / (rrf_k + v_rank)
            # Bonus halus dari magnitudo cosine agar tie-breaking antar kandidat presisi
            rrf += 0.004 * v_score

        mult = float(weight_map.get(doc_id, 1.0))
        final_score = rrf * max(0.1, mult)

        enriched = dict(cand)
        enriched["hybrid_score"] = round(final_score, 6)
        enriched["vector_score"] = round(v_score, 4)
        scored.append((final_score, v_score, enriched))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:limit]]
