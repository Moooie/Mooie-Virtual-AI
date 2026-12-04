"""Deteksi perintah piano, penyimpanan notasi lagu, dan orkestrasi bermain.

Notasi disimpan di data/piano_songs.json supaya lagu yang sudah pernah dibuat
tidak perlu ditanyakan ulang ke LLM (dan hasilnya stabil).
"""
import json
import os
import random
import re
import threading
from typing import Dict, List, Optional, Tuple

from skills.piano import PianoSkill, parse_notes, plan as plan_notes, preview, request_stop

SONGS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "piano_songs.json"
)
MAX_SAVED_SONGS = 200
_songs_lock = threading.Lock()

CUES = ("piano", "pianika")
PLAY_RE = re.compile(r"\b(?:mainkan|mainin|bawain|putarkan|putar|nyanyiin|setel|main|dengar)\b")
SONG_RE = re.compile(r"\b(?:lagu|ost|melodi|not)\b")
STOP_WORDS = ("stop", "berhenti", "batal", "jangan main")
PREVIEW_WORDS = ("lihat tuts", "tuts apa", "rencana", "preview", "notasinya apa", "coba lihat")
FILLER = {"dong", "ya", "yaa", "deh", "nih", "sih", "aja", "saja", "tolong", "coba", "mooie", "please"}
# Kata pembuka/ekor yang menempel saat orang menyebut lagu secara lisan,
# mis. "mainkan versi piano dari mrs magic itu" -> "mrs magic".
LEAD_NOISE = {
    "versi", "dari", "yang", "lagu", "melodi", "not", "sebuah", "judul",
    "itu", "ini", "sama", "punya", "pakai", "pake",
}
TAIL_NOISE = {"itu", "ini", "nya", "tadi", "sih", "deh", "dong", "ya", "yaa", "aja", "saja"}

_skill: Optional[PianoSkill] = None


# ---------------------------------------------------------------
# Deteksi intent
# ---------------------------------------------------------------
def detect_piano_intent(text: str) -> Optional[Dict[str, str]]:
    from modules.config import PIANO_ENABLED

    if not PIANO_ENABLED:
        return None
    lowered = (text or "").lower().strip()
    if not lowered or not any(cue in lowered for cue in CUES):
        return None
    if any(word in lowered for word in STOP_WORDS):
        return {"action": "stop"}
    # Sebut "piano" saja tidak cukup: harus ada permintaan memainkan atau nama lagu.
    if not (PLAY_RE.search(lowered) or SONG_RE.search(lowered)):
        return None

    song = ""
    marker = re.search(r"\b(?:lagu|ost|melodi|not)\b\s+(.+)", lowered)
    if marker:
        song = marker.group(1)
    else:
        marker = re.search(r"\b(?:mainkan|mainin|bawain|putar)\b\s+(.+)", lowered)
        if marker:
            song = marker.group(1)
    song = _clean_song_name(song)
    return {"action": "play", "song": song}


def _clean_song_name(raw: str) -> str:
    words = [
        w
        for w in re.split(r"[\s,]+", raw.strip(" .,!?\"'"))
        if w and w not in CUES
    ]
    while words and (words[0] in LEAD_NOISE or words[0] in FILLER):
        words.pop(0)
    while words and (words[-1] in TAIL_NOISE or words[-1] in FILLER):
        words.pop()
    return " ".join(w for w in words if w not in FILLER).strip()


