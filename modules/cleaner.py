"""Pembersih teks untuk suara TTS (Fitur 6).

Tujuan: suara Mooie hanya membaca kata-kata bermakna — TIDAK mengeja
tanda baca (koma, titik, petik, kurung, slash, dll), markdown, checklist,
simbol, atau emoji.
"""
import re
import time
from typing import List, Optional, Tuple

try:
    from modules.config import ALLOW_USER_NAME_MENTION, USER_FILTER_NAMES, USER_NAME
except ImportError:
    ALLOW_USER_NAME_MENTION = False
    USER_NAME = ""
    USER_FILTER_NAMES = []

# Rentang emoji unicode
_EMOJI_PATTERN = re.compile(
    "["
    + chr(0x1F000) + "-" + chr(0x1FAFF)
    + chr(0x2600) + "-" + chr(0x27BF)
    + chr(0xFE00) + "-" + chr(0xFE0F)
    + chr(0x200B) + chr(0x200D)
    + "]+",
    flags=re.UNICODE,
)

VALID_MOTION_TAGS = {
    "wave",
    "playful",
    "manja",
    "pout",
    "shy",
    "excited",
    "thinking",
    "explain",
    "surprised",
    "greeting",
    "yay",
    "determined",
    "embarrassed",
    "awkward",
    "hold_hands",
    "sad",
    "angry",
    "hide_face",
    "talk",
}


def extract_motion_tag(text: str) -> Tuple[str, str]:
    """Mengekstrak tag [motion: ...] dari teks respon AI.

    Returns:
        (clean_text, motion_tag)
        - clean_text: Teks yang sudah dibersihkan dari tag [motion: ...]
        - motion_tag: Nama gerakan yang terstandarisasi ('wave', 'playful', 'manja', dll)
    """
    if not text:
        return "", "talk"

    match = re.search(r"\[motion:\s*([a-zA-Z_\-]+)\]", text, flags=re.IGNORECASE)
    if match:
        raw_tag = match.group(1).lower().strip()
        # Normalisasi variasi nama tag
        if raw_tag in {"cegil", "banyak_tingkah", "playful", "usil", "goda"}:
            tag = "playful"
        elif raw_tag in {"wave", "menyapa", "salam", "halo", "hai", "dadah"}:
            tag = "wave"
        elif raw_tag in {"manja", "merapat", "kangen"}:
            tag = "manja"
        elif raw_tag in {"pout", "merajuk", "ngambek", "cemberut"}:
            tag = "pout"
        elif raw_tag in {"shy", "malu", "tersipu"}:
            tag = "shy"
        elif raw_tag in {"excited", "heboh", "antusias", "gembira"}:
            tag = "excited"
        elif raw_tag in {"thinking", "mikir", "berpikir"}:
            tag = "thinking"
        elif raw_tag in {"explain", "menjelaskan", "tutorial"}:
            tag = "explain"
        elif raw_tag in {"surprised", "kaget"}:
            tag = "surprised"
        elif raw_tag in {"greeting", "salam_kenal", "selamat_datang"}:
            tag = "greeting"
        elif raw_tag in {"yay", "hore", "yeay", "menang"}:
            tag = "yay"
        elif raw_tag in {"determined", "semangat", "tekad", "pasti_bisa"}:
            tag = "determined"
        elif raw_tag in {"embarrassed", "malu_banget", "canggung_malu"}:
            tag = "embarrassed"
        elif raw_tag in {"awkward", "canggung", "salah_tingkah"}:
            tag = "awkward"
        elif raw_tag in {"hold_hands", "ulur_tangan", "menawarkan", "tolong_dong"}:
            tag = "hold_hands"
        elif raw_tag in {"sad", "sedih", "murung", "kecewa"}:
            tag = "sad"
        elif raw_tag in {"angry", "marah", "kesal", "sebel"}:
            tag = "angry"
        elif raw_tag in {"hide_face", "tutup_muka", "malu_berat"}:
            tag = "hide_face"
        elif raw_tag in VALID_MOTION_TAGS:
            tag = raw_tag
        else:
            tag = "talk"

        clean_text = re.sub(r"\[motion:\s*[a-zA-Z_\-]+\]", "", text, flags=re.IGNORECASE).strip()
        return clean_text, tag

    # Fallback cerdas: Jika AI lupa menyertakan tag, deteksi berdasarkan kata kunci
    text_lower = text.lower()
    if any(k in text_lower for k in ["halo", "hai", "selamat pagi", "selamat siang", "selamat malam", "dadah", "sampai jumpa", "salam"]):
        tag = "wave"
    elif any(k in text_lower for k in ["kaget", "astaga", "waduh", "seriusan", "hah", "masa sih"]):
        tag = "surprised"
    elif any(k in text_lower for k in ["ngambek", "merajuk", "ih kamu", "huh", "sebel", "cemberut"]):
        tag = "pout"
    elif any(k in text_lower for k in ["tersipu", "malu", "bisa aja kamu", "ah kamu"]):
        tag = "shy"
    elif any(k in text_lower for k in ["hore", "yeay", "mantap", "hebat", "keren banget", "asyik", "seru"]):
        tag = "excited"
    elif any(k in text_lower for k in ["hmm", "sebentar", "coba kupikir", "mikir", "menurutku"]):
        tag = "thinking"
    elif any(k in text_lower for k in ["rute", "jadwal", "langkah", "berikut adalah", "caranya", "tutorial", "ringkasan"]):
        tag = "explain"
    elif any(k in text_lower for k in ["kangen", "temenin", "jangan pergi", "mau sama kamu", "manja"]):
        tag = "manja"
    elif any(k in text_lower for k in ["iseng", "usil", "jail", "canda", "goda", "hehe", "hihi"]):
        tag = "playful"
    elif any(k in text_lower for k in ["pasti bisa", "ayo kita", "jangan menyerah", "tetap semangat", "kita pasti"]):
        tag = "determined"
    elif any(k in text_lower for k in ["selamat datang", "senang bertemu", "perkenalkan diri"]):
        tag = "greeting"
    elif any(k in text_lower for k in ["tolong dong", "boleh minta tolong", "bisa bantu aku"]):
        tag = "hold_hands"
    else:
        tag = "talk"

    return text.strip(), tag


