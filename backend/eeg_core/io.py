"""Load EDF, CSV, BDF, FIF, SET, GDF and CSV metadata handling."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Optional

import mne
import numpy as np
import pandas as pd

NON_EEG_KEYWORDS = (
    "eog",
    "ecg",
    "emg",
    "stim",
    "trigger",
    "status",
    "misc",
    "ref",
    "mk",
    "annot",
)

DEFAULT_MAX_BYTES = 50 * 1024 * 1024


def detect_non_eeg_channels(ch_names: list[str], ch_types: Optional[list[str]] = None) -> list[str]:
    """Return channel names classified as non-EEG."""
    non_eeg = []
    for i, name in enumerate(ch_names):
        low = name.lower()
        if ch_types and i < len(ch_types):
            ct = ch_types[i].lower()
            if ct in ("eog", "ecg", "emg", "stim", "misc", "ref_meg", "ref_eeg"):
                non_eeg.append(name)
                continue
        if any(kw in low for kw in NON_EEG_KEYWORDS):
            non_eeg.append(name)
    return non_eeg


def _preloaded_edf_path(subject: int, run: int, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    fname = f"S{subject:03d}R{run:02d}.edf"
    dest = cache_dir / fname
    if not dest.exists():
        try:
            data_path = mne.datasets.eegbci.load_data(
                subject=subject,
                runs=[run],
                path=cache_dir,
                update_path=False,
                verbose=False,
            )
            if isinstance(data_path, list):
                for p in data_path:
                    if str(p).endswith(".edf"):
                        dest = Path(p)
                        break
            else:
                dest = Path(data_path)
        except Exception as exc:
            raise IOError(
                f"Failed to download PhysioNet EEG Motor Movement/Imagery dataset: {exc}"
            ) from exc
    return dest


def load_preloaded_eegbci(
    subject: int = 1,
    run: int = 4,
    cache_dir: Optional[Path] = None,
) -> mne.io.BaseRaw:
    """DS-04: same path as upload after download."""
    if cache_dir is None:
        cache_dir = Path(tempfile.gettempdir()) / "eegbci_cache"
    edf_path = _preloaded_edf_path(subject, run, cache_dir)
    return load_file(edf_path, max_bytes=None)


def load_file(
    path: Path | str,
    max_bytes: Optional[int] = DEFAULT_MAX_BYTES,
    csv_settings: Optional[dict[str, Any]] = None,
) -> mne.io.BaseRaw:
    path = Path(path)
    if max_bytes is not None and path.stat().st_size > max_bytes:
        raise ValueError(f"File exceeds size limit ({max_bytes // (1024 * 1024)} MB)")

    ext = path.suffix.lower().lstrip(".")
    if ext == "csv":
        return _load_csv(path, csv_settings or {})
    if ext in ("edf", "bdf", "fif", "set", "gdf"):
        return _load_mne_format(path, ext)
    raise ValueError(f"Unsupported file extension: .{ext}")


def _load_mne_format(path: Path, ext: str) -> mne.io.BaseRaw:
    loaders = {
        "edf": mne.io.read_raw_edf,
        "bdf": mne.io.read_raw_bdf,
        "fif": mne.io.read_raw_fif,
        "set": mne.io.read_raw_eeglab,
        "gdf": mne.io.read_raw_gdf,
    }
    raw = loaders[ext](str(path), preload=True, verbose=False)
    if raw.info["sfreq"] is None or raw.n_times < 2:
        raise ValueError("Recording shorter than 2 seconds or missing sampling rate")
    eeg_picks = mne.pick_types(raw.info, eeg=True, exclude=[])
    if len(eeg_picks) == 0:
        raise ValueError("No EEG channels found in file")
    from eeg_core.montage import apply_standard_montage

    apply_standard_montage(raw)
    return raw


def _load_csv(path: Path, settings: dict[str, Any]) -> mne.io.BaseRaw:
    sfreq = settings.get("sfreq")
    if sfreq is None:
        raise ValueError("Sampling rate (sfreq) is required for CSV files")
    sfreq = float(sfreq)
    orientation = settings.get("orientation", "channels_x_samples")
    header = settings.get("header", False)
    ch_names = settings.get("channel_names")
    units = settings.get("units", "uV")
    scale = 1e-6 if units.lower() in ("uv", "µv", "microvolt") else 1.0

    if header:
        df = pd.read_csv(path)
    else:
        df = pd.read_csv(path, header=None)

    if orientation == "samples_x_channels":
        data = df.values.T
        if ch_names is None:
            ch_names = [f"Ch{i + 1}" for i in range(data.shape[0])]
    else:
        data = df.values
        if ch_names is None:
            ch_names = [f"Ch{i + 1}" for i in range(data.shape[0])]
        if data.shape[0] != len(ch_names):
            if data.shape[1] == len(ch_names) if ch_names else False:
                data = data.T
            elif ch_names and len(ch_names) != data.shape[0]:
                ch_names = [f"Ch{i + 1}" for i in range(data.shape[0])]

    data = np.asarray(data, dtype=np.float64) * scale
    if data.shape[1] / sfreq < 2.0:
        raise ValueError("Recording shorter than 2 seconds")

    info = mne.create_info(ch_names=list(ch_names), sfreq=sfreq, ch_types="eeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    from eeg_core.montage import apply_standard_montage

    apply_standard_montage(raw)
    return raw


def attach_events_from_file(raw: mne.io.BaseRaw, events_path: Path) -> None:
    """Optional events CSV: columns time_or_sample, label."""
    df = pd.read_csv(events_path)
    cols = {c.lower(): c for c in df.columns}
    if "label" not in cols:
        raise ValueError("Events file must have a 'label' column")
    label_col = cols["label"]
    if "time" in cols:
        times = df[cols["time"]].values.astype(float)
    elif "sample" in cols:
        times = df[cols["sample"]].values.astype(float) / raw.info["sfreq"]
    else:
        raise ValueError("Events file must have 'time' or 'sample' column")

    annot = mne.Annotations(onset=times, duration=np.zeros(len(times)), description=df[label_col].astype(str))
    raw.set_annotations(annot)


def raw_metadata(raw: mne.io.BaseRaw, filename: str = "") -> dict[str, Any]:
    ch_names = raw.ch_names
    ch_types = [mne.channel_type(raw.info, i) for i in range(len(ch_names))]
    non_eeg = detect_non_eeg_channels(ch_names, ch_types)
    return {
        "filename": filename,
        "format": "mne_raw",
        "sfreq": float(raw.info["sfreq"]),
        "n_channels": len(ch_names),
        "duration_s": float(raw.n_times / raw.info["sfreq"]),
        "n_samples": int(raw.n_times),
        "channel_names": ch_names,
        "channel_types": ch_types,
        "units": "V",
        "non_eeg_channels": non_eeg,
        "has_events": len(raw.annotations) > 0,
    }


def build_preloaded_catalog() -> list[dict[str, Any]]:
    """Synthetic presets first, then PhysioNet."""
    from eeg_core.synthetic import PRESET_CATALOG, catalog_entry

    out = [catalog_entry(p) for p in PRESET_CATALOG]
    out.append(
        {
            "id": "eegbci_s01_r04",
            "name": "PhysioNet EEG Motor Movement/Imagery",
            "short": "PhysioNet S01 R04",
            "description": "Subject 1, Run 4 (motor imagery with annotations)",
            "paradigm": "Motor imagery",
            "subject": 1,
            "run": 4,
            "channel_count": 64,
            "sampling_rate_hz": 160.0,
            "duration_s": 124.0,
            "duration_s_approx": 124.0,
            "line_freq": 60.0,
            "contains": ["64-channel EEG", "Motor imagery annotations", "PhysioNet download"],
            "synthetic": False,
        }
    )
    return out


PRELOADED_DATASETS = build_preloaded_catalog()