# ---------------------------------------------------------------
# Penyimpanan notasi
# ---------------------------------------------------------------
def load_songs() -> Dict[str, dict]:
    try:
        with open(SONGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def get_song(name: str) -> Optional[dict]:
    """Cocokkan persis. Pencocokan substring dulu membuat "mrs magic" memakai
    entri sampah "versi dari mrs magic itu" yang notasi salah."""
    if not name:
        return None
    return load_songs().get(name.lower())


def save_song(name: str, notes: List[str], bpm: float, source: str = "llm") -> None:
    key = (name or "").strip().lower()
    if not key:
        return
    with _songs_lock:
        songs = load_songs()
        songs.pop(key, None)
        songs[key] = {"bpm": bpm, "notes": list(notes), "source": source}
        while len(songs) > MAX_SAVED_SONGS:
            oldest_key = next(iter(songs))
            songs.pop(oldest_key, None)
        os.makedirs(os.path.dirname(SONGS_PATH), exist_ok=True)
        tmp_path = f"{SONGS_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(songs, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, SONGS_PATH)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


# ---------------------------------------------------------------
# Sumber nada
# ---------------------------------------------------------------
def random_melody(length: int = 16) -> Tuple[List[str], float]:
    """Improvisasi sederhana pada tangga C mayor pentatonik."""
    scale = ["C4", "D4", "E4", "G4", "A4", "C5", "D5", "E5"]
    index = random.randrange(len(scale))
    notes: List[str] = []
    for _ in range(length):
        index = max(0, min(len(scale) - 1, index + random.choice([-2, -1, -1, 0, 1, 1, 2])))
        beats = random.choice([0.5, 1, 1, 1, 2])
        notes.append(f"{scale[index]}:{beats}")
        if random.random() < 0.15:
            notes.append("rest:0.5")
    return notes, 100.0


MIN_SONG_NOTES = 32
MIN_SONG_SECONDS = 20.0


def _llm_notation(song: str, minimum_notes: int) -> Tuple[List[str], float]:
    """Satu panggilan LLM yang hanya mengembalikan notasi. Tanpa riwayat chat."""
    from modules.llm import LLM_MODEL, router_client

    prompt = (
        "Kamu penggubah notasi piano. Tulis melodi utama lagu berikut dalam notasi "
        "nama not ilmiah (C4, D#4, Bb3) dengan durasi ketukan, hanya di rentang C2..C7. "
        f"Lagu: {song}. Balas HANYA JSON: "
        '{"bpm": <angka>, "notes": ["C4:1", "D4:1", "E4:2"]} '
        f"Minimal {minimum_notes} not dan maksimal 120 not: tulis satu bagian utuh "
        "(verse + chorus), bukan penggal pendek. Tanpa penjelasan."
    )
    completion = router_client.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=1500,
    )
    reply = completion.choices[0].message.content or ""
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if not match:
        raise ValueError("LLM tidak mengembalikan JSON notasi.")
    data = json.loads(match.group(0))
    notes = [str(n) for n in data.get("notes") or []]
    bpm = float(data.get("bpm") or 100)
    if not notes:
        raise ValueError("Notasi dari LLM kosong.")
    _notation_seconds(notes, bpm)   # validasi sebelum disimpan
    return notes, bpm


def _notation_seconds(notes: List[str], bpm: float) -> float:
    parsed = parse_notes(notes)
    plan_notes(parsed, bpm)
    return sum(beats for _, beats in parsed) * 60.0 / float(bpm)


def transcribe_song(song: str) -> Tuple[List[str], float]:
    """Notasi dari ingatan LLM, dengan satu permintaan ulang bila terlalu pendek."""
    notes, bpm = _llm_notation(song, MIN_SONG_NOTES)
    if _notation_seconds(notes, bpm) >= MIN_SONG_SECONDS:
        return notes, bpm
    longer, longer_bpm = _llm_notation(song, MIN_SONG_NOTES * 2)
    if _notation_seconds(longer, longer_bpm) > _notation_seconds(notes, bpm):
        return longer, longer_bpm
    return notes, bpm