# -------------------------------------------------------------
# DAFTAR TAG EMOSI, NADA & EFEK SUARA RESMI FISH AUDIO (S2.1/S2)
# Sumber: Dokumentasi Resmi Fish Audio (Basic Emotions & Tone Markers)
# -------------------------------------------------------------
# 1. Emotional Tone, Tone Markers & Audio Effects (Format Kurung Siku [...])
FISH_BRACKET_TAGS = {
    # 24 Basic Emotions Resmi Fish Audio (Image 2)
    "happy", "sad", "angry", "excited", "calm", "nervous", "confident",
    "surprised", "satisfied", "delighted", "scared", "worried", "upset",
    "frustrated", "depressed", "empathetic", "embarrassed", "disgusted",
    "moved", "proud", "relaxed", "grateful", "curious", "sarcastic",

    # Tone Markers & Delivery Resmi (Image 1)
    "in a hurry tone", "shouting", "screaming", "whispering", "soft tone",
    "emphasis", "soft", "breathy",

    # Audio Effects & Human Vocalizations
    "laughing", "chuckling", "giggle", "giggles", "moaning", "clear throat",
    "sobbing", "crying loudly", "sighing", "panting", "groaning",
    "crowd laughing", "background laughter", "audience laughing",
    "pause", "long pause", "gasp",

    # Nuansa Emosi Tambahan Model Fish Speech
    "joyful", "disapproving", "amused", "astonished", "comforting",
    "hesitating", "anxious", "hysterical", "panicked", "furious",
    "reluctant", "keen", "interested", "confused", "serious",
    "sincere", "painful", "awkward", "denying",
}

# 2. Emotions, Tone & Special Markers (Format Kurung Bulat (...)) untuk Backward-Compatibility
FISH_PAREN_TAGS = {
    # Emotions
    "angry", "sad", "disdainful", "excited", "surprised", "satisfied",
    "unhappy", "anxious", "hysterical", "delighted", "scared", "worried",
    "indifferent", "upset", "impatient", "nervous", "guilty", "scornful",
    "frustrated", "depressed", "panicked", "furious", "empathetic",
    "embarrassed", "reluctant", "disgusted", "keen", "moved", "proud",
    "relaxed", "grateful", "confident", "interested", "curious", "confused",
    "joyful", "disapproving", "negative", "denying", "astonished", "serious",
    "sarcastic", "conciliative", "comforting", "sincere", "sneering",
    "hesitating", "yielding", "painful", "awkward", "amused",
    # Tone
    "in a hurry tone", "shouting", "screaming", "whispering", "soft tone",
    # Special
    "laughing", "chuckling", "sobbing", "crying loudly", "sighing", "panting",
    "groaning", "crowd laughing", "background laughter", "audience laughing",
}

# Regex untuk mendeteksi semua tag kurung siku Fish Audio (kecuali [motion: ...])
FISH_BRACKET_TAG_REGEX = re.compile(r"\[(?!\s*motion:)([a-zA-Z\s\-]{2,30})\]", re.IGNORECASE)

