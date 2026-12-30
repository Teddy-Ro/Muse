#!/usr/bin/env python3
"""Muse RecSys v2 Audio Feature Extraction Worker.

Runs on Kaggle 2x Tesla T4 GPU, local CUDA GPU, or local CPU (including zero-dep
pure Python stdlib fallback via `dsp`). Produces JSONL v2 consumed by
`muse.recsys_v2.ingest_feature_record` and `POST /api/features`.
"""

from __future__ import annotations

import argparse
import cmath
import csv
import hashlib
import http.cookiejar
import io
import json
import logging
import math
import os
import random
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

LOG = logging.getLogger("muse.audio_worker")

# ---------------------------------------------------------------------------
# Canonical v2 Output Contract Constants
# ---------------------------------------------------------------------------

MOOD_AXES: tuple[str, ...] = (
    "aggressive",
    "sad",
    "happy",
    "relaxed",
    "energy",
    "valence",
    "bpm_norm",
)

VALID_VOCALS: frozenset[str] = frozenset({"Мужской", "Женский", "Инструментал", ""})

CURATED_CLAP_PRESETS: list[dict[str, str]] = [
    {
        "id": "aggressive_metal",
        "name": "Агрессивный метал",
        "prompt": "aggressive heavy metal distorted guitars intense drums shouting",
    },
    {
        "id": "epic_orchestral",
        "name": "Эпичный оркестр",
        "prompt": "epic cinematic orchestral soundtrack choir dramatic brass",
    },
    {
        "id": "dark_rock",
        "name": "Мрачный рок",
        "prompt": "dark alternative rock moody brooding guitars intense",
    },
    {
        "id": "sad_ballad",
        "name": "Грустная баллада",
        "prompt": "sad melancholic emotional slow piano ballad",
    },
    {
        "id": "night_chill",
        "name": "Ночной чилл",
        "prompt": "calm atmospheric night chill ambient relaxing lo-fi",
    },
    {
        "id": "workout_drive",
        "name": "Драйв и спорт",
        "prompt": "high energy fast workout pump up hip hop rock",
    },
    {
        "id": "happy_upbeat",
        "name": "Бодрый позитив",
        "prompt": "happy upbeat cheerful energetic pop rock",
    },
    {
        "id": "acoustic_warm",
        "name": "Акустика и тепло",
        "prompt": "warm acoustic guitar unplugged folk intimate vocals",
    },
]

CLAP_MOOD_PROMPTS: dict[str, tuple[str, str]] = {
    "aggressive": (
        "aggressive intense heavy distorted shouting fierce angry music",
        "gentle soft peaceful calm soothing music",
    ),
    "sad": (
        "sad melancholic emotional sorrowful dark slow ballad",
        "happy joyful cheerful upbeat celebratory music",
    ),
    "happy": (
        "happy upbeat cheerful bright joyful energetic pop music",
        "sad dark gloomy melancholic depressed music",
    ),
    "relaxed": (
        "calm relaxing chill ambient peaceful soothing slow music",
        "intense energetic fast aggressive loud chaotic music",
    ),
    "energy": (
        "high energy loud fast driving powerful punchy intense music",
        "low energy quiet soft slow gentle minimal ambient music",
    ),
    "valence": (
        "bright uplifting optimistic warm sunny major key music",
        "dark moody brooding minor key gloomy tense music",
    ),
}

CLAP_VOCAL_PROMPTS: dict[str, str] = {
    "Мужской": "song with clear male lead vocals singing",
    "Женский": "song with clear female lead vocals singing",
    "Инструментал": "purely instrumental music with no vocals and no singing",
}

CLAP_GENRE_PROMPTS: list[tuple[str, str]] = [
    ("metal", "heavy metal distorted electric guitars double bass drums"),
    ("rock", "rock music electric guitars live drums bass"),
    ("alternative rock", "alternative indie rock brooding guitars"),
    ("pop", "pop music catchy chorus polished production"),
    ("electronic", "electronic synthesizer dance beats club music"),
    ("ambient", "ambient atmospheric drone soundscape calm textures"),
    ("orchestral", "cinematic orchestral symphony strings brass choir"),
    ("hip-hop", "hip hop rap rhythmic beat bass vocals"),
    ("acoustic", "acoustic guitar unplugged folk warm organic sound"),
    ("jazz", "jazz saxophone upright bass swing improvisation"),
    ("classical", "classical piano violin chamber orchestra"),
    ("lo-fi", "lo-fi chill beats dusty vinyl warm relaxed"),
    ("punk", "fast energetic punk rock raw distorted guitars"),
    ("blues", "soulful blues guitar expressive emotional rhythm"),
    ("folk", "folk acoustic storytelling traditional melody"),
    ("synthwave", "retro synthwave 80s analog synthesizers night drive"),
    ("post-punk", "dark post-punk cold bassline moody reverb guitars"),
    ("indie", "indie alternative melodic expressive band"),
    ("ballad", "slow emotional heartfelt piano vocal ballad"),
    ("industrial", "industrial harsh mechanical distorted dark electronic"),
]

# ---------------------------------------------------------------------------
# Basic Numeric & Text Utilities
# ---------------------------------------------------------------------------


def clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    if not isinstance(val, (int, float)) or not math.isfinite(val):
        return lo
    return max(lo, min(hi, float(val)))


def bpm_to_norm(bpm: float | int) -> float:
    if not isinstance(bpm, (int, float)) or not math.isfinite(bpm) or bpm <= 0:
        return 0.0
    return clamp((float(bpm) - 60.0) / 140.0, 0.0, 1.0)


def l2_normalize(vec: list[float]) -> list[float]:
    if not vec:
        return []
    clean = [float(x) if math.isfinite(x) else 0.0 for x in vec]
    norm_sq = sum(x * x for x in clean)
    if norm_sq <= 1e-18:
        return [0.0] * len(clean)
    inv = 1.0 / math.sqrt(norm_sq)
    return [x * inv for x in clean]


