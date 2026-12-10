"""Persist standard 10-05 / 10-20 montage on raw instances."""

from __future__ import annotations

from typing import Optional

import mne
import numpy as np


def _eegbci_style_name(name: str) -> str:
    """Match mne.datasets.eegbci.standardize naming rules."""
    std_name = name.strip().strip(".")
    std_name = std_name.upper()
    if std_name.endswith("Z"):
        std_name = std_name[:-1] + "z"
    if std_name.startswith("FP"):
        std_name = "Fp" + std_name[2:]
    return std_name


def standardize_channel_names(ch_names: list[str]) -> dict[str, str]:
    """Return rename map old -> standard 10-05 name when uniquely identifiable."""
    montage = mne.channels.make_standard_montage("standard_1005")
    lookup = {c.upper(): c for c in montage.ch_names}
    rename: dict[str, str] = {}
    for old in ch_names:
        candidates = [
            _eegbci_style_name(old),
            old.strip().strip("."),
            old.strip(),
        ]
        for cand in candidates:
            std = lookup.get(cand.upper())
            if std and std != old:
                rename[old] = std
                break
    return rename


def _needs_eegbci_standardize(ch_names: list[str]) -> bool:
    return any("." in n or n.strip() != n or (len(n) > 0 and n[0].islower()) for n in ch_names)


def apply_standard_montage(raw: mne.io.BaseRaw) -> bool:
    """Standardize channel names and set standard_1005 montage."""
    mapping = standardize_channel_names(list(raw.ch_names))
    if mapping:
        raw.rename_channels(mapping)
    elif _needs_eegbci_standardize(raw.ch_names):
        try:
            mne.datasets.eegbci.standardize(raw)
        except Exception:
            pass
    montage = mne.channels.make_standard_montage("standard_1005")
    raw.set_montage(montage, on_missing="ignore")
    locs = np.array([ch["loc"][:3] for ch in raw.info["chs"]])
    return bool(np.any(np.abs(locs[:, :2]) > 1e-6))


def topomap_positions(info: mne.Info, ch_names: list[str]) -> Optional[list[list[float]]]:
    """2D positions for topography; None if all zeros."""
    picks = [info["ch_names"].index(c) for c in ch_names if c in info["ch_names"]]
    if not picks:
        return None
    try:
        from mne.viz.topomap import _find_topomap_coords

        pos = _find_topomap_coords(info, picks=picks, sphere=None)
        if pos is None or len(pos) == 0:
            raise ValueError("no coords")
        pos = np.asarray(pos)
        if not np.any(np.abs(pos) > 1e-6):
            return None
        return pos[:, :2].tolist()
    except Exception:
        locs = np.array([info["chs"][p]["loc"][:2] for p in picks])
        if not np.any(np.abs(locs) > 1e-6):
            return None
        return locs.tolist()