# Regex untuk mendeteksi tag kurung bulat resmi Fish Audio (backward-compatibility)
_PAREN_PATTERN = "|".join(re.escape(t) for t in sorted(FISH_PAREN_TAGS, key=len, reverse=True))
FISH_PAREN_TAG_REGEX = re.compile(rf"\(\s*({_PAREN_PATTERN})\s*\)", re.IGNORECASE)

# Regex untuk mendeteksi penawaran berkas dokumen rangkuman Word (.docx)
DOCX_SUMMARY_OFFER_REGEX = re.compile(
    r"(?i)(?:\r?\n\s*)*[\(\*]*\s*(?:kalau|jika)\s+kamu\s+butuh\s+rangkuman\s+ini\s+dalam\s+bentuk\s+berkas\s+word[\s\S]*?buatkan[^\n\*\)]*[\)\*]*",
    re.IGNORECASE,
)


def strip_hehe_laughter(text: str) -> str:
    """Menghilangkan kata tawa 'hehe' dan variasinya (-hehe, hehe~, hehehe, Hehe, dll)
    tanpa merusak tanda baca penutup kalimat atau struktur teks.
    """
    if not text:
        return ""
    # 1. Awalan: di awal string, setelah tag, atau setelah tanda baca akhir (. ! ? \n ] ))
    t = re.sub(r"(?i)(^|(?<=[.!?\n\]\)]))\s*[\-~]*\s*\bhe(?:he)+[a-z~]*\s*[,.\-!?:~]*\s*", r"\1 ", text)
    # 2. Tengah/Akhiran: hapus kata hehe mandiri (termasuk -hehe, hehe~, hehehe)
    t = re.sub(r"(?i)\s*[\-~]*\s*\bhe(?:he)+[a-z~]*\s*", " ", t)
    # 3. Rapikan koma ganda / tanda baca berlebih di awal (tanpa merusak enter/newline)
    t = re.sub(r"[^\S\n]*,[^\S\n]*,+", ",", t)
    t = re.sub(r"^\s*[,.\-!?:~]+\s*", "", t)
    t = re.sub(r"[^\S\n]+([,.!?~])", r"\1", t)
    return t


# Backward-compatibility alias
FISH_TAG_REGEX = FISH_BRACKET_TAG_REGEX

INTENSE_EMOTIONS = {"[upset]", "[frustrated]", "[angry]", "[sad]", "[depressed]", "[crying]", "[screaming]"}
GREETING_WORDS = ["halo", "hai", "selamat pagi", "selamat siang", "selamat sore", "selamat malam", "pagi", "siang", "sore", "malam", "eh"]

# Pemetaan tag gerakan 3D VRM avatar ke emosi vokal resmi Fish Audio (Format Kurung Siku [...])
MOTION_TO_EMOTION = {
    "excited": "[excited]",
    "yay": "[happy]",
    "determined": "[confident]",
    "playful": "[delighted]",
    "greeting": "[happy]",
    "wave": "[happy]",
    "manja": "[soft tone]",
    "shy": "[soft tone]",
    "embarrassed": "[embarrassed]",
    "pout": "[upset]",
    "awkward": "[nervous]",
    "thinking": "[curious]",
    "explain": "[calm]",
    "surprised": "[surprised]",
    "hold_hands": "[grateful]",
    "talk": "[cheerful]",
}