def dot(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    return sum(a[i] * b[i] for i in range(n))


def round_vec(vec: list[float], digits: int = 5) -> list[float]:
    return [round(float(x), digits) if math.isfinite(x) else 0.0 for x in vec]


def norm_text(text: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def sanitize_mood_vec(values: list[float] | tuple[float, ...]) -> list[float]:
    out = [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]
    for i in range(min(7, len(values))):
        out[i] = round(clamp(values[i], 0.0, 1.0), 4)
    return out


def sanitize_vocals(val: str | None) -> str:
    s = (val or "").strip()
    return s if s in VALID_VOCALS else ""


def sanitize_tags(tags: list[dict[str, Any]] | None, limit: int = 12) -> list[dict[str, Any]]:
    if not tags:
        return []
    seen: dict[str, float] = {}
    for item in tags:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag") or "").strip().lower()
        if not tag:
            continue
        w = round(clamp(float(item.get("weight", 0.5)), 0.0, 1.0), 4)
        if tag not in seen or w > seen[tag]:
            seen[tag] = w
    ranked = sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{"tag": t, "weight": w} for t, w in ranked]


def sanitize_track_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Ensure a track record strictly complies with Muse JSONL v2 contract."""
    mood_vec = sanitize_mood_vec(raw.get("mood_vec") or [])
    energy = round(clamp(raw.get("energy", mood_vec[4]), 0.0, 1.0), 4)
    valence = round(clamp(raw.get("valence", mood_vec[5]), 0.0, 1.0), 4)
    bpm_raw = raw.get("bpm", 0)
    bpm = int(round(bpm_raw)) if isinstance(bpm_raw, (int, float)) and math.isfinite(bpm_raw) else 0
    bpm = max(0, min(300, bpm))
    mood_vec[4] = energy
    mood_vec[5] = valence
    if bpm > 0:
        mood_vec[6] = round(bpm_to_norm(bpm), 4)

    tags = sanitize_tags(raw.get("tags"))
    genre = str(raw.get("genre") or "").strip()
    if not genre and tags:
        genre = ", ".join(t["tag"] for t in tags[:3])

    rec: dict[str, Any] = {
        "artist": str(raw.get("artist") or "").strip(),
        "title": str(raw.get("title") or "").strip(),
        "model": str(raw.get("model") or "dsp").strip() or "dsp",
        "vector": round_vec(raw.get("vector") or [], 5),
        "mood_vec": mood_vec,
        "energy": energy,
        "valence": valence,
        "bpm": bpm,
        "vocals": sanitize_vocals(raw.get("vocals")),
        "genre": genre,
        "tags": tags,
    }
    tid = raw.get("tid")
    if isinstance(tid, int) and not isinstance(tid, bool) and tid > 0:
        rec["tid"] = tid
    if "map_x" in raw and raw["map_x"] is not None:
        rec["map_x"] = round(clamp(float(raw["map_x"]), -1.0, 1.0), 5)
    if "map_y" in raw and raw["map_y"] is not None:
        rec["map_y"] = round(clamp(float(raw["map_y"]), -1.0, 1.0), 5)
    if "cluster_id" in raw and raw["cluster_id"] is not None:
        rec["cluster_id"] = max(0, int(raw["cluster_id"]))
    if raw.get("map_model"):
        rec["map_model"] = str(raw["map_model"])
    return rec


# ---------------------------------------------------------------------------
# Audio Loading (Pure-Python WAV + Optional soundfile / torchaudio / ffmpeg)
# ---------------------------------------------------------------------------


def _resample_linear(samples: list[float], src_sr: int, dst_sr: int) -> list[float]:
    if src_sr == dst_sr or not samples:
        return samples
    ratio = src_sr / float(dst_sr)
    n_out = max(1, int(round(len(samples) / ratio)))
    last = len(samples) - 1
    out = [0.0] * n_out
    for i in range(n_out):
        pos = i * ratio
        idx = int(pos)
        if idx >= last:
            out[i] = samples[last]
        else:
            frac = pos - idx
            out[i] = samples[idx] * (1.0 - frac) + samples[idx + 1] * frac
    return out


def _read_wav_mono_stdlib(
    path: Path,
    target_sr: int = 16000,
    max_seconds: float = 45.0,
) -> tuple[list[float], int]:
    """Read PCM WAV file into mono float [-1, 1] using only Python stdlib."""
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        if sr <= 0 or n_frames <= 0 or n_channels <= 0:
            raise ValueError(f"Empty or invalid WAV: {path}")

        max_frames = int(max_seconds * sr)
        if n_frames <= max_frames:
            raw_chunks = [wf.readframes(n_frames)]
        else:
            seg = max(1, max_frames // 3)
            raw_chunks = []
            for pct in (0.15, 0.48, 0.78):
                pos = max(0, min(n_frames - seg, int(pct * n_frames)))
                wf.setpos(pos)
                raw_chunks.append(wf.readframes(seg))

    samples: list[float] = []
    for raw in raw_chunks:
        if not raw:
            continue
        frame_bytes = sampwidth * n_channels
        count = len(raw) // frame_bytes
        if count == 0:
            continue
        if sampwidth == 2:
            vals = struct.unpack(f"<{count * n_channels}h", raw[: count * frame_bytes])
            scale = 1.0 / 32768.0
            if n_channels == 1:
                samples.extend(v * scale for v in vals)
            else:
                inv_c = scale / n_channels
                for i in range(0, len(vals), n_channels):
                    samples.append(sum(vals[i : i + n_channels]) * inv_c)
        elif sampwidth == 1:
            vals = struct.unpack(f"<{count * n_channels}B", raw[: count * frame_bytes])
            scale = 1.0 / 128.0
            if n_channels == 1:
                samples.extend((v - 128) * scale for v in vals)
            else:
                inv_c = scale / n_channels
                for i in range(0, len(vals), n_channels):
                    samples.append(sum(v - 128 for v in vals[i : i + n_channels]) * inv_c)
        elif sampwidth == 4:
            vals = struct.unpack(f"<{count * n_channels}i", raw[: count * frame_bytes])
            scale = 1.0 / 2147483648.0
            if n_channels == 1:
                samples.extend(v * scale for v in vals)
            else:
                inv_c = scale / n_channels
                for i in range(0, len(vals), n_channels):
                    samples.append(sum(vals[i : i + n_channels]) * inv_c)
        elif sampwidth == 3:
            scale = 1.0 / 8388608.0
            inv_c = scale / n_channels
            mv = memoryview(raw)
            for f_idx in range(count):
                acc = 0
                base = f_idx * frame_bytes
                for c in range(n_channels):
                    off = base + c * 3
                    v = mv[off] | (mv[off + 1] << 8) | (mv[off + 2] << 16)
                    if v & 0x800000:
                        v -= 0x1000000
                    acc += v
                samples.append(acc * inv_c)
        else:
            raise ValueError(f"Unsupported WAV sample width {sampwidth} in {path}")

    if not samples:
        raise ValueError(f"No audio frames decoded from {path}")
    if target_sr and sr != target_sr:
        samples = _resample_linear(samples, sr, target_sr)
        sr = target_sr
    return samples, sr


def load_audio_mono(
    path: Path,
    target_sr: int = 16000,
    max_seconds: float = 45.0,
) -> tuple[list[float], int]:
    """Load an audio file as mono float samples in [-1, 1].

    Tries stdlib `wave` for .wav (zero dependencies), then `soundfile`, then
    `torchaudio`, then `ffmpeg` CLI fallback for MP3/M4A/OGG/FLAC/OPUS.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")

    if path.suffix.lower() == ".wav":
        try:
            return _read_wav_mono_stdlib(path, target_sr=target_sr, max_seconds=max_seconds)
        except wave.Error:
            pass  # e.g. IEEE float WAV -> fall through to soundfile/ffmpeg

    try:
        import numpy as np  # type: ignore
        import soundfile as sf  # type: ignore

        with sf.SoundFile(str(path)) as f:
            sr = f.samplerate
            total = len(f)
            max_frames = int(max_seconds * sr)
            if total <= max_frames:
                arr = f.read(total, always_2d=True, dtype="float32").mean(axis=1)
            else:
                seg = max(1, max_frames // 3)
                parts = []
                for pct in (0.15, 0.48, 0.78):
                    pos = max(0, min(total - seg, int(pct * total)))
                    f.seek(pos)
                    parts.append(f.read(seg, always_2d=True, dtype="float32").mean(axis=1))
                arr = np.concatenate(parts)
        if target_sr and sr != target_sr and len(arr) > 1:
            n_out = max(1, int(round(len(arr) * (target_sr / float(sr)))))
            xp = np.linspace(0.0, 1.0, len(arr), dtype=np.float32)
            x = np.linspace(0.0, 1.0, n_out, dtype=np.float32)
            arr = np.interp(x, xp, arr).astype(np.float32)
            sr = target_sr
        return arr.tolist(), int(sr)
    except Exception:
        pass

    try:
        import torchaudio  # type: ignore

        wav, sr = torchaudio.load(str(path))
        wav = wav.mean(dim=0)
        max_frames = int(max_seconds * sr)
        if wav.numel() > max_frames:
            wav = wav[:max_frames]
        if target_sr and sr != target_sr:
            wav = torchaudio.functional.resample(wav, sr, target_sr)
            sr = target_sr
        return wav.cpu().float().tolist(), int(sr)
    except Exception:
        pass

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(path),
            "-t",
            str(max_seconds),
            "-ac",
            "1",
            "-ar",
            str(target_sr or 16000),
            "-f",
            "wav",
            "pipe:1",
        ]
        res = subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
            tmp.write(res.stdout)
            tmp.flush()
            return _read_wav_mono_stdlib(Path(tmp.name), target_sr=target_sr, max_seconds=max_seconds)

    raise RuntimeError(f"Cannot decode audio format {path.suffix} (install soundfile or ffmpeg)")


# ---------------------------------------------------------------------------
# Pure-Python Deterministic FFT & Fixed 64-d DSP Extractor
# ---------------------------------------------------------------------------


def _fft_radix2(buf: list[complex]) -> list[complex]:
    """Iterative radix-2 Cooley-Tukey FFT (pure Python, power-of-2 length)."""
    n = len(buf)
    if n <= 1:
        return buf
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            buf[i], buf[j] = buf[j], buf[i]

    length = 2
    while length <= n:
        ang = -2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        half = length >> 1
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = buf[i + k]
                v = buf[i + k + half] * w
                buf[i + k] = u + v
                buf[i + k + half] = u - v
                w *= wlen
        length <<= 1
    return buf


def _make_log_band_edges(n_bands: int = 24, fmin: float = 40.0, fmax: float = 7800.0) -> list[float]:
    ratio = (fmax / fmin) ** (1.0 / n_bands)
    return [fmin * (ratio**i) for i in range(n_bands + 1)]


class BaseExtractor:
    """Base interface for pluggable Muse audio extractors."""

    name: str = "base"

    def is_available(self) -> bool:
        return False

    def extract(self, audio_path: Path, track: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class DspFallbackExtractor(BaseExtractor):
    """Deterministic zero-dependency 64-d spectral/onset acoustic extractor.

    Fixed basis (no batch statistics / batch hashes):
      - 24 fixed log-frequency band means (40..7800 Hz)
      - 24 fixed log-frequency band stds
      - 8 fixed onset-envelope autocorrelation lags (60..200 BPM)
      - 8 fixed global acoustic descriptors
    Total = 64 floats, L2-normalized.
    """

    name = "dsp"
    TARGET_SR = 16000
    FRAME_SIZE = 512
    HOP_SIZE = 512
    N_BANDS = 24
    MAX_FFT_FRAMES = 96

    def __init__(self) -> None:
        self._window = [
            0.5 * (1.0 - math.cos(2.0 * math.pi * i / (self.FRAME_SIZE - 1)))
            for i in range(self.FRAME_SIZE)
        ]
        self._edges = _make_log_band_edges(self.N_BANDS, 40.0, 7800.0)
        half = self.FRAME_SIZE // 2 + 1
        freqs = [i * (self.TARGET_SR / float(self.FRAME_SIZE)) for i in range(half)]
        self._freqs = freqs
        self._band_bins: list[list[int]] = []
        for lo, hi in zip(self._edges[:-1], self._edges[1:]):
            bins = [idx for idx, f in enumerate(freqs) if lo <= f < hi]
            if not bins:
                nearest = min(range(len(freqs)), key=lambda idx: abs(freqs[idx] - 0.5 * (lo + hi)))
                bins = [nearest]
            self._band_bins.append(bins)

    def is_available(self) -> bool:
        return True

    def _frame_spectrum(self, frame: list[float]) -> list[float]:
        buf = [complex(frame[i] * self._window[i], 0.0) for i in range(self.FRAME_SIZE)]
        spec = _fft_radix2(buf)
        half = self.FRAME_SIZE // 2 + 1
        return [spec[i].real * spec[i].real + spec[i].imag * spec[i].imag for i in range(half)]

    def extract_from_samples(self, samples: list[float], sr: int) -> dict[str, Any]:
        if sr != self.TARGET_SR:
            samples = _resample_linear(samples, sr, self.TARGET_SR)
            sr = self.TARGET_SR
        n = len(samples)
        if n < self.FRAME_SIZE:
            samples = samples + [0.0] * (self.FRAME_SIZE - n)
            n = len(samples)

        # Global time-domain metrics
        rms_sq = sum(x * x for x in samples) / n
        rms = math.sqrt(rms_sq)
        peak = max(abs(x) for x in samples) if n else 0.0
        crest = min(1.0, (peak / (rms + 1e-6)) / 10.0) if rms > 1e-6 else 0.0

        zcr_count = 0
        for i in range(1, n):
            if (samples[i - 1] >= 0.0) != (samples[i] >= 0.0):
                zcr_count += 1
        zcr = zcr_count / float(max(1, n - 1))

        # Onset envelope over overlapping energy frames (hop = 256 -> 62.5 Hz)
        onset_hop = 256
        n_onset = max(1, (n - onset_hop) // onset_hop)
        frame_energies: list[float] = []
        for idx in range(min(n_onset, 2400)):
            start = idx * onset_hop
            chunk = samples[start : start + onset_hop]
            e = math.sqrt(sum(x * x for x in chunk) / float(len(chunk)))
            frame_energies.append(e)
        onset_flux = [
            max(0.0, frame_energies[i] - frame_energies[i - 1]) for i in range(1, len(frame_energies))
        ]
        if not onset_flux:
            onset_flux = [0.0]

        # Estimate BPM from autocorrelation of onset_flux in [60, 200] BPM
        onset_sr = sr / float(onset_hop)  # 62.5 frames/sec
        flux_mean = sum(onset_flux) / len(onset_flux)
        centered = [x - flux_mean for x in onset_flux]
        ac0 = sum(x * x for x in centered)

        min_lag = max(2, int(round(onset_sr * 60.0 / 200.0)))  # ~19
        max_lag = min(len(centered) - 1, int(round(onset_sr * 60.0 / 60.0)))  # ~62
        best_lag = int(round(onset_sr * 60.0 / 115.0))
        best_ac = -1.0
        ac_by_lag: dict[int, float] = {}
        if ac0 > 1e-12 and max_lag > min_lag:
            for lag in range(min_lag, max_lag + 1):
                c = sum(centered[i] * centered[i - lag] for i in range(lag, len(centered)))
                val = c / ac0
                ac_by_lag[lag] = val
                # Mild tempo prior peaking around 118 BPM
                bpm_cand = 60.0 * onset_sr / lag
                prior = math.exp(-0.5 * ((bpm_cand - 118.0) / 48.0) ** 2)
                score = val * (0.75 + 0.25 * prior)
                if score > best_ac:
                    best_ac = score
                    best_lag = lag
            bpm = int(round(clamp(60.0 * onset_sr / best_lag, 60.0, 200.0)))
        else:
            bpm = 100

        # 8 fixed onset-autocorrelation features across 60..200 BPM
        lag_anchors = [19, 24, 29, 34, 40, 46, 53, 60]
        rhythm_feats: list[float] = []
        for lag in lag_anchors:
            if lag in ac_by_lag:
                rhythm_feats.append(clamp((ac_by_lag[lag] + 1.0) * 0.5, 0.0, 1.0))
            elif ac0 > 1e-12 and lag < len(centered):
                c = sum(centered[i] * centered[i - lag] for i in range(lag, len(centered)))
                rhythm_feats.append(clamp(((c / ac0) + 1.0) * 0.5, 0.0, 1.0))
            else:
                rhythm_feats.append(0.5)

        # Sample up to MAX_FFT_FRAMES evenly across signal for deterministic STFT
        total_frames = max(1, (n - self.FRAME_SIZE) // self.HOP_SIZE + 1)
        if total_frames <= self.MAX_FFT_FRAMES:
            frame_indices = list(range(total_frames))
        else:
            step = (total_frames - 1) / float(self.MAX_FFT_FRAMES - 1)
            frame_indices = [int(round(i * step)) for i in range(self.MAX_FFT_FRAMES)]

        band_rows: list[list[float]] = []
        centroids: list[float] = []
        flatnesses: list[float] = []
        rolloffs: list[float] = []
        low_ratios: list[float] = []
        high_ratios: list[float] = []
        vocal_ratios: list[float] = []

        for f_idx in frame_indices:
            start = f_idx * self.HOP_SIZE
            frame = samples[start : start + self.FRAME_SIZE]
            if len(frame) < self.FRAME_SIZE:
                frame = frame + [0.0] * (self.FRAME_SIZE - len(frame))
            power = self._frame_spectrum(frame)
            total_p = sum(power) + 1e-12

            # 24 log-frequency bands
            row = []
            for bins in self._band_bins:
                bp = sum(power[b] for b in bins)
                row.append(math.log1p(500.0 * bp / total_p))
            band_rows.append(row)

            # Spectral centroid, flatness, rolloff, band ratios
            centroid = sum(self._freqs[i] * power[i] for i in range(len(power))) / total_p
            centroids.append(centroid)

            log_mean = sum(math.log(power[i] + 1e-12) for i in range(1, len(power))) / (
                len(power) - 1
            )
            arith_mean = (total_p - power[0]) / (len(power) - 1)
            flatnesses.append(math.exp(log_mean) / (arith_mean + 1e-12))

            cum = 0.0
            target = 0.85 * total_p
            ro_freq = self._freqs[-1]
            for i, p in enumerate(power):
                cum += p
                if cum >= target:
                    ro_freq = self._freqs[i]
                    break
            rolloffs.append(ro_freq)

            low_p = sum(power[i] for i, f in enumerate(self._freqs) if f < 250.0)
            high_p = sum(power[i] for i, f in enumerate(self._freqs) if f >= 2000.0)
            vocal_p = sum(power[i] for i, f in enumerate(self._freqs) if 300.0 <= f <= 3400.0)
            low_ratios.append(low_p / total_p)
            high_ratios.append(high_p / total_p)
            vocal_ratios.append(vocal_p / total_p)

        n_f = max(1, len(band_rows))
        band_means = [
            sum(band_rows[r][b] for r in range(n_f)) / n_f for b in range(self.N_BANDS)
        ]
        band_stds = [
            math.sqrt(
                sum((band_rows[r][b] - band_means[b]) ** 2 for r in range(n_f)) / n_f
            )
            for b in range(self.N_BANDS)
        ]

        centroid_norm = clamp((sum(centroids) / n_f) / 4000.0, 0.0, 1.0)
        flatness = clamp(sum(flatnesses) / n_f, 0.0, 1.0)
        rolloff_norm = clamp((sum(rolloffs) / n_f) / 7000.0, 0.0, 1.0)
        low_ratio = clamp(sum(low_ratios) / n_f, 0.0, 1.0)
        high_ratio = clamp(sum(high_ratios) / n_f, 0.0, 1.0)
        vocal_ratio = clamp(sum(vocal_ratios) / n_f, 0.0, 1.0)

        # RMS loudness in perceptually useful [0, 1] range
        loudness = clamp(math.log1p(rms * 18.0) / math.log1p(18.0), 0.0, 1.0)
        flux_norm = clamp((sum(onset_flux) / len(onset_flux)) * 12.0, 0.0, 1.0)
        zcr_norm = clamp(zcr / 0.35, 0.0, 1.0)
        bpm_norm = bpm_to_norm(bpm)

        # Fixed 64-d vector = 24 means + 24 stds + 8 rhythm + 8 global descriptors
        global_feats = [
            loudness,
            crest,
            zcr_norm,
            centroid_norm,
            flatness,
            rolloff_norm,
            low_ratio,
            high_ratio,
        ]
        raw_vec = band_means + band_stds + rhythm_feats + global_feats
        vector = l2_normalize(raw_vec)

        # Estimate interpretable acoustic / mood axes
        energy = clamp(
            0.46 * loudness + 0.24 * flux_norm + 0.16 * high_ratio + 0.14 * bpm_norm,
            0.0,
            1.0,
        )
        valence = clamp(
            0.42 * centroid_norm
            + 0.23 * (1.0 - flatness)
            + 0.20 * bpm_norm
            + 0.15 * (1.0 - low_ratio),
            0.0,
            1.0,
        )
        aggressive = clamp(
            0.40 * energy
            + 0.25 * zcr_norm
            + 0.20 * flatness
            + 0.15 * (1.0 - valence),
            0.0,
            1.0,
        )
        sad = clamp(
            0.42 * (1.0 - valence)
            + 0.33 * (1.0 - energy)
            + 0.25 * (1.0 - bpm_norm),
            0.0,
            1.0,
        )
        happy = clamp(
            0.45 * valence + 0.30 * energy + 0.25 * bpm_norm,
            0.0,
            1.0,
        )
        relaxed = clamp(
            0.45 * (1.0 - energy)
            + 0.25 * (1.0 - flux_norm)
            + 0.20 * (1.0 - zcr_norm)
            + 0.10 * (1.0 - aggressive),
            0.0,
            1.0,
        )
        mood_vec = [aggressive, sad, happy, relaxed, energy, valence, bpm_norm]

        # Conservative vocal heuristic (only mark Инструментал when clearly non-vocal)
        vocal_std = sum(band_stds[6:18]) / 12.0
        vocals = "Инструментал" if (vocal_ratio < 0.20 or vocal_std < 0.12) else ""

        # Derive acoustic tags
        tags: list[dict[str, Any]] = []
        if aggressive >= 0.62:
            tags.append({"tag": "intense", "weight": round(aggressive, 4)})
        if energy >= 0.65:
            tags.append({"tag": "energetic", "weight": round(energy, 4)})
        if relaxed >= 0.60:
            tags.append({"tag": "chill", "weight": round(relaxed, 4)})
        if sad >= 0.58:
            tags.append({"tag": "melancholic", "weight": round(sad, 4)})
        if happy >= 0.60:
            tags.append({"tag": "upbeat", "weight": round(happy, 4)})
        if vocals == "Инструментал":
            tags.append({"tag": "instrumental", "weight": round(1.0 - vocal_ratio, 4)})
        if not tags:
            tags.append({"tag": "midtempo", "weight": 0.6})

        return {
            "model": self.name,
            "vector": vector,
            "mood_vec": mood_vec,
            "energy": energy,
            "valence": valence,
            "bpm": bpm,
            "vocals": vocals,
            "tags": tags,
        }

    def extract(self, audio_path: Path, track: dict[str, Any]) -> dict[str, Any]:
        samples, sr = load_audio_mono(audio_path, target_sr=self.TARGET_SR, max_seconds=36.0)
        return self.extract_from_samples(samples, sr)


# ---------------------------------------------------------------------------
# CLAP Extractor (transformers ClapModel / ClapProcessor)
# ---------------------------------------------------------------------------


class ClapExtractor(BaseExtractor):
    """LAION-CLAP audio + text embedding extractor with zero-shot mood & preset vectors."""

    name = "clap"
    DEFAULT_MODEL = "laion/larger_clap_music_and_speech"
    FALLBACK_MODEL = "laion/clap-htsat-unfused"
    TARGET_SR = 48000

    def __init__(self, device: str = "auto", model_id: str | None = None) -> None:
        self.requested_device = device
        self.model_id = model_id or os.environ.get("MUSE_CLAP_MODEL", self.DEFAULT_MODEL)
        self._device: str = "cpu"
        self._model: Any = None
        self._processor: Any = None
        self._mood_text_vecs: dict[str, tuple[list[float], list[float]]] = {}
        self._vocal_text_vecs: dict[str, list[float]] = {}
        self._genre_text_vecs: list[tuple[str, list[float]]] = []

    def is_available(self) -> bool:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401

            return hasattr(transformers, "ClapModel") and hasattr(transformers, "ClapProcessor")
        except ImportError:
            return False

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch  # type: ignore
        from transformers import ClapModel, ClapProcessor  # type: ignore

        self._device = resolve_torch_device(self.requested_device)
        candidates = [self.model_id]
        if self.FALLBACK_MODEL not in candidates:
            candidates.append(self.FALLBACK_MODEL)

        last_err: Exception | None = None
        for mid in candidates:
            try:
                LOG.info("Loading CLAP model %s on %s...", mid, self._device)
                self._processor = ClapProcessor.from_pretrained(mid)
                self._model = ClapModel.from_pretrained(mid).to(self._device)
                self._model.eval()
                self.model_id = mid
                break
            except Exception as err:
                last_err = err
                LOG.warning("Failed to load CLAP model %s: %s", mid, err)
        if self._model is None:
            raise RuntimeError(f"Could not load any CLAP model: {last_err}")

        # Pre-encode text anchor embeddings once
        self._mood_text_vecs = {
            axis: (self.encode_text(pos), self.encode_text(neg))
            for axis, (pos, neg) in CLAP_MOOD_PROMPTS.items()
        }
        self._vocal_text_vecs = {
            label: self.encode_text(prompt) for label, prompt in CLAP_VOCAL_PROMPTS.items()
        }
        self._genre_text_vecs = [
            (tag, self.encode_text(prompt)) for tag, prompt in CLAP_GENRE_PROMPTS
        ]

    def encode_text(self, text: str) -> list[float]:
        self._ensure_loaded()
        import torch  # type: ignore

        inputs = self._processor(text=[text], return_tensors="pt", padding=True)
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        with torch.no_grad():
            feats = self._model.get_text_features(**inputs)
            if not isinstance(feats, torch.Tensor):
                feats = getattr(feats, "pooler_output", feats[0])
            vec = feats[0].detach().cpu().float().tolist()
        return l2_normalize(vec)

    def encode_presets(self, presets: list[dict[str, str]] | None = None) -> dict[str, Any]:
        """Encode the curated Russian vibe presets into the JSONL v2 `clap_presets` header."""
        self._ensure_loaded()
        items = presets or CURATED_CLAP_PRESETS
        encoded = []
        for p in items:
            vec = round_vec(self.encode_text(p["prompt"]), 5)
            encoded.append(
                {
                    "id": p["id"],
                    "name": p["name"],
                    "prompt": p["prompt"],
                    "vector": vec,
                }
            )
        return {
            "type": "clap_presets",
            "model": self.model_id,
            "presets": encoded,
        }

    def extract(self, audio_path: Path, track: dict[str, Any]) -> dict[str, Any]:
        self._ensure_loaded()
        import numpy as np  # type: ignore
        import torch  # type: ignore

        samples, _ = load_audio_mono(audio_path, target_sr=self.TARGET_SR, max_seconds=30.0)
        arr = np.asarray(samples, dtype=np.float32)
        chunk_len = 10 * self.TARGET_SR
        if len(arr) <= chunk_len:
            chunks = [arr]
        else:
            chunks = []
            for pct in (0.15, 0.50, 0.80):
                start = max(0, min(len(arr) - chunk_len, int(pct * len(arr))))
                chunks.append(arr[start : start + chunk_len])

        vecs = []
        for chunk in chunks:
            inputs = self._processor(
                audios=chunk,
                sampling_rate=self.TARGET_SR,
                return_tensors="pt",
            )
            inputs = {k: v.to(self._device) for k, v in inputs.items()}
            with torch.no_grad():
                feats = self._model.get_audio_features(**inputs)
                if not isinstance(feats, torch.Tensor):
                    feats = getattr(feats, "pooler_output", feats[0])
                vecs.append(feats[0].detach().cpu().float().numpy())
        mean_vec = np.mean(vecs, axis=0).tolist()
        audio_vec = l2_normalize(mean_vec)

        # Zero-shot mood scoring via contrastive text pairs
        mood_scores: dict[str, float] = {}
        for axis, (pos_v, neg_v) in self._mood_text_vecs.items():
            margin = dot(audio_vec, pos_v) - dot(audio_vec, neg_v)
            mood_scores[axis] = clamp(1.0 / (1.0 + math.exp(-8.0 * margin)), 0.0, 1.0)

        # Zero-shot vocals
        vocal_scores = {lbl: dot(audio_vec, v) for lbl, v in self._vocal_text_vecs.items()}
        best_vocal, best_vs = max(vocal_scores.items(), key=lambda kv: kv[1])
        sorted_vs = sorted(vocal_scores.values(), reverse=True)
        vocals = best_vocal if (len(sorted_vs) < 2 or best_vs - sorted_vs[1] >= 0.025) else ""

        # Zero-shot genre tags
        genre_scored = [
            (tag, dot(audio_vec, tvec)) for tag, tvec in self._genre_text_vecs
        ]
        genre_scored.sort(key=lambda kv: -kv[1])
        top_tags = []
        for tag, sim in genre_scored[:6]:
            weight = clamp((sim + 0.1) / 0.55, 0.05, 1.0)
            if weight >= 0.25 or len(top_tags) < 3:
                top_tags.append({"tag": tag, "weight": round(weight, 4)})

        mood_vec = [
            mood_scores["aggressive"],
            mood_scores["sad"],
            mood_scores["happy"],
            mood_scores["relaxed"],
            mood_scores["energy"],
            mood_scores["valence"],
            0.5,  # bpm_norm filled by DSP/Essentia merger
        ]
        return {
            "model": self.name,
            "vector": audio_vec,
            "mood_vec": mood_vec,
            "energy": mood_scores["energy"],
            "valence": mood_scores["valence"],
            "vocals": vocals,
            "tags": top_tags,
        }


# ---------------------------------------------------------------------------
# Essentia / Discogs-EffNet Extractor (Optional)
# ---------------------------------------------------------------------------


class EssentiaExtractor(BaseExtractor):
    """Essentia acoustic & Discogs-EffNet extractor (gracefully skipped if absent)."""

    name = "effnet"
    TARGET_SR = 16000

    def __init__(self, models_dir: Path | None = None) -> None:
        env_dir = os.environ.get("ESSENTIA_MODELS_DIR")
        self.models_dir = models_dir or (
            Path(env_dir) if env_dir else Path.home() / ".cache" / "muse" / "essentia"
        )
        self._es: Any = None
        self._effnet: Any = None

    def is_available(self) -> bool:
        try:
            import essentia.standard  # noqa: F401

            return True
        except ImportError:
            return False

    def _ensure_loaded(self) -> None:
        if self._es is not None:
            return
        import essentia.standard as es  # type: ignore

        self._es = es
        pb = self.models_dir / "discogs-effnet-bs64-1.pb"
        if pb.is_file() and hasattr(es, "TensorflowPredictEffnetDiscogs"):
            try:
                self._effnet = es.TensorflowPredictEffnetDiscogs(
                    graphFilename=str(pb), output="PartitionedCall:1"
                )
            except Exception as err:
                LOG.warning("Essentia Discogs-EffNet weights unavailable: %s", err)

    def extract(self, audio_path: Path, track: dict[str, Any]) -> dict[str, Any]:
        self._ensure_loaded()
        import numpy as np  # type: ignore

        es = self._es
        samples, _ = load_audio_mono(audio_path, target_sr=self.TARGET_SR, max_seconds=60.0)
        arr = np.asarray(samples, dtype=np.float32)

        bpm, _, _, _, _ = es.RhythmExtractor2013(method="multifeature")(arr)
        bpm_int = int(round(clamp(float(bpm), 40.0, 240.0)))
        dyn_comp, loudness_db = es.DynamicComplexity()(arr)
        energy = clamp((float(loudness_db) + 30.0) / 28.0, 0.0, 1.0)
        _, scale, key_strength = es.KeyExtractor()(arr)
        valence = clamp(0.62 if scale == "major" else 0.36, 0.0, 1.0)
        if key_strength:
            valence = clamp(valence + (0.08 if scale == "major" else -0.08) * float(key_strength), 0.0, 1.0)

        out: dict[str, Any] = {
            "model": self.name,
            "bpm": bpm_int,
            "energy": energy,
            "valence": valence,
            "mood_vec": [
                clamp(energy * (1.0 - valence) * 1.1, 0.0, 1.0),
                clamp((1.0 - energy) * (1.0 - valence) * 1.1, 0.0, 1.0),
                clamp(energy * valence * 1.1, 0.0, 1.0),
                clamp((1.0 - energy) * (1.0 - min(1.0, float(dyn_comp) / 10.0)), 0.0, 1.0),
                energy,
                valence,
                bpm_to_norm(bpm_int),
            ],
        }
        if self._effnet is not None:
            emb = self._effnet(arr)
            if emb is not None and len(emb) > 0:
                mean_emb = np.mean(emb, axis=0).tolist()
                out["vector"] = l2_normalize(mean_emb)
        return out


# ---------------------------------------------------------------------------
# MERT Extractor (Optional: m-a-p/MERT-v1-95M)
# ---------------------------------------------------------------------------


class MertExtractor(BaseExtractor):
    """Optional MERT-v1-95M music representation extractor."""

    name = "mert"
    DEFAULT_MODEL = "m-a-p/MERT-v1-95M"
    TARGET_SR = 24000

    def __init__(self, device: str = "auto", model_id: str | None = None) -> None:
        self.requested_device = device
        self.model_id = model_id or os.environ.get("MUSE_MERT_MODEL", self.DEFAULT_MODEL)
        self._device = "cpu"
        self._model: Any = None
        self._processor: Any = None

    def is_available(self) -> bool:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401

            return True
        except ImportError:
            return False

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        from transformers import AutoModel, Wav2Vec2FeatureExtractor  # type: ignore

        self._device = resolve_torch_device(self.requested_device)
        LOG.info("Loading MERT model %s on %s...", self.model_id, self._device)
        self._processor = Wav2Vec2FeatureExtractor.from_pretrained(
            self.model_id, trust_remote_code=True
        )
        self._model = AutoModel.from_pretrained(
            self.model_id, trust_remote_code=True
        ).to(self._device)
        self._model.eval()

    def extract(self, audio_path: Path, track: dict[str, Any]) -> dict[str, Any]:
        self._ensure_loaded()
        import numpy as np  # type: ignore
        import torch  # type: ignore

        samples, _ = load_audio_mono(audio_path, target_sr=self.TARGET_SR, max_seconds=20.0)
        arr = np.asarray(samples, dtype=np.float32)
        inputs = self._processor(arr, sampling_rate=self.TARGET_SR, return_tensors="pt")
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        with torch.no_grad():
            outputs = self._model(**inputs, output_hidden_states=True)
            hidden = outputs.last_hidden_state.mean(dim=1)[0].detach().cpu().float().tolist()
        return {
            "model": self.name,
            "vector": l2_normalize(hidden),
        }


# ---------------------------------------------------------------------------
# Device Auto-Detection & Extractor Pipeline
# ---------------------------------------------------------------------------


def resolve_torch_device(requested: str = "auto") -> str:
    """Auto-detect CUDA GPU with graceful CPU fallback + sensible CPU thread count."""
    req = (requested or "auto").strip().lower()
    try:
        import torch  # type: ignore

        has_cuda = bool(torch.cuda.is_available())
        if req == "cuda" and has_cuda:
            return "cuda"
        if req == "auto" and has_cuda:
            return "cuda"
        # Graceful CPU fallback: configure reasonable thread count (e.g. Ryzen 7 7840HS 16 threads)
        cores = os.cpu_count() or 4
        threads = max(1, min(cores, 16))
        try:
            torch.set_num_threads(threads)
        except RuntimeError:
            pass
        return "cpu"
    except ImportError:
        return "cpu"


def build_extractors(
    models_spec: str = "auto",
    device: str = "auto",
) -> list[BaseExtractor]:
    """Instantiate requested available extractors, falling back cleanly to DSP."""
    spec = (models_spec or "auto").strip().lower()
    if spec == "auto":
        names = ["clap", "effnet"]
    else:
        names = [m.strip() for m in spec.split(",") if m.strip()]

    registry: dict[str, Callable[[], BaseExtractor]] = {
        "clap": lambda: ClapExtractor(device=device),
        "effnet": lambda: EssentiaExtractor(),
        "mert": lambda: MertExtractor(device=device),
        "dsp": lambda: DspFallbackExtractor(),
    }

    active: list[BaseExtractor] = []
    for name in names:
        factory = registry.get(name)
        if not factory:
            LOG.warning("Unknown extractor '%s' ignored", name)
            continue
        ext = factory()
        if ext.is_available():
            active.append(ext)
        else:
            LOG.info("Extractor '%s' skipped (optional dependencies unavailable)", name)

    if not active:
        LOG.info("Falling back to deterministic DSP extractor")
        active.append(DspFallbackExtractor())
    return active


def merge_extractor_outputs(
    track: dict[str, Any],
    outputs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Merge multi-extractor outputs into one canonical JSONL v2 track record.

    Preserves CLAP 512-d vector whenever CLAP is present so cosine similarity with
    `clap_presets` stays dimension-compatible, while combining BPM/mood/tags from
    Essentia and DSP.
    """
    dsp_out = outputs.get("dsp") or {}
    clap_out = outputs.get("clap") or {}
    eff_out = outputs.get("effnet") or {}
    mert_out = outputs.get("mert") or {}

    # Choose primary vector (CLAP preferred for preset alignment)
    vector: list[float] = []
    used_models: list[str] = []
    if clap_out.get("vector"):
        vector = clap_out["vector"]
        used_models.append("clap")
    if eff_out:
        if not vector and eff_out.get("vector"):
            vector = eff_out["vector"]
        used_models.append("effnet")
    if mert_out.get("vector"):
        if not vector:
            vector = mert_out["vector"]
        used_models.append("mert")
    if not vector and dsp_out.get("vector"):
        vector = dsp_out["vector"]
        if not used_models:
            used_models.append("dsp")

    model_label = "+".join(used_models) if used_models else "dsp"

    # BPM preference: Essentia -> DSP
    bpm = int(eff_out.get("bpm") or dsp_out.get("bpm") or 0)
    bpm_n = bpm_to_norm(bpm)

    # Mood blending across available sources (weighted average)
    mood_sources: list[tuple[float, list[float]]] = []
    if clap_out.get("mood_vec"):
        mood_sources.append((0.60, clap_out["mood_vec"]))
    if eff_out.get("mood_vec"):
        mood_sources.append((0.30, eff_out["mood_vec"]))
    if dsp_out.get("mood_vec"):
        mood_sources.append((0.20 if mood_sources else 1.0, dsp_out["mood_vec"]))

    if mood_sources:
        w_sum = sum(w for w, _ in mood_sources)
        mood_vec = [
            sum(w * mv[i] for w, mv in mood_sources if len(mv) > i) / w_sum
            for i in range(7)
        ]
    else:
        mood_vec = [0.5] * 7
    if bpm > 0:
        mood_vec[6] = bpm_n

    energy = clamp(mood_vec[4], 0.0, 1.0)
    valence = clamp(mood_vec[5], 0.0, 1.0)

    # Vocals preference: CLAP -> EffNet -> DSP
    vocals = sanitize_vocals(
        clap_out.get("vocals") or eff_out.get("vocals") or dsp_out.get("vocals") or ""
    )

    # Merge tags
    merged_tags: list[dict[str, Any]] = []
    for src in (clap_out, eff_out, dsp_out):
        merged_tags.extend(src.get("tags") or [])
    tags = sanitize_tags(merged_tags, limit=10)

    rec: dict[str, Any] = {
        "artist": track.get("artist", ""),
        "title": track.get("title", ""),
        "tid": track.get("tid"),
        "model": model_label,
        "vector": vector,
        "mood_vec": mood_vec,
        "energy": energy,
        "valence": valence,
        "bpm": bpm,
        "vocals": vocals,
        "tags": tags,
    }
    return sanitize_track_record(rec)


# ---------------------------------------------------------------------------
# 2D Map Projection (UMAP if installed, else PCA) & K-Means Clustering
# ---------------------------------------------------------------------------


def _pca_2d_pure_python(matrix: list[list[float]]) -> list[tuple[float, float]]:
    """Deterministic 2D PCA via centered power iteration (pure Python stdlib)."""
    n = len(matrix)
    if n == 0:
        return []
    if n == 1:
        return [(0.0, 0.0)]
    d = len(matrix[0])
    if d == 0:
        return [(0.0, 0.0) for _ in range(n)]

    means = [sum(matrix[i][j] for i in range(n)) / n for j in range(d)]
    centered = [[matrix[i][j] - means[j] for j in range(d)] for i in range(n)]

    if n == 2:
        # Project onto difference axis
        diff = [centered[1][j] - centered[0][j] for j in range(d)]
        if sum(x * x for x in diff) <= 1e-18:
            return [(-0.5, 0.0), (0.5, 0.0)]
        return [(-1.0, 0.0), (1.0, 0.0)]

    def _mat_t_mat_vec(v: list[float]) -> list[float]:
        # Compute X^T (X v)
        xv = [sum(centered[i][j] * v[j] for j in range(d)) for i in range(n)]
        out = [0.0] * d
        for i in range(n):
            val = xv[i]
            row = centered[i]
            for j in range(d):
                out[j] += row[j] * val
        return out

    rng = random.Random(42)
    components: list[list[float]] = []
    for _ in range(2):
        v = l2_normalize([rng.gauss(0.0, 1.0) for _ in range(d)])
        for _ in range(25):
            w = _mat_t_mat_vec(v)
            for prev in components:
                proj = dot(w, prev)
                w = [w[j] - proj * prev[j] for j in range(d)]
            norm_sq = sum(x * x for x in w)
            if norm_sq <= 1e-18:
                break
            inv = 1.0 / math.sqrt(norm_sq)
            v = [x * inv for x in w]
        components.append(v)

    coords = []
    c0, c1 = components[0], components[1]
    for row in centered:
        coords.append((dot(row, c0), dot(row, c1)))
    return coords


def _kmeans_pure_python(matrix: list[list[float]], k: int, seed: int = 42) -> list[int]:
    """Deterministic K-Means++ clustering in pure Python stdlib."""
    n = len(matrix)
    if n == 0:
        return []
    k = max(1, min(k, n))
    if k == 1:
        return [0] * n

    rng = random.Random(seed)
    d = len(matrix[0])
    centroids: list[list[float]] = [list(matrix[0])]

    def dist_sq(a: list[float], b: list[float]) -> float:
        return sum((a[j] - b[j]) ** 2 for j in range(d))

    # K-Means++ initialization
    for _ in range(1, k):
        dists = [min(dist_sq(row, c) for c in centroids) for row in matrix]
        total = sum(dists)
        if total <= 1e-18:
            centroids.append(list(matrix[len(centroids) % n]))
            continue
        r = rng.random() * total
        acc = 0.0
        chosen = n - 1
        for idx, dv in enumerate(dists):
            acc += dv
            if acc >= r:
                chosen = idx
                break
        centroids.append(list(matrix[chosen]))

    labels = [0] * n
    for _ in range(20):
        changed = False
        for i, row in enumerate(matrix):
            best = min(range(k), key=lambda c: dist_sq(row, centroids[c]))
            if best != labels[i]:
                labels[i] = best
                changed = True
        if not changed:
            break
        for c in range(k):
            members = [matrix[i] for i in range(n) if labels[i] == c]
            if members:
                m_len = len(members)
                centroids[c] = [sum(row[j] for row in members) / m_len for j in range(d)]
    return labels


def compute_2d_map_and_clusters(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute `map_x`, `map_y` in [-1, 1], `cluster_id`, and `map_model` in-place."""
    if not records:
        return records

    # Build aligned feature matrix (use vector if uniform dim, else mood_vec)
    dims = {len(r.get("vector") or []) for r in records}
    if len(dims) == 1 and next(iter(dims)) > 0:
        matrix = [list(r["vector"]) for r in records]
    else:
        matrix = [list(r.get("mood_vec") or [0.5] * 7) for r in records]

    n = len(records)
    base_model = records[0].get("model") or "dsp"
    map_prefix = "pca"
    coords: list[tuple[float, float]] | None = None

    # Try UMAP if installed and enough points
    if n >= 5:
        try:
            import numpy as np  # type: ignore
            import umap  # type: ignore

            arr = np.asarray(matrix, dtype=np.float32)
            reducer = umap.UMAP(
                n_components=2,
                n_neighbors=min(15, max(2, n - 1)),
                min_dist=0.1,
                metric="cosine",
                random_state=42,
            )
            emb2 = reducer.fit_transform(arr)
            coords = [(float(p[0]), float(p[1])) for p in emb2]
            map_prefix = "umap"
        except Exception as err:
            LOG.debug("UMAP unavailable or skipped (%s), using PCA fallback", err)

    if coords is None:
        try:
            import numpy as np  # type: ignore

            arr = np.asarray(matrix, dtype=np.float64)
            if n == 1:
                coords = [(0.0, 0.0)]
            else:
                centered = arr - arr.mean(axis=0, keepdims=True)
                u, s, _ = np.linalg.svd(centered, full_matrices=False)
                x = u[:, 0] * s[0] if len(s) >= 1 else np.zeros(n)
                y = u[:, 1] * s[1] if len(s) >= 2 else np.zeros(n)
                coords = [(float(x[i]), float(y[i])) for i in range(n)]
        except ImportError:
            coords = _pca_2d_pure_python(matrix)

    # Normalize coordinates to [-1.0, 1.0]
    max_x = max((abs(c[0]) for c in coords), default=0.0)
    max_y = max((abs(c[1]) for c in coords), default=0.0)
    norm_coords = [
        (
            round(clamp(c[0] / max_x if max_x > 1e-9 else 0.0, -1.0, 1.0), 5),
            round(clamp(c[1] / max_y if max_y > 1e-9 else 0.0, -1.0, 1.0), 5),
        )
        for c in coords
    ]

    # K-Means cluster_id
    k = max(1, min(8, int(round(math.sqrt(n / 2.0))) or 1, n))
    labels: list[int] | None = None
    if k > 1:
        try:
            import numpy as np  # type: ignore
            from sklearn.cluster import KMeans  # type: ignore

            km = KMeans(n_clusters=k, n_init="auto", random_state=42)
            labels = [int(x) for x in km.fit_predict(np.asarray(matrix, dtype=np.float32))]
        except Exception:
            labels = None
    if labels is None:
        labels = _kmeans_pure_python(matrix, k, seed=42)

    for rec, (mx, my), cid in zip(records, norm_coords, labels):
        rec["map_x"] = mx
        rec["map_y"] = my
        rec["cluster_id"] = int(cid)
        rec["map_model"] = f"{map_prefix}:{rec.get('model') or base_model}"
    return records


# ---------------------------------------------------------------------------
# Manifest Loading (JSON / CSV / SQLite DB)
# ---------------------------------------------------------------------------


def load_manifest(
    manifest_path: Path | None = None,
    db_path: Path | None = None,
    *,
    limit: int | None = None,
    include_without_path: bool = False,
) -> list[dict[str, Any]]:
    """Load pending tracks from JSON manifest, CSV manifest, or Muse SQLite DB."""
    tracks: list[dict[str, Any]] = []

    if manifest_path is not None:
        mp = Path(manifest_path)
        suffix = mp.suffix.lower()
        if suffix == ".json":
            raw = json.loads(mp.read_text(encoding="utf-8"))
            items = raw.get("tracks", []) if isinstance(raw, dict) else raw
            for item in items:
                if not isinstance(item, dict):
                    continue
                tid = item.get("tid")
                tracks.append(
                    {
                        "tid": int(tid) if isinstance(tid, int) and not isinstance(tid, bool) else None,
                        "artist": str(item.get("artist") or "").strip(),
                        "title": str(item.get("title") or "").strip(),
                        "path": str(item.get("path") or "").strip(),
                        "gdrive_ref": str(item.get("gdrive_ref") or "").strip(),
                    }
                )
        elif suffix == ".csv":
            with mp.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    tid_raw = (row.get("tid") or "").strip()
                    tid = int(tid_raw) if tid_raw.isdigit() else None
                    tracks.append(
                        {
                            "tid": tid,
                            "artist": str(row.get("artist") or "").strip(),
                            "title": str(row.get("title") or "").strip(),
                            "path": str(row.get("path") or "").strip(),
                            "gdrive_ref": str(row.get("gdrive_ref") or "").strip(),
                        }
                    )
        else:
            raise ValueError(f"Unsupported manifest format: {mp.suffix} (expected .json or .csv)")

    if db_path is not None:
        con = sqlite3.connect(str(db_path))
        con.row_factory = sqlite3.Row
        try:
            tables = {
                r[0] for r in con.execute("select name from sqlite_master where type='table'")
            }
            has_enrich = "enrich_state" in tables
            has_emb = "embeddings" in tables
            where = ["1=1"]
            if not include_without_path:
                where.append("coalesce(t.path, '') != ''")
            if has_enrich and has_emb:
                sql = f"""
                    select t.id as tid, t.artist, t.title, t.path
                    from tracks t
                    left join enrich_state es on es.tid = t.id
                    left join embeddings e on e.tid = t.id
                    where {' and '.join(where)}
                      and (coalesce(es.audio_at, 0) = 0 or e.tid is null)
                    order by t.id asc
                """
            else:
                sql = f"""
                    select t.id as tid, t.artist, t.title, t.path
                    from tracks t
                    where {' and '.join(where)}
                    order by t.id asc
                """
            for row in con.execute(sql):
                p = str(row["path"] or "").strip()
                tracks.append(
                    {
                        "tid": int(row["tid"]),
                        "artist": str(row["artist"] or "").strip(),
                        "title": str(row["title"] or "").strip(),
                        "path": p,
                        "gdrive_ref": p if p.startswith("gdrive/") else "",
                    }
                )
        finally:
            con.close()

    if limit is not None and limit > 0:
        tracks = tracks[:limit]
    return tracks


# ---------------------------------------------------------------------------
# Google Drive via rclone (Batch Fetch + Delta Upload)
# ---------------------------------------------------------------------------


def resolve_meta_remote(
    gdrive_remote: str,
    filename: str,
    *,
    style: str = "sibling",
) -> str:
    """Resolve remote path for meta files (`pending_audio.json`, `features_delta.jsonl`).

    style='sibling': `gdrive:muse/audio` -> `gdrive:muse/meta/<filename>`
    style='sub':     `gdrive:muse/audio` -> `gdrive:muse/audio/_meta/<filename>`
    """
    remote = gdrive_remote.rstrip("/")
    if style == "sub":
        return f"{remote}/_meta/{filename}"
    if ":" in remote:
        prefix, rest = remote.split(":", 1)
        parts = [p for p in rest.split("/") if p]
        parent = "/".join(parts[:-1]) if len(parts) > 1 else ""
        return f"{prefix}:{parent}/meta/{filename}" if parent else f"{prefix}:meta/{filename}"
    parent = str(Path(remote).parent)
    return f"{parent}/meta/{filename}"


def resolve_upload_remote(
    gdrive_remote: str | None,
    upload_remote: str | None = None,
    filename: str = "features_delta.jsonl",
) -> str | None:
    if upload_remote:
        up = upload_remote.strip()
        if up.endswith("/"):
            return f"{up}{filename}"
        if not up.lower().endswith(".jsonl"):
            return f"{up.rstrip('/')}/{filename}"
        return up
    if gdrive_remote:
        return resolve_meta_remote(gdrive_remote, filename, style="sibling")
    return None


def rclone_copyto(
    src: str,
    dst: str,
    *,
    rclone_bin: str = "rclone",
    rclone_conf: str | Path | None = None,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    cmd = [rclone_bin, "copyto"]
    if rclone_conf:
        cmd.extend(["--config", str(rclone_conf)])
    cmd.extend([src, dst])
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout)


def resolve_gdrive_audio_src(gdrive_remote: str, gdrive_ref: str) -> str:
    rel = gdrive_ref.strip()
    if rel.startswith("gdrive/"):
        rel = rel[len("gdrive/") :]
    return f"{gdrive_remote.rstrip('/')}/{rel.lstrip('/')}"


# ---------------------------------------------------------------------------
# 30-Second Preview Fetcher (Deezer -> iTunes Search API)
# ---------------------------------------------------------------------------


def _match_score(target_artist: str, target_title: str, cand_artist: str, cand_title: str) -> float:
    ta, tt = norm_text(target_artist), norm_text(target_title)
    ca, ct = norm_text(cand_artist), norm_text(cand_title)
    if not ca or not ct:
        return 0.0
    score = 0.0
    if ta == ca:
        score += 1.0
    elif ta and (ta in ca or ca in ta):
        score += 0.6
    if tt == ct:
        score += 1.0
    elif tt and (tt in ct or ct in tt):
        score += 0.6
    return score


def parse_deezer_preview_response(
    payload: dict[str, Any],
    artist: str,
    title: str,
) -> str | None:
    """Extract best matching 30s preview URL from a Deezer search API response."""
    items = payload.get("data")
    if not isinstance(items, list):
        return None
    best_url: str | None = None
    best_score = -1.0
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("preview") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        c_artist = str((item.get("artist") or {}).get("name") or "")
        c_title = str(item.get("title") or item.get("title_short") or "")
        sc = _match_score(artist, title, c_artist, c_title)
        if sc > best_score:
            best_score = sc
            best_url = url
    return best_url if best_score >= 0.6 else None


def parse_itunes_preview_response(
    payload: dict[str, Any],
    artist: str,
    title: str,
) -> str | None:
    """Extract best matching 30s preview URL from an iTunes Search API response."""
    items = payload.get("results")
    if not isinstance(items, list):
        return None
    best_url: str | None = None
    best_score = -1.0
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("previewUrl") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        c_artist = str(item.get("artistName") or "")
        c_title = str(item.get("trackName") or "")
        sc = _match_score(artist, title, c_artist, c_title)
        if sc > best_score:
            best_score = sc
            best_url = url
    return best_url if best_score >= 0.6 else None


def _http_get_json(url: str, timeout: int = 12) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "MuseAudioWorker/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def find_preview_url(artist: str, title: str, timeout: int = 12) -> str | None:
    """Search Deezer first, then iTunes Search API for a 30s preview audio URL."""
    query = f"{artist} {title}".strip()
    if not query:
        return None
    q_enc = urllib.parse.quote(query)

    # 1. Deezer
    try:
        dz = _http_get_json(f"https://api.deezer.com/search?q={q_enc}&limit=5", timeout=timeout)
        url = parse_deezer_preview_response(dz, artist, title)
        if url:
            return url
    except Exception as err:
        LOG.debug("Deezer preview search failed for %s - %s: %s", artist, title, err)

    # 2. iTunes
    try:
        it = _http_get_json(
            f"https://itunes.apple.com/search?media=music&entity=song&limit=5&term={q_enc}",
            timeout=timeout,
        )
        url = parse_itunes_preview_response(it, artist, title)
        if url:
            return url
    except Exception as err:
        LOG.debug("iTunes preview search failed for %s - %s: %s", artist, title, err)

    return None


def download_preview_to_dir(url: str, temp_dir: Path, stem: str, timeout: int = 20) -> Path:
    """Download a 30s preview into temp_dir and return the local file path."""
    req = urllib.request.Request(url, headers={"User-Agent": "MuseAudioWorker/2.0"})
    parsed_ext = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    ext = parsed_ext if parsed_ext in (".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac") else ".mp3"
    dst = temp_dir / f"{stem}{ext}"
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(15 * 1024 * 1024)
    if not data:
        raise ValueError(f"Empty preview response from {url}")
    dst.write_bytes(data)
    return dst


# ---------------------------------------------------------------------------
# JSONL Serialization & Muse HTTP Push
# ---------------------------------------------------------------------------


def write_jsonl(
    out_path: Path,
    records: list[dict[str, Any]],
    *,
    presets_record: dict[str, Any] | None = None,
) -> int:
    """Write canonical v2 JSONL (optional `clap_presets` header + track lines)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with out_path.open("w", encoding="utf-8") as fh:
        if presets_record is not None:
            fh.write(
                json.dumps(
                    presets_record,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
                + "\n"
            )
            written += 1
        for rec in records:
            clean = sanitize_track_record(rec)
            fh.write(
                json.dumps(
                    clean,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                )
                + "\n"
            )
            written += 1
    return written


def push_features_to_muse(
    jsonl_path: Path,
    push_url: str,
    password: str | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Push `features_delta.jsonl` to Muse `POST /api/features` (with optional login)."""
    jsonl_path = Path(jsonl_path)
    parsed = urllib.parse.urlsplit(push_url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"Invalid --push-url: {push_url}")

    base = f"{parsed.scheme}://{parsed.netloc}"
    features_url = push_url.strip()
    if not parsed.path or parsed.path == "/":
        features_url = f"{base}/api/features"

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    if password:
        login_url = f"{base}/api/login"
        body = json.dumps({"password": password}).encode("utf-8")
        login_req = urllib.request.Request(
            login_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Wave": "1",
                "Origin": base,
            },
        )
        with opener.open(login_req, timeout=timeout) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"Muse login failed with HTTP {resp.status}")

    boundary = f"----MuseWorkerBoundary{uuid.uuid4().hex}"
    file_bytes = jsonl_path.read_bytes()
    parts = [
        f"--{boundary}\r\n".encode("ascii"),
        (
            f'Content-Disposition: form-data; name="file"; filename="{jsonl_path.name}"\r\n'
            "Content-Type: application/x-ndjson\r\n\r\n"
        ).encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}--\r\n".encode("ascii"),
    ]
    payload = b"".join(parts)

    upload_req = urllib.request.Request(
        features_url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Wave": "1",
            "Origin": base,
        },
    )
    with opener.open(upload_req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {"ok": True}


# ---------------------------------------------------------------------------
# Local HTTP Vibe-Encoder Server (--serve-vibe 127.0.0.1:8769)
# ---------------------------------------------------------------------------


def fallback_text_encode(text: str, dim: int = 64) -> list[float]:
    """Deterministic zero-dep text projection fallback when CLAP is unavailable."""
    tokens = re.findall(r"[a-zа-яё0-9]+", norm_text(text))
    vec = [0.0] * dim
    for tok in tokens or [norm_text(text)]:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        for i in range(dim):
            b = digest[i % len(digest)]
            sign = 1.0 if ((b >> (i % 7)) & 1) else -1.0
            vec[i] += sign * ((b / 255.0) + 0.1)
    return round_vec(l2_normalize(vec), 5)


def create_vibe_server(
    host: str,
    port: int,
    encode_fn: Callable[[str], list[float]],
    model_name: str,
) -> ThreadingHTTPServer:
    """Create a tiny HTTP server exposing `POST /encode` and `GET /health`."""

    class VibeHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] == "/health":
                self._send_json(200, {"ok": True, "model": model_name})
            else:
                self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] != "/encode":
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > 64 * 1024:
                self._send_json(400, {"error": "Request body required (max 64 KiB)"})
                return
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"error": "Invalid JSON body"})
                return
            text = str(body.get("text") or "").strip() if isinstance(body, dict) else ""
            if not text:
                self._send_json(400, {"error": "Field 'text' must be a non-empty string"})
                return
            try:
                vec = round_vec(encode_fn(text), 5)
            except Exception as err:
                self._send_json(500, {"error": str(err)})
                return
            self._send_json(200, {"vector": vec, "model": model_name})

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            LOG.debug("vibe-server: " + format, *args)

    return ThreadingHTTPServer((host, port), VibeHandler)


