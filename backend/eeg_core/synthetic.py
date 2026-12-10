"""Browser-matched synthetic EEG presets (ported from the reference site)."""

from __future__ import annotations

import math
from typing import Any

import mne
import numpy as np

TWO_PI = 2 * math.pi

PRESET_CATALOG: list[dict[str, Any]] = [
    {
        "id": "rest",
        "name": "Resting state: eyes open → eyes closed",
        "short": "Resting EO → EC",
        "description": "A classic Berger-effect recording. Alpha (≈10 Hz) is strongest over the occipital lobe and jumps up when the eyes close.",
        "paradigm": "Resting state",
        "fs": 256,
        "duration": 30,
        "labels": ["Fp1", "Fp2", "C3", "C4", "O1", "O2"],
        "line_freq": 50,
        "contains": [
            "DC offsets of up to ±200 µV",
            "Slow drift",
            "50 Hz power-line hum",
            "Eye blinks in Fp1/Fp2 (0–15 s)",
            "Alpha rhythm, larger with eyes closed",
        ],
        "events": [{"start": 15, "end": 30, "label": "Eyes closed"}],
    },
    {
        "id": "noisy",
        "name": "Noisy recording: muscle, electrode pop, 60 Hz",
        "short": "Noisy recording",
        "description": "A deliberately messy recording, with strong 60 Hz interference (as in the Americas), jaw-clench muscle bursts and an electrode pop.",
        "paradigm": "Artifacts",
        "fs": 250,
        "duration": 20,
        "labels": ["F3", "F4", "P3", "P4"],
        "line_freq": 60,
        "contains": [
            "Strong 60 Hz hum (+120 Hz harmonic)",
            "Large baseline wander",
            "Muscle (EMG) bursts on F3/F4",
            "Electrode pop on P4 at 9 s",
            "Theta and alpha activity",
        ],
        "events": [
            {"start": 4, "end": 5.5, "label": "Jaw clench"},
            {"start": 12, "end": 13, "label": "Jaw clench"},
        ],
    },
    {
        "id": "mi",
        "name": "Motor imagery: right-hand mu suppression",
        "short": "Motor imagery",
        "description": "Over the sensorimotor cortex. When the subject imagines moving the right hand, the mu (≈11 Hz) and beta rhythms over the left hemisphere (C3/CP3) shrink.",
        "paradigm": "Motor imagery",
        "fs": 160,
        "duration": 24,
        "labels": ["C3", "Cz", "C4", "CP3", "CP4"],
        "line_freq": 50,
        "contains": [
            "Mu rhythm (11 Hz) and beta (22 Hz)",
            "ERD on C3/CP3 during imagery",
            "Mild 50 Hz hum",
            "Small offsets and drift",
        ],
        "events": [{"start": float(t), "end": float(t + 3), "label": "Imagine right hand"} for t in (3, 9, 15, 21)],
    },
    {
        "id": "sleep",
        "name": "Single-channel sleep (N2): delta and spindles",
        "short": "Sleep, single channel",
        "description": "A single channel from light sleep. Slow, high-amplitude delta waves carry short sleep spindles (≈13 Hz bursts).",
        "paradigm": "Sleep",
        "fs": 128,
        "duration": 30,
        "labels": ["Cz"],
        "line_freq": 50,
        "contains": [
            "Large delta waves (1–2 Hz)",
            "Sleep spindles at 5, 13 and 22 s",
            "50 Hz hum",
            "Drift and DC offset",
        ],
        "events": [{"start": float(t), "end": float(t + 0.9), "label": "Spindle"} for t in (5, 13, 22)],
    },
]

PRESETS_BY_ID = {p["id"]: p for p in PRESET_CATALOG}


def imul(a: int, b: int) -> int:
    """Emulate JS Math.imul (signed 32-bit product)."""
    prod = (np.int64(a & 0xFFFFFFFF) * np.int64(b & 0xFFFFFFFF)) & np.int64(0xFFFFFFFF)
    return int(np.int32(prod))


def preset_seed(preset_id: str) -> int:
    s = 7
    for ch in preset_id:
        s = s * 31 + ord(ch)
    return s & 0xFFFFFFFF


def mulberry32(seed: int):
    """Port of `function d(e)` — mulberry32-style 32-bit PRNG."""
    t = seed & 0xFFFFFFFF

    def rng() -> float:
        nonlocal t
        t = (t + 1831565813) & 0xFFFFFFFF
        e = imul(t ^ (t >> 15), 1 | t) & 0xFFFFFFFF
        e = ((e + (imul(e ^ (e >> 7), 61 | e) & 0xFFFFFFFF)) ^ e) & 0xFFFFFFFF
        return ((e ^ (e >> 14)) & 0xFFFFFFFF) / 4294967296.0

    return rng


def _box_muller(rng) -> float:
    t = 0.0
    while t == 0.0:
        t = rng()
    n = rng()
    return math.sqrt(-2.0 * math.log(t)) * math.cos(TWO_PI * n)