# ---------------------------------------------------------------
# Orkestrasi
# ---------------------------------------------------------------
def _get_piano_skill() -> Optional[PianoSkill]:
    global _skill
    if _skill is not None:
        return _skill
    from modules.config import (
        BROWSER_ENGINE,
        BROWSER_EPHEMERAL,
        BROWSER_HEADLESS,
        BROWSER_KILLSWITCH_KEY,
        BROWSER_PROFILE_DIR,
        PIANO_BPM,
        PIANO_URL,
        PLAYWRIGHT_BROWSERS_PATH,
    )
    from skills.browser import BrowserSkill
    from skills.registry import get_registry

    registry = get_registry()
    browser = registry.get("browser")
    if browser is None:
        # Tiap proses (server, game_watcher, discord) punya registri sendiri,
        # jadi proses yang belum pernah menyentuh browser harus membuat sendiri.
        # ponytail: profil browser dipakai bersama antar proses; piano bersamaan
        # dengan tugas browser lain bisa gagal "profile in use". Pecah per proses
        # hanya kalau tabrakan itu benar-benar terjadi.
        browser = BrowserSkill(
            profile_dir=BROWSER_PROFILE_DIR,
            browsers_path=PLAYWRIGHT_BROWSERS_PATH,
            ephemeral=BROWSER_EPHEMERAL,
            headless=BROWSER_HEADLESS,
            engine=BROWSER_ENGINE,
            killswitch_hotkey=BROWSER_KILLSWITCH_KEY,
        )
        registry.register(browser)
    _skill = PianoSkill(browser, url=PIANO_URL, bpm=PIANO_BPM)
    return _skill


def _play_in_background(skill: PianoSkill, plan_data: dict) -> None:
    def run():
        result = skill.play(plan_data)
        if not result.success:
            print(f"[Piano] Gagal: {result.error}")
        else:
            print(f"[Piano] {result.message}")

    threading.Thread(target=run, name="MooiePiano", daemon=True).start()


def handle_piano_request(text: str) -> Optional[str]:
    """Kembalikan balasan instan; piano dimainkan di thread terpisah."""
    intent = detect_piano_intent(text)
    if not intent:
        return None
    if intent["action"] == "stop":
        request_stop()
        return "Oke, aku hentikan main pianonya ya."

    try:
        skill = _get_piano_skill()
    except Exception as e:
        return f"Piano virtual gagal disiapkan: {e}"
    if skill is None:
        return "Skill browser belum aktif, jadi piano virtualnya belum bisa aku buka."

    preview_only = any(word in text.lower() for word in PREVIEW_WORDS)
    song = intent.get("song", "")
    source = "improvisasi"

    if song:
        stored = get_song(song)
        if stored:
            notes, bpm, source = stored["notes"], stored.get("bpm", 100), "notasi tersimpan"
        else:
            try:
                notes, bpm = transcribe_song(song)
            except Exception as e:
                return (
                    f"Aku belum bisa menyusun notasi '{song}' ({e}). "
                    "Kalau kamu punya notasi sendiri, tempel saja di data/piano_songs.json ya."
                )
            save_song(song, notes, bpm)
            source = "dari ingatan, bisa meleset"
    else:
        notes, bpm = random_melody()

    try:
        plan_data = plan_notes(parse_notes(notes), bpm)
    except ValueError as e:
        return f"Notasi itu tidak bisa aku mainkan: {e}"

    if preview_only:
        return f"Rencana tutsnya: {preview(plan_data)}\nKetik 'mainkan piano' untuk mulai."

    _play_in_background(skill, plan_data)
    seconds = sum(step["hold_ms"] for step in plan_data["steps"]) / 1000.0
    details = (
        f"{len(plan_data['steps'])} nada, {seconds:.0f} detik, "
        f"{plan_data['bpm']:.0f} bpm, oktaf {plan_data['shift']:+d}"
    )
    if not song:
        return f"Aku improvisasi bebas ya ({details})."
    if source == "notasi tersimpan":
        return f"Aku mainkan {song} ya (notasi tersimpan, {details})."
    return f"Aku mainkan {song} ya (dari ingatanku, bisa meleset; {details})."