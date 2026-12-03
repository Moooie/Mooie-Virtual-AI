"""Utilitas DSP, Voice Activity Detection (VAD), dan filter anti-halusinasi STT.

Dipisahkan dari `game_watcher.py` agar logika pemrosesan sinyal audio murni
terisolasi, mudah dibaca, dan dapat diuji tanpa state global.
"""

import re
from typing import Any, Dict, Sequence, Tuple

import numpy as np


def compute_vad_threshold(
    noise_floor: float,
    ratio: float,
    energy_floor: float,
    threshold_max: float,
) -> float:
    """Ambang energi relatif terhadap noise floor dengan lantai dan plafon aman."""
    return min(threshold_max, max(energy_floor, noise_floor * ratio))


def classify_audio_chunk(
    chunk: np.ndarray,
    band_ratio_min: float,
    harmony_min: float,
    sample_rate: float = 16000.0,
) -> Dict[str, Any]:
    """Hitung fitur satu chunk audio: RMS, rasio pita suara (200-3800 Hz), flatness, dan harmonik."""
    data = np.asarray(chunk, dtype=np.float32).reshape(-1)
    if data.size < 16:
        return {"rms": 0.0, "band_ratio": 0.0, "flatness": 1.0, "harmony": 0.0, "voice_like": False}

    rms = float(np.sqrt(np.mean(data ** 2))) / 32768.0
    spectrum = np.abs(np.fft.rfft(data * np.hanning(data.size))) ** 2 + 1e-12
    freqs = np.fft.rfftfreq(data.size, 1.0 / sample_rate)
    band = (freqs >= 200.0) & (freqs <= 3800.0)
    band_power = spectrum[band]
    band_ratio = float(band_power.sum()) / float(spectrum.sum())
    flatness = float(np.exp(np.mean(np.log(band_power))) / max(float(np.mean(band_power)), 1e-12))

    # Puncak autokorelasi pada lag F0 vokal manusia (80-400 Hz)
    centered = data - data.mean()
    autocorr = np.fft.irfft(np.abs(np.fft.rfft(centered, 2 * data.size)) ** 2)[: data.size]
    autocorr = autocorr / max(float(autocorr[0]), 1e-9)
    lag_lo, lag_hi = int(sample_rate / 400.0), int(sample_rate / 80.0)
    harmony = float(np.max(autocorr[lag_lo:lag_hi])) if lag_hi > lag_lo else 0.0

    voice_like = (
        band_ratio >= band_ratio_min and flatness <= 0.5 and harmony >= harmony_min
    ) or band_ratio >= 0.60

    return {
        "rms": rms,
        "band_ratio": band_ratio,
        "flatness": flatness,
        "harmony": harmony,
        "voice_like": voice_like,
    }


def compute_segment_levels(audio_data: np.ndarray) -> Tuple[float, float, float]:
    """Mengembalikan (rms segmen, rms p75 per chunk, rms chunk terkeras) dalam skala 0-1."""
    data = np.asarray(audio_data, dtype=np.float32).reshape(-1)
    if data.size == 0:
        return 0.0, 0.0, 0.0
    blocks = np.asarray([
        float(np.sqrt(np.mean(data[i:i + 1024] ** 2))) / 32768.0
        for i in range(0, data.size, 1024)
    ])
    return (
        float(np.sqrt(np.mean(data ** 2))) / 32768.0,
        float(np.percentile(blocks, 75)),
        float(blocks.max()),
    )


def highpass_filter_chunk(
    data: np.ndarray,
    cutoff_hz: float,
    sample_rate: float = 16000.0,
) -> np.ndarray:
    """High-pass FFT per chunk untuk meredam gemuruh kipas frekuensi rendah."""
    samples = np.asarray(data, dtype=np.int16).reshape(-1)
    if cutoff_hz <= 0 or samples.size < 64:
        return samples
    spectrum = np.fft.rfft(samples.astype(np.float32))
    freqs = np.fft.rfftfreq(samples.size, 1.0 / sample_rate)
    lo = max(1.0, cutoff_hz * 0.5)
    ramp = np.clip((freqs - lo) / max(cutoff_hz - lo, 1.0), 0.0, 1.0)
    filtered = np.fft.irfft(spectrum * ramp, n=samples.size)
    return np.clip(filtered, -32768, 32767).astype(np.int16)


def denoise_audio_segments(
    chunks: Sequence[np.ndarray],
    features_list: Sequence[Dict[str, Any]],
    noise_gate_band: float,
    highpass_hz: float,
) -> np.ndarray:
    """Bisukan chunk di bawah pita suara dan terapkan high-pass pada sisanya."""
    parts = []
    for chunk, feat in zip(chunks, features_list):
        samples = np.asarray(chunk, dtype=np.int16).reshape(-1)
        if feat["band_ratio"] < noise_gate_band:
            parts.append(np.zeros_like(samples))
        else:
            parts.append(highpass_filter_chunk(samples, cutoff_hz=highpass_hz))
    return np.concatenate(parts) if parts else np.zeros((0,), dtype=np.int16)


def normalize_speech_text(text: str) -> str:
    """Huruf kecil, tanpa tanda baca, spasi tunggal."""
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_whisper_hallucination(
    text: str,
    duration_s: float,
    voiced_ratio: float,
    blocklist: Sequence[str],
    max_hallucination_seconds: float,
    min_voiced_ratio: float,
    stt_prompt: str,
) -> bool:
    """True bila transkrip tersusun dari frasa halusinasi Whisper atau gema STT_PROMPT."""
    normalized = normalize_speech_text(text)
    words = normalized.split()
    if not words:
        return True

    block_vocab = set()
    for phrase in blocklist:
        block_vocab.update(normalize_speech_text(phrase).split())

    covered = sum(1 for w in words if w in block_vocab) / len(words)
    if covered >= 0.99:
        weak_evidence = (
            duration_s >= max_hallucination_seconds
            or voiced_ratio < min_voiced_ratio
        )
        return weak_evidence or len(words) <= 8

    prompt_words = normalize_speech_text(stt_prompt).split()
    prompt_trigrams = {tuple(prompt_words[i:i + 3]) for i in range(len(prompt_words) - 2)}
    text_trigrams = {tuple(words[i:i + 3]) for i in range(len(words) - 2)}
    return bool(prompt_trigrams & text_trigrams)