def serve_vibe(bind: str, device: str = "auto", models_spec: str = "clap") -> None:
    if ":" in bind:
        host, port_s = bind.rsplit(":", 1)
        port = int(port_s)
    else:
        host, port = bind, 8769

    clap = ClapExtractor(device=device)
    if "dsp" not in models_spec.lower() and clap.is_available():
        clap._ensure_loaded()
        encode_fn = clap.encode_text
        model_name = clap.model_id
    else:
        LOG.warning("CLAP unavailable; serving deterministic fallback text encoder")
        encode_fn = fallback_text_encode
        model_name = "dsp-text-fallback"

    server = create_vibe_server(host, port, encode_fn, model_name)
    LOG.info("Muse Vibe Encoder listening on http://%s:%d (model=%s)", host, port, model_name)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# ---------------------------------------------------------------------------
# Main Batch Extraction Pipeline
# ---------------------------------------------------------------------------


def _resolve_local_path(track: dict[str, Any], base_dirs: list[Path]) -> Path | None:
    raw = str(track.get("path") or "").strip()
    if not raw or raw.startswith("gdrive/"):
        return None
    p = Path(raw)
    if p.is_file():
        return p
    for base in base_dirs:
        cand = base / raw
        if cand.is_file():
            return cand
    return None


@dataclass
class RunStats:
    total: int = 0
    processed: int = 0
    skipped: int = 0
    failed: int = 0
    presets_written: bool = False
    uploaded: bool = False
    pushed: bool = False
    errors: list[str] = field(default_factory=list)


