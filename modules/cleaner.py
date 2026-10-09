"""Pembersih teks untuk suara TTS (Fitur 6).

Tujuan: suara Mooie hanya membaca kata-kata bermakna — TIDAK mengeja
tanda baca (koma, titik, petik, kurung, slash, dll), markdown, checklist,
simbol, atau emoji.
"""
import re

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


def clean_for_tts(text: str) -> str:
    """Menghapus SEMUA tanda baca, simbol, markdown, dan emoji dari teks
    agar TTS hanya membaca kata-kata teks biasa."""
    if not text:
        return ""

    # 1. Hapus code blocks ```...```
    text = re.sub(r"```[\s\S]*?```", " ", text)
    # 2. Hapus inline code `...`
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # 3. Hapus markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    # 4. Hapus markdown bold/italic markers
    text = re.sub(r"(\*\*|__|\*|_)", " ", text)
    # 5. Hapus header markdown (# ...)
    text = re.sub(r"^\s*#+\s*", " ", text, flags=re.MULTILINE)
    # 6. Hapus bullets & nomor di awal baris
    text = re.sub(r"^\s*[-*+•]\s*", " ", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+[\.\)]\s*", " ", text, flags=re.MULTILINE)
    # 7. Hapus simbol status/checklist & ikon simbolis
    text = re.sub(r"[\u2705\u274c\u2714\u2716\u2713\u2717\u2022\u2605\u2606\u2b55<>|~\\^=#@]+", " ", text)
    # 8. Hapus tanda baca yang dilarang dibaca:
    #    petik (", '), kurung (), [], {}, slash / \, titik koma ;:,
    #    persen %, ampersand &, plus +=, dll.
    text = re.sub(r"[\"'`()\[\]{}\/\\;:%&+=]", " ", text)
    # 9. Strip/dash penghubung -> spasi
    text = re.sub(r"-{1,}", " ", text)
    # 10. Koma, titik, tanda tanya, tanda seru -> spasi
    #     (TTS memberi jeda natural tanpa mengeja "koma"/"titik")
    text = re.sub(r"[,.!?]+", " ", text)
    # 11. Hapus sisa emoji unicode
    text = _EMOJI_PATTERN.sub(" ", text)
    # 12. Rapikan spasi
    text = re.sub(r"\s+", " ", text).strip()
    return text


def prepare_voice_text(ai_text: str) -> str:
    """Menyiapkan teks suara: bersih dari tanda baca/markdown/emoji,
    dibaca utuh sampai selesai tanpa potongan."""
    cleaned = clean_for_tts(ai_text)
    return cleaned if cleaned.strip() else "Baik, sudah selesai ya!"
