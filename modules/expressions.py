"""Deteksi ekspresi wajah Mooie berdasarkan isi respon dan tag resmi Fish Audio."""
from typing import List, Dict, Any


def detect_expression(text: str) -> str:
    """Mendeteksi ekspresi wajah utama berdasarkan kata kunci teks dan tag vokal resmi Fish Audio [...].

    Catatan pada avatar VRM (Mooie_Avatar.vrm):
    - 'relaxed' (Fcl_ALL_Fun): Senyum manis ramah dengan kedua mata terbuka memandang pengguna (cocok untuk sapaan & obrolan santai).
    - 'happy' (Fcl_ALL_Joy): Senyum tawa dengan mata terpejam melengkung (^_^), khusus saat tertawa/kegirangan tinggi.
    - 'surprised' (Fcl_ALL_Surprised): Mata membelalak kaget.
    - 'sad' (Fcl_ALL_Sorrow): Wajah murung / empati sedih.
    - 'angry' (Fcl_ALL_Angry): Cemberut / pura-pura ngambek imut.
    - 'neutral' (Fcl_ALL_Neutral): Tatapan santai netral.
    """
    if not text:
        return "relaxed"

    text_lower = text.lower()

    # 1. Prioritaskan tag resmi Fish Audio yang muncul paling awal di dalam kalimat
    tag_to_expr = {
        "[happy]": "happy",
        "[delighted]": "happy",
        "[excited]": "happy",
        "[laughing]": "happy",
        "[chuckling]": "happy",
        "[giggles]": "happy",
        "[giggle]": "happy",
        "(joyful)": "happy",
        "(amused)": "happy",
        "(excited)": "happy",
        "[surprised]": "surprised",
        "(astonished)": "surprised",
        "(surprised)": "surprised",
        "[sad]": "sad",
        "[depressed]": "sad",
        "[sobbing]": "sad",
        "[crying loudly]": "sad",
        "(sad)": "sad",
        "(depressed)": "sad",
        "(unhappy)": "sad",
        "[angry]": "angry",
        "[upset]": "angry",
        "[frustrated]": "angry",
        "[embarrassed]": "angry",
        "(angry)": "angry",
        "(furious)": "angry",
        "(disapproving)": "angry",
        "(scornful)": "angry",
        "(embarrassed)": "angry",
        "[relaxed]": "relaxed",
        "[calm]": "relaxed",
        "[curious]": "relaxed",
        "[grateful]": "relaxed",
        "[confident]": "relaxed",
        "[proud]": "relaxed",
        "[empathetic]": "relaxed",
        "[soft tone]": "relaxed",
        "[soft]": "relaxed",
        "(relaxed)": "relaxed",
        "(soft tone)": "relaxed",
        "(comforting)": "relaxed",
        "(sincere)": "relaxed",
        "(curious)": "relaxed",
        "(satisfied)": "relaxed",
        "(grateful)": "relaxed",
    }

    earliest_idx = len(text_lower) + 1
    earliest_expr = None
    for tag, expr in tag_to_expr.items():
        idx = text_lower.find(tag)
        if idx != -1 and idx < earliest_idx:
            earliest_idx = idx
            earliest_expr = expr

    if earliest_expr:
        return earliest_expr

    # 2. Deteksi cadangan berdasarkan kata kunci percakapan
    joy_keywords = [
        "hahaha", "hehehe", "hihihi", "wkwk", "xixi", "tertawa", "horee", "yeayy", "gembira banget"
    ]
    surprised_keywords = [
        "[breathy]", "[gasp]", "kaget", "astaga", "waduh", "seriusan", "hah", "masa sih", "wow", "really", "what"
    ]
    sad_keywords = [
        "[sighing]", "sedih", "maaf", "kecewa", "kasihan", "sayang sekali", "sorry", "huhu"
    ]
    angry_keywords = [
        "kesal", "marah", "benci", "ngambek", "cemberut", "ih kamu", "huh", "sebel"
    ]
    friendly_keywords = [
        "senang", "bagus", "suka", "salam", "halo", "hai", "makasih", "terima kasih", "asyik", "santai", "lucu", "imut", "cantik"
    ]

    if any(word in text_lower for word in joy_keywords):
        return "happy"
    elif any(word in text_lower for word in surprised_keywords):
        return "surprised"
    elif any(word in text_lower for word in sad_keywords):
        return "sad"
    elif any(word in text_lower for word in angry_keywords):
        return "angry"
    elif any(word in text_lower for word in friendly_keywords):
        return "relaxed"

    return "relaxed"


def detect_all_expressions(text: str) -> List[Dict[str, Any]]:
    """Mendeteksi seluruh rangkaian ekspresi yang muncul di dalam teks secara berurutan.
    Berguna untuk validasi multi-ekspresi (misal 5-6 ekspresi sekaligus) dan animasi runtut.
    """
    if not text:
        return []

    text_lower = text.lower()
    tag_to_expr = {
        "[happy]": "happy",
        "[delighted]": "happy",
        "[excited]": "happy",
        "[laughing]": "happy",
        "[chuckling]": "happy",
        "[giggles]": "happy",
        "[giggle]": "happy",
        "[surprised]": "surprised",
        "[sad]": "sad",
        "[depressed]": "sad",
        "[sobbing]": "sad",
        "[angry]": "angry",
        "[upset]": "angry",
        "[frustrated]": "angry",
        "[embarrassed]": "angry",
        "[relaxed]": "relaxed",
        "[calm]": "relaxed",
        "[curious]": "relaxed",
        "[grateful]": "relaxed",
        "[confident]": "relaxed",
        "[proud]": "relaxed",
        "[empathetic]": "relaxed",
        "[soft tone]": "relaxed",
        "[soft]": "relaxed",
    }

    matches = []
    for tag, expr in tag_to_expr.items():
        start = 0
        while True:
            idx = text_lower.find(tag, start)
            if idx == -1:
                break
            matches.append({
                "index": idx,
                "tag": tag,
                "expression": expr,
            })
            start = idx + len(tag)

    matches.sort(key=lambda x: x["index"])
    return matches