def _mean(arr: np.ndarray) -> float:
    return float(np.mean(arr))


def _std(arr: np.ndarray, mu: float | None = None) -> float:
    if mu is None:
        mu = _mean(arr)
    return float(math.sqrt(np.mean((arr - mu) ** 2)))


def pink_noise(n_samples: int, rng, scale: float = 1.0) -> np.ndarray:
    """Port of `function p(e,t,n=1)`."""
    b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
    out = np.zeros(n_samples, dtype=np.float64)
    for i in range(n_samples):
        w = _box_muller(rng)
        b0 = 0.99886 * b0 + w * 0.0555179
        b1 = 0.99332 * b1 + w * 0.0750759
        b2 = 0.96900 * b2 + w * 0.1538520
        b3 = 0.86650 * b3 + w * 0.3104856
        b4 = 0.55000 * b4 + w * 0.5329522
        b5 = -0.7616 * b5 - w * 0.0168980
        out[i] = b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362
        b6 = w * 0.115926
    sd = _std(out)
    mu = _mean(out)
    if sd > 0:
        out = (out - mu) / sd * scale
    return out


def gaussian_bump(x: float, center: float, width: float) -> float:
    return math.exp(-0.5 * ((x - center) / width) ** 2)


def _rand_phase(rng) -> float:
    return rng() * TWO_PI