def sanitize_user_name(text: str, allow_mention: bool = None, custom_name: str = None) -> str:
    """Menyaring nama asli pengguna atau panggilan 'User' agar privasi terjaga 100%.
    - Jika allow_mention False: Mooie hanya memanggil 'kamu' dan sapaan nama dibersihkan.
    - Menghilangkan pola seperti 'Halo Ari,' -> 'Halo,' dan 'Ari,' -> '' serta 'ke Ari' -> 'ke kamu'.
    """
    if not text:
        return ""

    if allow_mention is None:
        allow_mention = ALLOW_USER_NAME_MENTION
    if custom_name is None:
        custom_name = USER_NAME

    if allow_mention:
        return text

    names_to_filter = [n.strip() for n in USER_FILTER_NAMES if n and n.strip()]
    if custom_name and custom_name.strip():
        clean_custom = custom_name.strip()
        if clean_custom not in names_to_filter:
            names_to_filter.append(clean_custom)
        first_token = clean_custom.split()[0]
        if len(first_token) >= 2 and first_token not in names_to_filter:
            names_to_filter.append(first_token)
    # Urutkan dari yang terpanjang agar nama lengkap disaring sebelum nama depan
    names_to_filter.sort(key=len, reverse=True)

    t = text
    for n in names_to_filter:
        pattern = re.escape(n)
        # Sapaan: Halo <Nama> / Hai <Nama Lengkap> -> Halo / Hai
        t = re.sub(rf"(?i)\b(halo|hai|selamat pagi|selamat siang|selamat sore|selamat malam|pagi|siang|sore|malam|eh)\s+{pattern}\b", r"\1", t)
        # Koma nama: , <Nama> -> ''
        t = re.sub(rf"(?i),\s*{pattern}\b", "", t)
        # Nama koma di awal atau tengah: <Nama>, -> ''
        t = re.sub(rf"(?i)\b{pattern}\s*,\s*", "", t)
        # Sisanya ganti jadi 'kamu'
        t = re.sub(rf"(?i)\b{pattern}\b", "kamu", t)

    # Filter sebutan 'User' jika dipanggil seperti nama
    t = re.sub(r"(?i)\b(halo|hai|selamat [a-z]+|pagi|siang|sore|malam|eh)\s+User\b", r"\1", t)
    t = re.sub(r"(?i),\s*User\b", "", t)
    t = re.sub(r"(?i)\bUser\s*,\s*", "", t)
    t = re.sub(r"(?i)\bUser\b", "kamu", t)

    # Rapikan koma ganda & spasi horizontal (tetap mempertahankan baris baru / enter)
    t = re.sub(r"[^\S\n]*,[^\S\n]*,+", ",", t)
    t = re.sub(r"^\s*[,.\-!?:~]+\s*", "", t)
    t = re.sub(r"[^\S\n]+([,.!?~])", r"\1", t)
    t = re.sub(r"[^\S\n]+", " ", t)
    t = re.sub(r"[^\S\n]*\n[^\S\n]*", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()

    # Pastikan huruf pertama string tetap kapital jika nama di awal dihilangkan
    t = re.sub(r"^([a-z])", lambda m: m.group(1).upper(), t)
    return t


def clean_for_display(text: str, preserve_markdown: bool = True) -> str:
    """Membersihkan teks khusus untuk balon dialog Desktop Pet dan visual tampilan:
    - Menghilangkan tag avatar [motion: ...]
    - Menghilangkan tag resmi Fish Audio kurung siku [...] ([soft], [pause], [emphasis], dll)
    - Menghilangkan tag resmi Fish Audio kurung bulat (...) ((joyful), (relaxed), dll)
    - Membuka tag XML <emphasis>kata</emphasis> menjadi kata polos tanpa kode
    - Mempertahankan struktur paragraf dan markdown (judul ##, poin -, bold **) bila preserve_markdown=True
    - Menghilangkan penawaran rangkuman berkas Word (.docx) yang repetitif
    - Menghilangkan kata tawa 'hehe' dan variasinya agar tampilan bersih & dewasa
    """
    if not text:
        return ""

    # Hapus boilerplate penawaran dokumen Word jika ada
    t = DOCX_SUMMARY_OFFER_REGEX.sub(" ", text)

    # Hapus motion tag & action tag & goal tag & evidence tag
    t = re.sub(r"\[motion:\s*[a-zA-Z_\-]+\]", " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\[combat_plan\].*?\[/combat_plan\]", " ", t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r"\[action:\s*[^\]]+\]", " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\[(?:goal|goal_reached|evidence|observe|tool):\s*[^\]]+\]", " ", t, flags=re.IGNORECASE)
    # Buka emphasis tag jika ada menjadi kata aslinya
    t = re.sub(r"<emphasis(?:\s+[^>]*)?>(.*?)</emphasis>", r"\1", t, flags=re.IGNORECASE)
    # Hapus semua tag kurung siku Fish Audio
    t = FISH_BRACKET_TAG_REGEX.sub(" ", t)
    # Hapus semua tag kurung bulat Fish Audio
    t = FISH_PAREN_TAG_REGEX.sub(" ", t)
    
    # Jika tidak mempertahankan markdown, lucuti bold & italic
    if not preserve_markdown:
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
        t = re.sub(r"\*([^*]+)\*", r"\1", t)
        t = re.sub(r"__([^_]+)__", r"\1", t)
        t = re.sub(r"_([^_]+)_", r"\1", t)

    # Hapus emoji unicode dan simbol bintang
    t = _EMOJI_PATTERN.sub(" ", t)
    t = re.sub(r"[✨🌟⭐]+", " ", t)

    # Bersihkan kata tawa 'hehe' dan variasinya
    t = strip_hehe_laughter(t)

    # Bersihkan konfirmasi robotik janggal
    t_lower = t.lower().strip()
    if t_lower in {"baik", "baiklah", "baik.", "baik!", "baik~"}:
        return ""
    t = re.sub(r"(?i)\s+baik(?:lah)?\s*[\.!?]*\s*$", "", t).strip()

    # Bersihkan kata panggilan klise 'bestie' jika tidak sengaja muncul
    t = re.sub(r"(?i)\b,\s*bestie(?:e+)?\b", "", t)
    t = re.sub(r"(?i)\bbestie(?:e+)?\s*,\s*", "", t)
    t = re.sub(r"(?i)\bbestie(?:e+)?\b", "", t)

    # Rapikan spasi sebelum koma, titik, tanda tanya, tanda seru pada baris yang sama
    t = re.sub(r"[^\S\n]+([,.!?~])", r"\1", t)
    # Rapikan spasi horizontal (tanpa merusak baris baru / enter paragraf)
    t = re.sub(r"[^\S\n]+", " ", t)
    # Rapikan baris kosong berlebih (maksimal 2 baris baru berturut-turut)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()

    # Pastikan huruf pertama kalimat tetap berhuruf besar (kapital) setelah hehe dibuang
    t = re.sub(r"(^|[.!?\n]\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)

    # Bersihkan nama asli pengguna jika privasi aktif (100% aman)
    t = sanitize_user_name(t)
    return t


def clean_for_tts(text: str) -> str:
    """Membersihkan teks agar dibaca layaknya manusia berbicara tanpa artefak:
    - Menghilangkan tag [motion: ...] avatar 3D.
    - Menghilangkan kalimat penawaran berkas Word (.docx).
    - Menghilangkan kata tawa 'hehe' dan variasinya agar suara TTS tidak mengucapkan kata hehe yang kaku.
    - Mengonversi format tidak baku <emphasis>kata</emphasis> menjadi kata alami (bebas karakter < >).
    - MEMPERTAHANKAN seluruh markup resmi Fish Audio:
      * Emotional Tone & Audio Effects kurung siku: [soft], [whispering], [breathy], [excited], [emphasis], [pause], [sighing], [laughing], dll
      * Emotions, Tone & Special kurung bulat: (joyful), (relaxed), (curious), (amused), (astonished), (comforting), (soft tone), dll
    - Mengonversi simbol seperti '/' menjadi 'atau', '&' menjadi 'dan', 'dll.' menjadi 'dan lain-lain'.
    - Mempertahankan koma (,), titik (.), tanda tanya (?), dan tanda seru (!)
      sebagai jeda nafas serta intonasi nada alami (pitch prosody).
    """
    if not text:
        return ""

    # 0. Hapus tag [motion: ...] avatar 3D dan game controller tag agar tidak dibaca oleh TTS
    text = re.sub(r"\[motion:\s*[a-zA-Z_\-]+\]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\[combat_plan\].*?\[/combat_plan\]", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"\[action:\s*[^\]]+\]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\[(?:goal|goal_reached|evidence|observe|tool):\s*[^\]]+\]", " ", text, flags=re.IGNORECASE)

    # 0a. Hapus boilerplate penawaran dokumen Word jika ada
    text = DOCX_SUMMARY_OFFER_REGEX.sub(" ", text)

    # 0b. Hapus kata tawa 'hehe' dan variasinya dari suara TTS
    text = strip_hehe_laughter(text)

    # 0c. Hapus kata panggilan 'bestie' agar tidak disuarakan oleh TTS
    text = re.sub(r"(?i)\b,\s*bestie(?:e+)?\b", " ", text)
    text = re.sub(r"(?i)\bbestie(?:e+)?\s*,\s*", " ", text)
    text = re.sub(r"(?i)\bbestie(?:e+)?\b", " ", text)

    # 0c2. Bersihkan nama asli pengguna jika privasi aktif agar TTS tidak mengucapkan nama asli
    text = sanitize_user_name(text)

    # 0d. Hapus tautan URL utuh agar TTS tidak mengeja URL
    text = re.sub(r"\b(?:https?://|www\.)\S+", " ", text, flags=re.IGNORECASE)

    # 0e. Hapus kurung sudut <emphasis>kata</emphasis> menjadi kata polos agar vocoder tidak glitch
    text = re.sub(r"<emphasis(?:\s+[^>]*)?>(.*?)</emphasis>", r"\1", text, flags=re.IGNORECASE)

    # 0f. Amankan tag kurung siku [...] dan kurung bulat (...) Fish Audio dengan placeholder
    protected_tags = []

    def _protect_bracket(m):
        idx = len(protected_tags)
        tag_content = m.group(1).strip().lower()
        protected_tags.append(f"[{tag_content}]")
        return f" XFISHBRK{idx}X "

    text = FISH_BRACKET_TAG_REGEX.sub(_protect_bracket, text)

    def _protect_paren(m):
        idx = len(protected_tags)
        tag_content = m.group(1).strip().lower()
        protected_tags.append(f"({tag_content})")
        return f" XFISHPAR{idx}X "

    text = FISH_PAREN_TAG_REGEX.sub(_protect_paren, text)

    # 1. Hapus code blocks ```...``` dan inline code `...`
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # 2. Ganti simbol yang sering dieja harfiah menjadi kata penghubung alami
    text = re.sub(r"\s*/\s*", " atau ", text)
    text = re.sub(r"\s*&\s*", " dan ", text)
    text = re.sub(r"\s*%\s*", " persen ", text)
    text = re.sub(r"\bdll\.?\b", "dan lain lain", text, flags=re.IGNORECASE)
    text = re.sub(r"\bdsb\.?\b", "dan sebagainya", text, flags=re.IGNORECASE)
    # 3. Hapus markdown bold, italic, links, header
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    text = re.sub(r"_([^_]+)_", r"\1", text)
    text = re.sub(r"^\s*#+\s*", " ", text, flags=re.MULTILINE)
    # 4. Hapus bullet list (- poin) dan numbering (1. langkah)
    text = re.sub(r"^\s*[-*+•]\s*", " ", text, flags=re.MULTILINE)
    text = re.sub(r"\b\d+[\.\)]\s*", " ", text)
    # 5. Hapus simbol status/checklist & ikon visual (hindari menghapus placeholder)
    text = re.sub(r"[\u2705\u274c\u2714\u2716\u2713\u2717\u2022\u2605\u2606\u2b55|~\\^=#@*<>]+", " ", text)
    # 6. Hapus tanda baca visual yang dilarang dibaca kata-katanya
    text = re.sub(r"[\"'`()\[\]{}\\\;&]", " ", text)
    # 7. Titik dua dan dash pemisah klausa diubah jadi koma agar menjadi jeda nafas wajar,
    # TETAPI pertahankan tanda hubung pada kata ulang (misal teman-teman, jalan-jalan)
    text = re.sub(r"\s*:\s*", ", ", text)
    text = re.sub(r"\s+[-–—]+\s+", ", ", text)
    text = re.sub(r"[-–—]{2,}", ", ", text)
    text = re.sub(r"(?<![a-zA-Z0-9])[-–—]+|[-–—]+(?![a-zA-Z0-9])", " ", text)
    # 8. Hapus sisa emoji unicode
    text = _EMOJI_PATTERN.sub(" ", text)

    # 9. Kembalikan tag emosi Fish Audio resmi ke posisi aslinya
    for i, tag in enumerate(protected_tags):
        text = text.replace(f"XFISHBRK{i}X", tag).replace(f"XFISHPAR{i}X", tag)

    # 10. Rapikan tanda baca untuk intonasi prosody Fish Audio yang alami & mulus:
    # Hilangkan titik beruntun sebelum/sesudah tanda tanya atau tanda seru
    text = re.sub(r"([!?])\.+", r"\1", text)
    text = re.sub(r"\.+([!?])", r"\1", text)
    # Ellipsis di akhir kalimat diubah menjadi titik tunggal (menghilangkan dead air hening)
    text = re.sub(r"\.{2,}\s*$", ".", text)
    # Ellipsis di tengah kalimat diubah menjadi jeda nafas koma lembut
    text = re.sub(r"\.{2,}\s*", ", ", text)
    # Bersihkan koma berulang atau koma yang menempel ke tanda tanya/seru
    text = re.sub(r"([!?])\s*,+", r"\1", text)
    text = re.sub(r",+\s*([!?])", r"\1", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r",+", ",", text)
    text = re.sub(r"([,.!?])(?=[^\s,.!?])", r"\1 ", text)

    # 11. Bersihkan respon konfirmasi bot / robotik janggal (misal "Baik ✨" atau "Baiklah ✨")
    t_lower = text.lower().strip()
    if t_lower in {"baik", "baiklah", "baik.", "baik!", "baik ✨", "baiklah ✨", "baiklah!", "baik~"}:
        return ""
    text = re.sub(r"(?i)\s+baik(?:lah)?\s*[\.!?]*\s*[✨🌟⭐]+\s*$", "", text).strip()
    text = re.sub(r"(?i)\s+baiklah[!.]*$", "", text).strip()

    # 12. Rapikan spasi berlebih
    text = re.sub(r"\s+", " ", text).strip()
    # Pastikan huruf pertama kalimat tetap berhuruf besar (kapital) setelah hehe dibuang
    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    return text


def apply_dynamic_emotion_flow(text: str, motion_tag: str) -> str:
    """Menerapkan transisi emosi dinamis bertahap (Dynamic Emotional Transition):
    - Nada marah/merajuk ([upset], [angry], dll) TIDAK ditaruh di awal kata sapaan (misal 'Halo!').
      Sapaan dibiarkan ramah dengan jeda nafas [pause], lalu emosi ditaruh tepat di kalimat yang mulai marah.
    - Menghilangkan kesan robotik kaku dan menghasilkan prosodi vokal yang mengalir alami.
    """
    m = (motion_tag or "talk").lower()
    chosen_emotion = MOTION_TO_EMOTION.get(m, "[cheerful]")

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if not sentences:
        return f"{chosen_emotion} {text}".strip()

    first = sentences[0]
    first_lower = first.lower()
    is_greeting = any(first_lower.startswith(gw) or f" {gw}" in first_lower[:15] for gw in GREETING_WORDS)

    if len(sentences) > 1:
        if is_greeting and chosen_emotion in INTENSE_EMOTIONS:
            # Sapaan pembuka dipisahkan dengan jeda nafas wajar, emosi ditaruh di kalimat kedua
            s_rest = " ".join(sentences[1:])
            return f"{first} [pause] {chosen_emotion} {s_rest}"
        elif not is_greeting and chosen_emotion in INTENSE_EMOTIONS:
            # Seruan pembuka pendek seperti Ihh, Wah, dsb
            m_excl = re.match(r"^(ihh+|wah+|hmm+|aduh+|astaga|waduh)\b[\s,!~]*", first_lower)
            if m_excl:
                excl_len = len(m_excl.group(0))
                excl_part = first[:excl_len].rstrip(" ,!~")
                rest_first = first[excl_len:].strip()
                s1 = f"{excl_part}, [pause] {chosen_emotion} {rest_first}" if rest_first else f"{excl_part}, [pause] {chosen_emotion}"
                return f"{s1} " + " ".join(sentences[1:])
            return f"{chosen_emotion} {text}"
        else:
            return f"{chosen_emotion} {text}"
    else:
        # Hanya 1 kalimat
        if is_greeting and chosen_emotion in INTENSE_EMOTIONS:
            m_greet = re.match(r"^(halo|hai|selamat [a-z]+|eh|pagi|siang|sore|malam)\b[\s,!~]+", first_lower)
            if m_greet:
                g_len = len(m_greet.group(0))
                g_part = text[:g_len].rstrip(" ,!~")
                rest_text = text[g_len:].strip()
                if rest_text:
                    return f"{g_part}, [pause] {chosen_emotion} {rest_text}"
        elif chosen_emotion in INTENSE_EMOTIONS:
            m_excl = re.match(r"^(ihh+|wah+|hmm+|aduh+|astaga|waduh)\b[\s,!~]+", first_lower)
            if m_excl:
                e_len = len(m_excl.group(0))
                e_part = text[:e_len].rstrip(" ,!~")
                rest_text = text[e_len:].strip()
                if rest_text:
                    return f"{e_part}, [pause] {chosen_emotion} {rest_text}"

        return f"{chosen_emotion} {text}"


def normalize_existing_emotion_tags(text: str) -> str:
    """Membersihkan penempatan tag emosi dari AI agar tidak over-conditioned:
    - Menghilangkan tag bertumpuk identik (contoh: [upset] [upset] -> [upset])
    - Memperbaiki jika AI menaruh tag emosi intens tepat di depan sapaan pembuka:
      misal: '[upset] Halo! Kenapa...' -> 'Halo! [pause] [upset] Kenapa...'
    """
    t = text
    # 1. Hapus tag berurutan yang identik
    t = re.sub(r"(\[[a-zA-Z\s\-]{2,25}\])(?:\s*\1)+", r"\1", t)

    # 2. Perbaiki front-loaded intense emotion di depan sapaan pembuka
    intense_pattern = r"\[(upset|frustrated|angry|crying|sad|depressed)\]"
    m = re.match(rf"^\s*{intense_pattern}\s+(halo|hai|selamat [a-z]+|pagi|siang|sore|malam|eh)\b([,.!?~]*\s*)", t, flags=re.I)
    if m:
        tag = m.group(1).lower()
        greet = m.group(2)
        punct = m.group(3).strip() or ","
        rest = t[m.end():].strip()
        t = f"{greet}{punct} [pause] [{tag}] {rest}"

    t = re.sub(r"\s+", " ", t).strip()
    return t


def prepare_voice_text(ai_text: str, motion_tag: str = "talk") -> str:
    """Menyiapkan teks suara untuk Fish Audio TTS:
    - Bersih dari markdown, URL, emoji, karakter XML ilegal, dan privasi nama terjaga
    - Mempertahankan seluruh tag Fish Audio resmi ([soft], [pause], (joyful), (relaxed), dll)
    - Jika AI tidak menyertakan tag emosi sama sekali, petakan secara otomatis
      menggunakan alur transisi emosi dinamis bertahap (Dynamic Emotional Transition)
    """
    cleaned = clean_for_tts(ai_text)
    if not cleaned:
        return ""

    # Cek apakah sudah mengandung tag emosi resmi Fish Audio ([...] atau (...))
    has_emotion = bool(FISH_BRACKET_TAG_REGEX.search(cleaned) or FISH_PAREN_TAG_REGEX.search(cleaned))

    if has_emotion:
        cleaned = normalize_existing_emotion_tags(cleaned)
    else:
        m = (motion_tag or "talk").lower()
        now_hour = time.localtime().tm_hour
        raw_lower = (ai_text or "").lower()

        # Deteksi tawa lisan di dalam kalimat asli sebelum kata hehe dihilangkan
        if any(w in raw_lower for w in ["hehe", "hihi"]):
            chosen_emotion = "[chuckling]"
            cleaned = f"{chosen_emotion} {cleaned}"
        elif any(w in raw_lower for w in ["wkwk", "haha"]):
            chosen_emotion = "[laughing]"
            cleaned = f"{chosen_emotion} {cleaned}"
        elif (now_hour >= 23 or now_hour < 5) and m in {"talk", "shy", "manja"}:
            # Larut malam: gunakan nada suara lembut untuk obrolan santai/default
            chosen_emotion = "[soft tone]"
            cleaned = f"{chosen_emotion} {cleaned}"
        else:
            cleaned = apply_dynamic_emotion_flow(cleaned, m)

    return cleaned.strip()


class SentenceStreamSplitter:
    """Pemecah aliran token menjadi potongan kalimat lengkap secara inkremental,
    kebal terhadap singkatan (dll., dst.), angka list (1., 2.), dan elipsis (...).
    """

    _SENTENCE_END_PATTERN = re.compile(r"([.!?\n]+)(?:\s+|$)")
    _ABBREVIATIONS = {
        "dll.", "dst.", "dkk.", "misal.", "contoh.", "prof.", "dr.", "mr.", "mrs.", "vs.", "dsb."
    }

    def __init__(self):
        self.buffer = ""

    def feed(self, token: str) -> List[str]:
        out: List[str] = []
        if not token:
            return out
        self.buffer += token
        start_search_idx = 0
        while True:
            match = self._SENTENCE_END_PATTERN.search(self.buffer, start_search_idx)
            if not match:
                break

            end_idx = match.end()
            sentence = self.buffer[:end_idx].strip()
            clean_sub = re.sub(r"\[motion:[^\]]*\]", "", sentence).strip()

            # 1. Hindari pemotongan jika hanya angka list (contoh: "1." atau "2.")
            if re.match(r"^\d+\.$", clean_sub):
                start_search_idx = end_idx
                continue

            # 2. Hindari pemotongan jika berakhiran singkatan umum
            last_word = clean_sub.split()[-1].lower() if clean_sub.split() else ""
            if last_word in self._ABBREVIATIONS:
                start_search_idx = end_idx
                continue

            # 3. Hindari pemotongan jika teks bersih terlalu pendek (< 4 karakter)
            if len(clean_sub) < 4:
                start_search_idx = end_idx
                continue

            # 4. Hindari pemotongan jika tanda baca adalah elipsis yang belum selesai
            if sentence.endswith("..") and not sentence.endswith("..."):
                start_search_idx = end_idx
                continue

            out.append(sentence)
            self.buffer = self.buffer[end_idx:]
            start_search_idx = 0

        return out

    def flush(self) -> Optional[str]:
        remaining = self.buffer.strip()
        self.buffer = ""
        return remaining if remaining else None


def stream_sentence_splitter(token_stream):
    """Memecah token generator menjadi potongan kalimat lengkap begitu tanda baca akhir kalimat ditemukan,
    kebal terhadap singkatan (dll., dst.), angka berurutan (1., 2.), dan elipsis (...).
    """
    splitter = SentenceStreamSplitter()
    for token in token_stream:
        for sentence in splitter.feed(token):
            yield sentence
    tail = splitter.flush()
    if tail:
        yield tail
