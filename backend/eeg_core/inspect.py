"""Metadata, events, PSD, bad-channel flags."""

from __future__ import annotations

from typing import Any, Optional

import mne
import numpy as np
from scipy import signal as scipy_signal

from eeg_core.io import detect_non_eeg_channels


def get_events_table(raw: mne.io.BaseRaw) -> list[dict[str, Any]]:
    rows = []
    if len(raw.annotations) == 0:
        return rows
    counts: dict[str, int] = {}
    first: dict[str, float] = {}
    for i, (onset, _, desc) in enumerate(zip(raw.annotations.onset, raw.annotations.duration, raw.annotations.description)):
        label = str(desc)
        rows.append({"index": i, "sample": int(onset * raw.info["sfreq"]), "time_s": float(onset), "label": label})
        counts[label] = counts.get(label, 0) + 1
        if label not in first:
            first[label] = float(onset)
    summary = [
        {"label": lbl, "count": counts[lbl], "first_occurrence_s": first[lbl]} for lbl in sorted(counts.keys())
    ]
    return {"events": rows, "summary": summary, "count": len(rows)}


def compute_psd_welch(
    data: np.ndarray,
    sfreq: float,
    fmax: Optional[float] = None,
) -> tuple[np.ndarray, np.ndarray]:
    """data shape (n_channels, n_times). Returns freqs, psd (n_channels, n_freqs) in V^2/Hz."""
    if fmax is None:
        fmax = sfreq / 2.0
    n_times = data.shape[1]
    nperseg = min(int(sfreq * 2), n_times)
    if nperseg < 16:
        nperseg = min(n_times, 16)
    freqs, psd = scipy_signal.welch(data, fs=sfreq, axis=1, nperseg=nperseg)
    mask = freqs <= fmax
    return freqs[mask], psd[:, mask]


def flag_bad_channels(raw: mne.io.BaseRaw, eeg_ch_names: list[str]) -> list[dict[str, Any]]:
    """Flat or log-variance z-score > 3."""
    picks = [raw.ch_names.index(c) for c in eeg_ch_names if c in raw.ch_names]
    data, _ = raw.get_data(picks=picks, return_times=True)
    flags = []
    log_vars = []
    for i, ch in enumerate([raw.ch_names[p] for p in picks]):
        row = data[i]
        var = np.var(row)
        if var < 1e-20 or np.allclose(row, row[0]):
            flags.append({"channel": ch, "reason": "flat", "z_score": None})
            log_vars.append(np.nan)
        else:
            log_vars.append(np.log10(var))
    valid = [lv for lv in log_vars if not np.isnan(lv)]
    if len(valid) > 2:
        mu = np.mean(valid)
        sd = np.std(valid)
        if sd > 0:
            idx = 0
            for i, lv in enumerate(log_vars):
                ch = raw.ch_names[picks[i]]
                if np.isnan(lv):
                    continue
                z = (lv - mu) / sd
                if z > 3:
                    flags.append({"channel": ch, "reason": "high_variance", "z_score": float(z)})
                idx += 1
    return flags


def decimate_signal(data: np.ndarray, times: np.ndarray, max_points: int) -> tuple[np.ndarray, np.ndarray]:
    """Min/max envelope decimation per block for visualization."""
    n_times = data.shape[1]
    if n_times <= max_points:
        return data, times
    block = max(1, n_times // max_points)
    n_blocks = n_times // block
    trim = n_blocks * block
    data_t = data[:, :trim].reshape(data.shape[0], n_blocks, block)
    t_reshape = times[:trim].reshape(n_blocks, block)
    d_min = data_t.min(axis=2)
    d_max = data_t.max(axis=2)
    # interleave min/max for better visual
    out_data = np.empty((data.shape[0], n_blocks * 2), dtype=data.dtype)
    out_data[:, 0::2] = d_min
    out_data[:, 1::2] = d_max
    t_mid = t_reshape.mean(axis=1)
    out_times = np.repeat(t_mid, 2)
    return out_data, out_times