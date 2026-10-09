"""Deteksi ekspresi wajah Mooie berdasarkan isi respon."""


def detect_expression(text: str) -> str:
    """Mendeteksi ekspresi berdasarkan kata kunci."""
    text_lower = text.lower()

    happy_keywords = ["senang", "bagus", "suka", "salam", "halo", "yeay", "wah", "mantap", "hebat", "makasih", "terima kasih", "asyik", "happy", "great", "love"]
    surprised_keywords = ["kaget", "apa", "benarkah", "serius", "wow", "astaga", "hah", "what", "really"]
    sad_keywords = ["sedih", "maaf", "kecewa", "kasihan", "sayang sekali", "sorry", "sad"]
    angry_keywords = ["kesal", "marah", "benci", "jangan", "buruk", "angry", "hate"]

    if any(word in text_lower for word in happy_keywords):
        return "happy"
    elif any(word in text_lower for word in surprised_keywords):
        return "surprised"
    elif any(word in text_lower for word in sad_keywords):
        return "sad"
    elif any(word in text_lower for word in angry_keywords):
        return "angry"

    return "happy"
