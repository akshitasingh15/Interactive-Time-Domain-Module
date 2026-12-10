"""Align continuous upstream raw windows to epoched stage indices."""

from __future__ import annotations

import numpy as np

from eeg_core.epoch_data import EpochContainer


def epoch_sample_range(ec: EpochContainer, epoch_index: int) -> tuple[int, int, np.ndarray]:
    """Absolute sample range in continuous raw + relative epoch times (s)."""
    if ec.mne_epochs is None:
        seg = ec.segments[epoch_index]
        sfreq = ec.sfreq
        s0 = int(seg.start_s * sfreq)
        s1 = s0 + seg.data.shape[1]
        return s0, s1, seg.times

    ep = ec.mne_epochs
    ei = min(max(0, epoch_index), len(ep) - 1)
    sfreq = float(ep.info["sfreq"])
    ev = ep.events[ei, 0]
    s0 = int(ev + ep.tmin * sfreq)
    s1 = int(ev + ep.tmax * sfreq) + 1
    times = ep[ei].times
    return s0, s1, times