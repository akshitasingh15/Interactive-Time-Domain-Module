"""Unified equal- and variable-length epoch containers."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Optional

import mne
import numpy as np

from eeg_core.features import apply_normalise


@dataclass
class VariableSegment:
    label: str
    data: np.ndarray  # (n_channels, n_times)
    times: np.ndarray
    start_s: float


@dataclass
class EpochContainer:
    """Holds either MNE Epochs (equal length) or variable segments."""

    sfreq: float
    ch_names: list[str]
    info: mne.Info
    equal_length: bool
    mne_epochs: Optional[mne.Epochs] = None
    segments: Optional[list[VariableSegment]] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __len__(self) -> int:
        if self.mne_epochs is not None:
            return len(self.mne_epochs)
        return len(self.segments or [])

    def get_epoch_array(self, index: int) -> np.ndarray:
        if self.mne_epochs is not None:
            return np.asarray(self.mne_epochs[index].get_data()[0, :, :])
        return self.segments[index].data

    def get_epoch_times(self, index: int) -> np.ndarray:
        if self.mne_epochs is not None:
            return self.mne_epochs[index].times
        return self.segments[index].times

    def get_epoch_label(self, index: int) -> str:
        if self.mne_epochs is not None:
            ev = self.mne_epochs.events[index, 2]
            for k, v in self.mne_epochs.event_id.items():
                if v == ev:
                    return k
            return ""
        return self.segments[index].label

    def copy(self) -> "EpochContainer":
        if self.mne_epochs is not None:
            ep = self.mne_epochs.copy()
            return EpochContainer(
                sfreq=ep.info["sfreq"],
                ch_names=list(ep.ch_names),
                info=ep.info,
                equal_length=True,
                mne_epochs=ep,
                extra=copy.deepcopy(self.extra),
            )
        segs = [
            VariableSegment(
                label=s.label,
                data=s.data.copy(),
                times=s.times.copy(),
                start_s=s.start_s,
            )
            for s in (self.segments or [])
        ]
        return EpochContainer(
            sfreq=self.sfreq,
            ch_names=list(self.ch_names),
            info=self.info.copy(),
            equal_length=False,
            segments=segs,
            extra=copy.deepcopy(self.extra),
        )

    def resample(self, target_sfreq: float) -> "EpochContainer":
        if self.mne_epochs is not None:
            ep = self.mne_epochs.copy().resample(target_sfreq, npad="auto", verbose=False)
            return EpochContainer(
                sfreq=float(ep.info["sfreq"]),
                ch_names=list(ep.ch_names),
                info=ep.info,
                equal_length=True,
                mne_epochs=ep,
                extra=copy.deepcopy(self.extra),
            )
        ratio = target_sfreq / self.sfreq
        new_segs = []
        for s in self.segments or []:
            n_new = max(2, int(round(s.data.shape[1] * ratio)))
            data = mne.filter.resample(s.data, up=target_sfreq, down=self.sfreq, axis=1, verbose=False)
            if data.shape[1] != n_new:
                data = data[:, :n_new]
            times = np.arange(data.shape[1]) / target_sfreq
            new_segs.append(VariableSegment(s.label, data, times, s.start_s))
        return EpochContainer(
            sfreq=target_sfreq,
            ch_names=list(self.ch_names),
            info=mne.create_info(self.ch_names, target_sfreq, "eeg"),
            equal_length=False,
            segments=new_segs,
            extra=copy.deepcopy(self.extra),
        )

    def apply_baseline(self, b0: float, b1: float) -> "EpochContainer":
        if not self.equal_length or self.mne_epochs is None:
            raise ValueError("Baseline correction requires equal-length MNE epochs")
        ep = self.mne_epochs.copy()
        ep.apply_baseline((b0, b1), verbose=False)
        out = self.copy()
        out.mne_epochs = ep
        return out

    def normalise(self, method: str) -> "EpochContainer":
        """Per-channel z-score/minmax across all samples in all epochs."""
        if method == "none":
            return self.copy()
        out = self.copy()
        if out.mne_epochs is not None:
            data = out.mne_epochs.get_data().copy()
            n_ep, n_ch, n_t = data.shape
            for ci in range(n_ch):
                scaled = _scale_1d(data[:, ci, :].ravel(), method)
                data[:, ci, :] = scaled.reshape(n_ep, n_t)
            out.mne_epochs._data = data
            return out
        ch_data: dict[int, list[np.ndarray]] = {}
        for seg in out.segments or []:
            for ci in range(seg.data.shape[0]):
                ch_data.setdefault(ci, []).append(seg.data[ci])
        stats = {ci: _scale_1d(np.concatenate(parts), method) for ci, parts in ch_data.items()}
        # re-apply using global stats per channel
        for seg in out.segments or []:
            for ci in range(seg.data.shape[0]):
                flat = ch_data[ci]
                ref = np.concatenate(flat)
                mn = np.mean(ref)
                if method == "zscore":
                    sd = np.std(ref)
                    if sd > 1e-20:
                        seg.data[ci] = (seg.data[ci] - mn) / sd
                    else:
                        seg.data[ci] = seg.data[ci] - mn
                elif method == "minmax":
                    lo, hi = ref.min(), ref.max()
                    if hi - lo > 1e-20:
                        seg.data[ci] = (seg.data[ci] - lo) / (hi - lo)
        return out

    def to_snapshot_fields(self) -> tuple[Optional[mne.Epochs], "EpochContainer"]:
        return self.mne_epochs, self


def _scale_1d(x: np.ndarray, method: str) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if method == "zscore":
        sd = np.std(x)
        if sd > 1e-20:
            return (x - np.mean(x)) / sd
        return x - np.mean(x)
    if method == "minmax":
        mn, mx = x.min(), x.max()
        if mx - mn > 1e-20:
            return (x - mn) / (mx - mn)
    return x


def build_variable_epochs_from_segments(
    raw: mne.io.BaseRaw,
    segments: list[tuple[float, float, str]],
) -> EpochContainer:
    """Cut exact start→end sample ranges."""
    sfreq = raw.info["sfreq"]
    data_all, _ = raw.get_data(return_times=True)
    segs: list[VariableSegment] = []
    for t0, t1, label in segments:
        i0 = int(round(t0 * sfreq))
        i1 = int(round(t1 * sfreq))
        i1 = min(i1, data_all.shape[1])
        if i1 <= i0:
            continue
        chunk = data_all[:, i0:i1].copy()
        times = np.arange(i1 - i0) / sfreq
        segs.append(VariableSegment(label=label, data=chunk, times=times, start_s=t0))
    info = raw.info.copy()
    return EpochContainer(
        sfreq=float(sfreq),
        ch_names=list(raw.ch_names),
        info=info,
        equal_length=False,
        segments=segs,
        extra={"variable_length": True},
    )


def epoch_container_from_snap(snap) -> Optional[EpochContainer]:
    if snap.epoch_data is not None:
        return snap.epoch_data
    if snap.epochs is not None:
        return EpochContainer(
            sfreq=float(snap.epochs.info["sfreq"]),
            ch_names=list(snap.epochs.ch_names),
            info=snap.epochs.info,
            equal_length=True,
            mne_epochs=snap.epochs,
            extra=dict(snap.extra),
        )
    return None