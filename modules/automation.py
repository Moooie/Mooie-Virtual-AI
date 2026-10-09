"""Otomatisasi Sistem & Aplikasi Lokal (Notepad, Word, VS Code, Browser, Tools).

Mendukung eksekusi perintah instan (kalkulator, cmd, youtube, google)
serta permintaan komposit (misal: analisis perjalanan Jakarta lalu susun ke notepad/word).
"""
import os
import re
import subprocess
import webbrowser
from docx import Document


def _safe_open_file(filepath: str):
    """Membuka file di desktop lokal jika didukung OS (Windows/Mac/Linux GUI)."""
    if hasattr(os, "startfile"):
        try:
            os.startfile(filepath)
            return
        except Exception as e:
            print(f"os.startfile error: {e}")
    # Jika di server headless / cloud (seperti Render.com), lewati tanpa error


def save_and_open_notepad(filename: str, content: str) -> str:
    """Menyimpan file .txt dan membukanya jika ada antarmuka desktop."""
    filepath = os.path.abspath(filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    try:
        subprocess.Popen(["notepad.exe", filepath])
    except Exception as e:
        _safe_open_file(filepath)
    return filepath


def save_and_open_word(filename: str, content: str) -> str:
    """Menyimpan file .docx dan membukanya jika ada antarmuka desktop."""
    doc = Document()
    paragraphs = content.split("\n\n")
    for p in paragraphs:
        p_clean = p.strip()
        if p_clean:
            doc.add_paragraph(p_clean)

    filepath = os.path.abspath(filename)
    doc.save(filepath)
    _safe_open_file(filepath)
    return filepath


def save_and_open_vscode(filename: str, code_content: str) -> str:
    """Menyimpan file kodingan dan membukanya langsung di VS Code."""
    filepath = os.path.abspath(filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(code_content)
    try:
        subprocess.Popen(["code", filepath], shell=True)
    except Exception as e:
        _safe_open_file(filepath)
    return filepath


def execute_system_command(command_type: str, query: str = "") -> str:
    """Menjalankan perintah sistem: kalkulator, CMD, YouTube, Google."""
    cmd = command_type.lower()

    if "kalkulator" in cmd or "calculator" in cmd:
        subprocess.Popen(["calc.exe"])
        return "Aku sudah bukakan Kalkulator untukmu~!"

    elif "cmd" in cmd or "terminal" in cmd:
        subprocess.Popen(["start", "cmd"], shell=True)
        return "Command Prompt sudah aku buka ya!"

    elif "youtube" in cmd:
        if query:
            url = f"https://www.youtube.com/results?search_query={query}"
            webbrowser.open(url)
            return f"Aku sudah bukakan YouTube dan mencarikan '{query}'!"
        else:
            webbrowser.open("https://www.youtube.com")
            return "YouTube sudah terbuka!"

    elif "google" in cmd or "search" in cmd:
        if query:
            url = f"https://www.google.com/search?q={query}"
            webbrowser.open(url)
            return f"Aku sudah cari tahu tentang '{query}' di Google ya~"
        else:
            webbrowser.open("https://www.google.com")
            return "Google Browser sudah terbuka!"

    return "Perintah tidak dikenali."


def detect_composite_save_intent(text_lower: str) -> str:
    """Mendeteksi apakah user meminta hasil analisisnya disimpan ke file:
    - 'notepad' -> simpan ke txt & buka
    - 'word' -> simpan ke docx & buka
    - None -> respon biasa tanpa file
    """
    wants_save = bool(re.search(r"\b(susun|simpan|tulis|tuliskan|buatkan|buat|taruh|masukkan|catat|catatan|buka)\b", text_lower))
    has_notepad = bool(re.search(r"\b(notepad|catatan|\.txt)\b", text_lower))
    has_word = bool(re.search(r"\b(word|ms word|dokumen word|\.docx)\b", text_lower))

    if wants_save and has_word:
        return "word"
    elif wants_save and has_notepad:
        return "notepad"
    return ""