def run_pipeline(
    tracks: list[dict[str, Any]],
    out_path: Path,
    *,
    extractors: list[BaseExtractor],
    base_dirs: list[Path] | None = None,
    gdrive_remote: str | None = None,
    rclone_conf: str | Path | None = None,
    rclone_bin: str = "rclone",
    upload_remote: str | None = None,
    no_upload: bool = False,
    use_previews: bool = False,
    compute_map: bool = False,
    batch_size: int = 20,
    push_url: str | None = None,
    push_password: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, RunStats]:
    """Execute batched extraction, optional 2D mapping, JSONL output, upload & push."""
    stats = RunStats(total=len(tracks))
    search_dirs = base_dirs or [Path.cwd()]

    # Ensure DSP is available as a helper for BPM/fallback whenever non-DSP extractors run
    dsp_helper = next((e for e in extractors if isinstance(e, DspFallbackExtractor)), None)
    if dsp_helper is None:
        dsp_helper = DspFallbackExtractor()

    records: list[dict[str, Any]] = []
    batch_size = max(1, int(batch_size))

    for batch_start in range(0, len(tracks), batch_size):
        batch = tracks[batch_start : batch_start + batch_size]
        with tempfile.TemporaryDirectory(prefix="muse_audio_batch_") as tmp_str:
            tmp_dir = Path(tmp_str)
            for idx, track in enumerate(batch):
                local_file = _resolve_local_path(track, search_dirs)

                # 2. Fetch from GDrive via rclone into temp batch dir
                if local_file is None and gdrive_remote:
                    gref = track.get("gdrive_ref") or (
                        track.get("path") if str(track.get("path") or "").startswith("gdrive/") else ""
                    )
                    if gref:
                        ext = Path(gref).suffix or ".mp3"
                        dst = tmp_dir / f"gd_{batch_start + idx}{ext}"
                        src = resolve_gdrive_audio_src(gdrive_remote, gref)
                        try:
                            rclone_copyto(
                                src,
                                str(dst),
                                rclone_bin=rclone_bin,
                                rclone_conf=rclone_conf,
                            )
                            if dst.is_file():
                                local_file = dst
                        except Exception as err:
                            LOG.warning("rclone fetch failed for %s: %s", gref, err)

                # 3. Optional 30s preview fallback (Deezer / iTunes)
                if local_file is None and use_previews:
                    preview_url = find_preview_url(
                        track.get("artist", ""), track.get("title", "")
                    )
                    if preview_url:
                        try:
                            local_file = download_preview_to_dir(
                                preview_url, tmp_dir, f"prev_{batch_start + idx}"
                            )
                        except Exception as err:
                            LOG.warning(
                                "Preview download failed for %s - %s: %s",
                                track.get("artist"),
                                track.get("title"),
                                err,
                            )

                if local_file is None:
                    stats.skipped += 1
                    continue

                outputs: dict[str, dict[str, Any]] = {}
                for ext in extractors:
                    try:
                        outputs[ext.name] = ext.extract(local_file, track)
                    except Exception as err:
                        LOG.warning(
                            "Extractor %s failed on %s - %s: %s",
                            ext.name,
                            track.get("artist"),
                            track.get("title"),
                            err,
                        )
                        stats.errors.append(f"{ext.name}: {err}")

                # Fill BPM/acoustic baseline via DSP when primary extractors didn't set BPM
                if "dsp" not in outputs and not any(o.get("bpm") for o in outputs.values()):
                    try:
                        outputs["dsp"] = dsp_helper.extract(local_file, track)
                    except Exception as err:
                        LOG.debug("DSP helper skipped on %s: %s", local_file, err)

                if not outputs:
                    stats.failed += 1
                    continue

                records.append(merge_extractor_outputs(track, outputs))
                stats.processed += 1

    # Optional 2D UMAP/PCA map + K-Means cluster_id
    if compute_map and records:
        compute_2d_map_and_clusters(records)

    # Optional CLAP presets header line
    presets_record: dict[str, Any] | None = None
    clap_ext = next((e for e in extractors if isinstance(e, ClapExtractor)), None)
    if clap_ext is not None:
        try:
            presets_record = clap_ext.encode_presets(CURATED_CLAP_PRESETS)
            stats.presets_written = True
        except Exception as err:
            LOG.warning("Failed to encode CLAP presets: %s", err)

    if records or presets_record is not None:
        write_jsonl(out_path, records, presets_record=presets_record)

        # Upload features_delta.jsonl back to GDrive if configured
        if not no_upload and (upload_remote or gdrive_remote):
            target = resolve_upload_remote(gdrive_remote, upload_remote, out_path.name)
            if target:
                try:
                    rclone_copyto(
                        str(out_path),
                        target,
                        rclone_bin=rclone_bin,
                        rclone_conf=rclone_conf,
                    )
                    stats.uploaded = True
                    LOG.info("Uploaded %s -> %s", out_path, target)
                except Exception as err:
                    LOG.error("Failed to upload %s to %s: %s", out_path, target, err)
                    stats.errors.append(f"upload: {err}")

        # Optional direct HTTP push to Muse /api/features
        if push_url:
            try:
                push_features_to_muse(out_path, push_url, password=push_password)
                stats.pushed = True
                LOG.info("Pushed %s -> %s", out_path, push_url)
            except Exception as err:
                LOG.error("Failed to push %s to %s: %s", out_path, push_url, err)
                stats.errors.append(f"push: {err}")

    return records, presets_record, stats


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Muse RecSys v2 Audio Feature Extraction Worker (GPU/CPU/DSP)"
    )
    p.add_argument(
        "--manifest",
        type=Path,
        help="Path to pending_audio.json or audio.csv manifest",
    )
    p.add_argument(
        "--db",
        type=Path,
        help="Optional path to Muse SQLite DB (e.g. data/wave.db)",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("features_delta.jsonl"),
        help="Output JSONL v2 path (default: features_delta.jsonl)",
    )
    p.add_argument(
        "--device",
        choices=("auto", "cuda", "cpu"),
        default="auto",
        help="Compute device (default: auto)",
    )
    p.add_argument(
        "--models",
        default="auto",
        help="Comma-separated extractors: auto, effnet, clap, mert, dsp (default: auto)",
    )
    p.add_argument(
        "--gdrive-remote",
        default=None,
        help="rclone remote for audio archive, e.g. gdrive:muse/audio",
    )
    p.add_argument(
        "--rclone-conf",
        type=Path,
        default=None,
        help="Optional path to rclone.conf",
    )
    p.add_argument(
        "--upload-remote",
        default=None,
        help="Override rclone destination for features_delta.jsonl",
    )
    p.add_argument(
        "--no-upload",
        action="store_true",
        help="Do not upload features_delta.jsonl back to GDrive",
    )
    p.add_argument(
        "--previews",
        action="store_true",
        help="Fetch 30s previews via Deezer/iTunes when local/GDrive audio is missing",
    )
    p.add_argument(
        "--push-url",
        default=None,
        help="Optional Muse URL to push features directly (e.g. https://muse.example/api/features)",
    )
    p.add_argument(
        "--push-password",
        default=None,
        help="Optional Muse password for /api/login before --push-url upload",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Max number of tracks to process",
    )
    p.add_argument(
        "--batch-size",
        type=int,
        default=20,
        help="Batch size for GDrive temp download/cleanup (default: 20)",
    )
    p.add_argument(
        "--compute-map",
        action="store_true",
        help="Compute 2D UMAP (or PCA fallback) map_x/map_y and K-Means cluster_id",
    )
    p.add_argument(
        "--serve-vibe",
        default=None,
        metavar="HOST:PORT",
        help="Run tiny local HTTP vibe-encoder server (e.g. 127.0.0.1:8769) exposing POST /encode",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(levelname)s] %(message)s",
    )

    if args.serve_vibe:
        serve_vibe(args.serve_vibe, device=args.device, models_spec=args.models)
        return 0

    if not args.manifest and not args.db:
        parser.error("Provide --manifest <pending_audio.json|audio.csv> and/or --db <wave.db>")

    tracks = load_manifest(
        args.manifest,
        args.db,
        limit=args.limit,
        include_without_path=args.previews,
    )
    base_dirs = [Path.cwd()]
    if args.manifest:
        base_dirs.insert(0, args.manifest.resolve().parent)
    if args.db:
        base_dirs.insert(0, args.db.resolve().parent)

    extractors = build_extractors(args.models, device=args.device)
    LOG.info(
        "Muse Audio Worker: %d tracks, extractors=%s, device=%s",
        len(tracks),
        [e.name for e in extractors],
        args.device,
    )

    records, _, stats = run_pipeline(
        tracks,
        args.out,
        extractors=extractors,
        base_dirs=base_dirs,
        gdrive_remote=args.gdrive_remote,
        rclone_conf=args.rclone_conf,
        upload_remote=args.upload_remote,
        no_upload=args.no_upload,
        use_previews=args.previews,
        compute_map=args.compute_map,
        batch_size=args.batch_size,
        push_url=args.push_url,
        push_password=args.push_password,
    )
    LOG.info(
        "Done: processed=%d/%d skipped=%d failed=%d presets=%s uploaded=%s pushed=%s out=%s",
        stats.processed,
        stats.total,
        stats.skipped,
        stats.failed,
        stats.presets_written,
        stats.uploaded,
        stats.pushed,
        args.out,
    )
    return 0 if (stats.processed > 0 or stats.total == 0 or stats.presets_written) else 1


if __name__ == "__main__":
    raise SystemExit(main())
