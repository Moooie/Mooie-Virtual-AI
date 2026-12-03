"""Onboarding Mooie: cek kunci API, pilih mikrofon, kalibrasi VAD, tes suara.

Jalankan: python onboarding.py            (interaktif)
          python onboarding.py --check    (hanya validasi konfigurasi, tanpa mikrofon)
"""

import argparse
import asyncio
import os
import sys
import tempfile

REQUIRED_KEYS = [
    ("FISH_API_KEY", "Fish Audio (suara Mooie)"),
    ("GROQ_API_KEY", "Groq Whisper (pendengaran)"),
]
OPTIONAL_KEYS = [
    ("NINEROUTER_API_KEY", "9router / LLM"),
    ("VLM_MODEL", "model vision game"),
]


def validate_environment() -> dict:
    """Memeriksa kunci wajib/opsional tanpa melakukan panggilan jaringan."""
    missing_required = [name for name, _ in REQUIRED_KEYS if not os.getenv(name, "").strip()]
    missing_optional = [name for name, _ in OPTIONAL_KEYS if not os.getenv(name, "").strip()]
    return {
        "ok": not missing_required,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
    }


def list_input_devices() -> list:
    """Daftar mikrofon yang tersedia. Kosong jika sounddevice tidak terpasang."""
    try:
        import sounddevice as sd

        devices = []
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                devices.append({"index": idx, "name": dev.get("name", f"input {idx}")})
        return devices
    except Exception:
        return []


def calibrate_noise_floor(seconds: float = 3.0, device: int = None) -> float:
    """Merekam hening sebentar dan mengembalikan RMS rata-rata sebagai noise floor."""
    import numpy as np
    import sounddevice as sd

    sample_rate = 16000
    block = 1024
    rms_values = []
    frames = int(seconds * sample_rate / block)

    def _callback(indata, _frames, _time, status):
        rms_values.append(float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0)

    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        blocksize=block,
        device=device,
        callback=_callback,
    ):
        import time

        time.sleep(seconds)

    if not rms_values:
        return 0.0
    return round(sorted(rms_values)[len(rms_values) // 2], 5)


def test_voice(phrase: str = "Halo! Aku Mooie. Suaraku sudah siap menemani kamu.") -> dict:
    """Sintesis satu kalimat lewat Fish Audio dan simpan ke file sementara."""
    from modules.tts import generate_speech_fish_audio

    try:
        audio_b64 = asyncio.run(generate_speech_fish_audio(phrase))
    except Exception as e:
        return {"ok": False, "error": str(e)}

    if not audio_b64:
        return {"ok": False, "error": "Fish Audio mengembalikan audio kosong"}

    import base64

    path = os.path.join(tempfile.gettempdir(), "mooie_onboarding_test.mp3")
    with open(path, "wb") as f:
        f.write(base64.b64decode(audio_b64))
    return {"ok": True, "path": path}


def main() -> int:
    try:
        from modules.config import load_env_file

        load_env_file()
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Onboarding Mooie")
    parser.add_argument("--check", action="store_true", help="hanya validasi konfigurasi")
    parser.add_argument("--calibrate", type=float, default=3.0, help="detik kalibrasi VAD")
    parser.add_argument("--no-voice", action="store_true", help="lewati tes suara")
    args = parser.parse_args()

    report = validate_environment()
    print("== Konfigurasi ==")
    for name, label in REQUIRED_KEYS:
        status = "OK" if name not in report["missing_required"] else "BELUM DIISI"
        print(f"  [{status}] {label} ({name})")
    for name, label in OPTIONAL_KEYS:
        status = "OK" if name not in report["missing_optional"] else "opsional, belum diisi"
        print(f"  [{status}] {label} ({name})")

    if not report["ok"]:
        print("\nLengkapi kunci wajib di .env lalu jalankan ulang.")
        return 1
    if args.check:
        return 0

    print("\n== Mikrofon ==")
    devices = list_input_devices()
    if devices:
        for dev in devices:
            print(f"  {dev['index']}: {dev['name']}")
    else:
        print("  sounddevice tidak tersedia / tidak ada input. Lewati kalibrasi VAD.")

    if devices:
        print(f"\nDiam sejenak, mengukur derau ruangan {args.calibrate:.0f} detik...")
        try:
            floor = calibrate_noise_floor(args.calibrate)
            print(f"  Noise floor: {floor:.5f}")
            print(f"  Saran: VAD_NOISE_RATIO tetap (deteksi otomatis), atau set mic gain bila floor > 0.02.")
        except Exception as e:
            print(f"  Kalibrasi gagal: {e}")

    if not args.no_voice:
        print("\n== Tes suara ==")
        result = test_voice()
        if result["ok"]:
            print(f"  Audio tes disimpan di {result['path']}")
        else:
            print(f"  Tes suara gagal: {result['error']}")
            return 1

    print("\nOnboarding selesai.")
    return 0


if __name__ == "__main__":
    sys.exit(main())