"""Threshold artifact repair and combined ICA+threshold ordering."""

from __future__ import annotations

from typing import Any

import numpy as np


def _dilate_bad_mask(bad: np.ndarray, margin_samples: int) -> np.ndarray:
    if margin_samples <= 0 or not np.any(bad):
        return bad
    out = bad.copy()
    starts = np.where(np.diff(np.concatenate(([False], bad, [False])).astype(int)) == 1)[0]
    ends = np.where(np.diff(np.concatenate(([False], bad, [False])).astype(int)) == -1)[0]
    for a, b in zip(starts, ends):
        lo = max(0, a - margin_samples)
        hi = min(len(out), b + margin_samples)
        out[lo:hi] = True
    return out


def threshold_repair(
    data: np.ndarray,
    sfreq: float,
    threshold_uv: float = 100.0,
    margin_ms: float = 50.0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Mark samples beyond ±threshold µV; dilate each segment by margin_ms; interpolate."""
    thresh = threshold_uv * 1e-6
    margin_samp = max(0, int(round(margin_ms * sfreq / 1000.0)))
    out = data.copy()
    n_channels, n_times = out.shape
    repaired_per_channel: dict[str, int] = {}

    for ch in range(n_channels):
        x = out[ch]
        bad = np.abs(x) > thresh
        bad = _dilate_bad_mask(bad, margin_samp)
        if not np.any(bad):
            repaired_per_channel[str(ch)] = 0
            continue
        good_idx = np.where(~bad)[0]
        if len(good_idx) < 2:
            repaired_per_channel[str(ch)] = int(np.sum(bad))
            continue
        out[ch] = np.interp(np.arange(n_times), good_idx, x[good_idx])
        diff = np.diff(np.concatenate(([False], bad, [False])).astype(int))
        repaired_per_channel[str(ch)] = int(len(np.where(diff == 1)[0]))

    log = {
        "method": "threshold",
        "threshold_uv": threshold_uv,
        "margin_ms": margin_ms,
        "segments_repaired_per_channel": repaired_per_channel,
        "total_segments": sum(repaired_per_channel.values()),
    }
    return out, log