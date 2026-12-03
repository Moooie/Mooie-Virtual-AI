"""Pemetaan nada <-> tuts keyboard piano virtual (preset "Penuh").

Diambil dari DOM situs: 36 tuts putih data-midi 36..96, 25 tuts hitam dengan
label karakter hasil Shift. Tabel dibangun dari pola, bukan diketik manual,
supaya tidak ada salah ketik di 61 entri.
"""
import re
from typing import Dict, List, Optional, Tuple

WHITE_KEYS = "1234567890qwertyuiopasdfghjklzxcvbnm"
DIATONIC = (0, 2, 4, 5, 7, 9, 11)   # C D E F G A B dalam semitone
BLACK_AFTER = (0, 2, 5, 7, 9)       # C D F G A punya tuts hitam di atasnya
SHIFTED_DIGITS = "!@#$%^&*()"       # Shift+1..Shift+0
PITCH_CLASS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

BASE_MIDI = 36   # C2 = tombol "1"
MAX_MIDI = 96    # C7 = tombol "m"
MIN_GAP_MS = 40  # di bawah ini Playwright mulai kehilangan nada

_NAME_RE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d)$")
_SPLIT_RE = re.compile(r"[\s,>|;]+")
_RESTS = {"rest", "r", "-", "."}


def _shifted(key: str) -> str:
    """Label tuts hitam: Shift+digit jadi simbol, huruf jadi kapital."""
    return SHIFTED_DIGITS[int(key) - 1] if key.isdigit() else key.upper()


def build_keymap() -> Dict[int, str]:
    keymap: Dict[int, str] = {}
    for i, key in enumerate(WHITE_KEYS):
        octave, step = divmod(i, 7)
        midi = BASE_MIDI + octave * 12 + DIATONIC[step]
        keymap[midi] = key
        if DIATONIC[step] in BLACK_AFTER and midi + 1 <= MAX_MIDI:
            keymap[midi + 1] = _shifted(key)
    return keymap


KEYMAP = build_keymap()


def note_to_midi(name: str) -> int:
    """'C4' -> 60, 'A#3' -> 58, 'Bb3' -> 58."""
    match = _NAME_RE.match((name or "").strip())
    if not match:
        raise ValueError(f"Nama not tidak dikenal: {name!r}")
    semitone = PITCH_CLASS[match.group(1).upper()]
    if match.group(2) == "#":
        semitone += 1
    elif match.group(2) == "b":
        semitone -= 1
    return 12 * (int(match.group(3)) + 1) + semitone


def midi_to_note(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def parse_notes(text) -> List[Tuple[Optional[int], float]]:
    """'C4:1 D4 E4:0.5 rest:1' -> [(60,1.0),(62,1.0),(64,0.5),(None,1.0)]."""
    if isinstance(text, (list, tuple)):
        text = " ".join(str(t) for t in text)
    tokens = [t for t in _SPLIT_RE.split(str(text or "").strip()) if t]
    if not tokens:
        raise ValueError("Notasi kosong.")
    notes: List[Tuple[Optional[int], float]] = []
    for token in tokens:
        name, _, beats = token.partition(":")
        duration = float(beats) if beats else 1.0
        if duration <= 0:
            raise ValueError(f"Durasi tidak valid pada {token!r}")
        if name.lower() in _RESTS:
            notes.append((None, duration))
            continue
        notes.append((note_to_midi(name), duration))
    return notes


def plan(notes, bpm: float = 100.0, keymap: Optional[Dict[int, str]] = None) -> dict:
    """Ubah notasi jadi rencana tuts tanpa menyentuh browser."""
    keymap = KEYMAP if keymap is None else keymap
    beat_ms = 60000.0 / float(bpm)
    pitched = [midi for midi, _ in notes if midi is not None]
    shift = 0
    if pitched:
        low, high = min(pitched), max(pitched)
        if high - low > MAX_MIDI - BASE_MIDI:
            raise ValueError(
                f"Jarak nada {high - low} semitone melebihi 5 oktaf (maks {MAX_MIDI - BASE_MIDI})."
            )
        while low + 12 * shift < BASE_MIDI:
            shift += 1
        if high + 12 * shift > MAX_MIDI:
            raise ValueError("Nada terlalu tinggi untuk keyboard Penuh.")

    steps = []
    for midi, beats in notes:
        gap_ms = beats * beat_ms
        if gap_ms < MIN_GAP_MS:
            raise ValueError(
                f"Jeda {gap_ms:.0f} ms terlalu cepat (minimum {MIN_GAP_MS} ms). Turunkan BPM."
            )
        if midi is None:
            steps.append({"midi": None, "note": "rest", "key": None, "hold_ms": int(round(gap_ms))})
            continue
        target = midi + 12 * shift
        key = keymap.get(target)
        if not key:
            raise ValueError(f"{midi_to_note(midi)} di luar jangkauan keyboard.")
        steps.append(
            {
                "midi": target,
                "note": midi_to_note(target),
                "key": key,
                "hold_ms": int(round(gap_ms)),
            }
        )
    return {"bpm": float(bpm), "shift": shift, "steps": steps}


def preview(plan_data: dict, limit: int = 24) -> str:
    """Ringkasan rencana tuts untuk ditampilkan sebelum bermain."""
    keys = [s["key"] for s in plan_data["steps"] if s["key"]]
    shown = " ".join(keys[:limit])
    more = f" ... (+{len(keys) - limit})" if len(keys) > limit else ""
    return f"{shown}{more}  (oktaf {plan_data['shift']:+d}, {plan_data['bpm']:.0f} bpm)"