def generate_channel_data(preset_id: str) -> tuple[list[str], np.ndarray, float, list[dict[str, Any]], float]:
    """Returns ch_names, data_uv (n_ch, n_times), sfreq, events, line_freq."""
    preset = PRESETS_BY_ID[preset_id]
    fs = float(preset["fs"])
    duration = float(preset["duration"])
    labels = list(preset["labels"])
    n_times = int(round(fs * duration))
    rng = mulberry32(preset_seed(preset_id))

    channels: list[tuple[str, np.ndarray]] = []

    if preset_id == "rest":
        blink_times: list[float] = []
        t = 1.1
        while t < 14.4:
            blink_times.append(t)
            t += 2.0 + rng() * 2.4
        gains = {
            "Fp1": (0.22, 1.0),
            "Fp2": (0.22, 0.93),
            "C3": (0.45, 0.25),
            "C4": (0.45, 0.22),
            "O1": (1.0, 0.05),
            "O2": (0.92, 0.05),
        }
        r0 = _rand_phase(rng)
        for ch in labels:
            alpha_gain, blink_gain = gains[ch]
            dc = (rng() - 0.5) * 400
            drift = (rng() - 0.5) * 6
            amp_mod = 10 + rng() * 15
            ph0 = _rand_phase(rng)
            hum_amp = 8 + rng() * 10
            hum_ph = _rand_phase(rng)
            alpha_ph = _rand_phase(rng)
            beta_ph = _rand_phase(rng)
            noise = pink_noise(n_times, rng, 6.0)
            row = np.zeros(n_times, dtype=np.float64)
            for i in range(n_times):
                sec = i / fs
                eye_closed = 0.25 + 0.75 / (1.0 + math.exp(-(sec - 15.0) * 6.0))
                occ_mod = 0.65 + 0.35 * math.sin(TWO_PI * 0.17 * sec + r0)
                blink = 0.0
                for bt in blink_times:
                    if abs(sec - bt) < 0.6:
                        blink += 165 * gaussian_bump(sec, bt, 0.085) - 25 * gaussian_bump(sec, bt + 0.22, 0.12)
                row[i] = (
                    dc
                    + drift * sec
                    + amp_mod * math.sin(TWO_PI * 0.07 * sec + ph0)
                    + noise[i]
                    + 24 * alpha_gain * eye_closed * occ_mod * math.sin(TWO_PI * 10.2 * sec + alpha_ph)
                    + 2.5 * math.sin(TWO_PI * 19.0 * sec + beta_ph)
                    + blink_gain * blink
                    + hum_amp * math.sin(TWO_PI * 50.0 * sec + hum_ph)
                )
            channels.append((ch, row))

    elif preset_id == "noisy":
        for ch in labels:
            is_frontal = ch.startswith("F")
            dc = (rng() - 0.5) * 300
            drift_amp = 40 + rng() * 30
            drift_ph = _rand_phase(rng)
            theta_amp = 35 + rng() * 25
            hum_ph = _rand_phase(rng)
            alpha_ph = _rand_phase(rng)
            emg_ph = _rand_phase(rng)
            noise = pink_noise(n_times, rng, 8.0)
            row = np.zeros(n_times, dtype=np.float64)
            for i in range(n_times):
                sec = i / fs
                val = dc + drift_amp * math.sin(TWO_PI * 0.05 * sec + drift_ph) + 12 * math.sin(TWO_PI * 0.23 * sec + drift_ph * 2) + noise[i]
                val += (10 if is_frontal else 5) * math.sin(TWO_PI * 6.0 * sec + emg_ph)
                val += (5 if is_frontal else 13) * math.sin(TWO_PI * 9.5 * sec + alpha_ph)
                val += theta_amp * math.sin(TWO_PI * 60.0 * sec + hum_ph) + 0.25 * theta_amp * math.sin(TWO_PI * 120.0 * sec + hum_ph)
                if is_frontal and ((4 < sec < 5.5) or (12 < sec < 13)):
                    val += 45 * _box_muller(rng)
                if ch == "P4" and sec >= 9:
                    val += 260 * math.exp(-(sec - 9) / 0.35)
                row[i] = val
            channels.append((ch, row))

    elif preset_id == "mi":
        mu_ph = _rand_phase(rng)
        beta_ph = _rand_phase(rng)
        for ch in labels:
            is_left = ch in ("C3", "CP3")
            dc = (rng() - 0.5) * 120
            drift = (rng() - 0.5) * 3
            line_ph = _rand_phase(rng)
            noise = pink_noise(n_times, rng, 5.0)
            ch_scale = 0.7 if ch == "Cz" else 1.0
            row = np.zeros(n_times, dtype=np.float64)
            for i in range(n_times):
                sec = i / fs
                in_imagery = (sec % 6) >= 3
                mu_scale = 0.3 if (is_left and in_imagery) else 1.0
                beta_scale = 0.5 if (is_left and in_imagery) else 1.0
                env = 0.75 + 0.25 * math.sin(TWO_PI * 0.3 * sec + mu_ph)
                row[i] = (
                    dc
                    + drift * sec
                    + noise[i]
                    + ch_scale * mu_scale * env * 18 * math.sin(TWO_PI * 11.0 * sec + mu_ph + (0 if is_left else 0.8))
                    + ch_scale * beta_scale * 6 * math.sin(TWO_PI * 22.0 * sec + beta_ph)
                    + 6 * math.sin(TWO_PI * 50.0 * sec + line_ph)
                )
            channels.append((ch, row))

    elif preset_id == "sleep":
        ph1 = _rand_phase(rng)
        ph2 = _rand_phase(rng)
        ph3 = _rand_phase(rng)
        hum_ph = _rand_phase(rng)
        noise = pink_noise(n_times, rng, 9.0)
        row = np.zeros(n_times, dtype=np.float64)
        for i in range(n_times):
            sec = i / fs
            val = 140 + 1.8 * sec + 25 * math.sin(TWO_PI * 0.04 * sec) + noise[i]
            val += 32 * math.sin(TWO_PI * 1.1 * sec + ph1) * (0.7 + 0.3 * math.sin(TWO_PI * 0.1 * sec))
            val += 18 * math.sin(TWO_PI * 1.7 * sec + ph2)
            val += 8 * math.sin(TWO_PI * 0.6 * sec + ph3)
            for spindle_t in (5, 13, 22):
                if spindle_t <= sec <= spindle_t + 0.9:
                    val += 28 * (math.sin(math.pi * (sec - spindle_t) / 0.9) ** 2) * math.sin(TWO_PI * 13.0 * sec)
            val += 10 * math.sin(TWO_PI * 50.0 * sec + hum_ph)
            row[i] = val
        channels.append(("Cz", row))
    else:
        raise ValueError(f"Unknown synthetic preset: {preset_id}")

    ch_names = [c[0] for c in channels]
    data = np.stack([c[1] for c in channels], axis=0)
    return ch_names, data, fs, list(preset["events"]), float(preset["line_freq"])


def load_synthetic_raw(preset_id: str) -> mne.io.BaseRaw:
    """Build RawArray and run the same montage step as file loads."""
    ch_names, data_uv, sfreq, events, line_freq = generate_channel_data(preset_id)
    info = mne.create_info(ch_names, sfreq, ch_types="eeg")
    info["line_freq"] = line_freq
    raw = mne.io.RawArray(data_uv * 1e-6, info, verbose=False)
    onsets = [float(e["start"]) for e in events]
    durations = [float(e["end"]) - float(e["start"]) for e in events]
    descriptions = [str(e["label"]) for e in events]
    raw.set_annotations(mne.Annotations(onset=onsets, duration=durations, description=descriptions))
    from eeg_core.montage import apply_standard_montage

    apply_standard_montage(raw)
    return raw


def catalog_entry(preset: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": preset["id"],
        "name": preset["name"],
        "short": preset["short"],
        "description": preset["description"],
        "paradigm": preset["paradigm"],
        "channel_count": len(preset["labels"]),
        "sampling_rate_hz": float(preset["fs"]),
        "duration_s": float(preset["duration"]),
        "duration_s_approx": float(preset["duration"]),
        "line_freq": float(preset["line_freq"]),
        "contains": list(preset["contains"]),
        "synthetic": True,
    }