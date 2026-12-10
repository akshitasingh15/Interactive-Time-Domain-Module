"""ICA fit, ICLabel, component export."""

from __future__ import annotations

from typing import Any, Callable, Optional

import mne
import numpy as np

from eeg_core.inspect import compute_psd_welch
from eeg_core.topomap_grid import compute_component_topomaps
from eeg_core.validation import ValidationError, validate_ica_n_components

ICA_RANDOM_STATE = 97
ICLABEL_THRESHOLD = 0.8
ICLABEL_CLASS_NAMES = [
    "brain",
    "muscle artifact",
    "eye blink",
    "heart beat",
    "line noise",
    "channel noise",
    "other",
]
ARTIFACT_CLASS_IDX = (1, 2, 3, 4, 5)


def preselect_artifact_components(probs: np.ndarray, threshold: float = ICLABEL_THRESHOLD) -> list[int]:
    """Max over artifact classes (indices 1–5) > threshold."""
    pre = []
    for i in range(probs.shape[0]):
        if float(np.max(probs[i, ARTIFACT_CLASS_IDX])) > threshold:
            pre.append(i)
    return pre


def check_ica_preconditions(n_channels: int, duration_s: float) -> dict[str, Any]:
    warnings = []
    block = False
    if n_channels < 8:
        block = True
        warnings.append("ICA blocked: fewer than 8 channels (AR-02)")
    elif n_channels < 16:
        warnings.append("ICA warning: fewer than 16 channels (AR-02)")
    if duration_s < 60:
        warnings.append("Short recording may reduce ICA quality")
    return {"blocked": block, "warnings": warnings}


def fit_ica(
    raw: mne.io.BaseRaw,
    method: str = "infomax",
    n_components: Optional[int] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> tuple[mne.preprocessing.ICA, dict[str, Any]]:
    n_ch = len(mne.pick_types(raw.info, eeg=True, exclude=[]))
    if n_components is None:
        n_components = min(n_ch - 1, 20)
    validate_ica_n_components(n_components, n_ch)

    if progress_callback:
        progress_callback(0.1, "Copying data")

    raw_copy = raw.copy().pick(picks="eeg")
    fit_params: dict = {}
    ica_method = "infomax"
    if method == "fastica":
        ica_method = "fastica"
    elif method in ("infomax", "extended infomax"):
        fit_params = dict(extended=True)

    if progress_callback:
        progress_callback(0.2, "Fitting ICA")

    ica = mne.preprocessing.ICA(
        n_components=n_components,
        method=ica_method,
        random_state=ICA_RANDOM_STATE,
        fit_params=fit_params,
    )
    ica.fit(raw_copy, verbose=False)

    if progress_callback:
        progress_callback(1.0, "ICA fit complete")

    meta = {
        "method": method,
        "n_components": n_components,
        "random_state": ICA_RANDOM_STATE,
        "n_channels": n_ch,
    }
    return ica, meta


def label_components(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA,
) -> tuple[Optional[np.ndarray], bool, list[str]]:
    try:
        from mne_icalabel.iclabel import iclabel_label_components

        raw_lbl = raw.copy().pick(picks="eeg")
        picks = mne.pick_types(raw_lbl.info, eeg=True, exclude=[])
        if len(picks) < 8:
            return None, False, []
        if not any(np.linalg.norm(raw_lbl.info["chs"][p]["loc"][:3]) > 1e-6 for p in picks):
            return None, False, []

        probs = iclabel_label_components(raw_lbl, ica, inplace=False, backend="onnx")
        if probs is None or probs.ndim != 2 or probs.shape[1] != 7:
            return None, False, []
        return np.asarray(probs), True, list(ICLABEL_CLASS_NAMES)
    except Exception:
        return None, False, []


def component_payload(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA,
    decim: int = 10,
) -> dict[str, Any]:
    sfreq = raw.info["sfreq"]
    raw_eeg = raw.copy().pick(picks="eeg")
    sources = ica.get_sources(raw_eeg).get_data()
    if decim > 1:
        sources = sources[:, ::decim]
        eff_sfreq = sfreq / decim
        times = np.arange(sources.shape[1]) / eff_sfreq
    else:
        eff_sfreq = sfreq
        times = np.arange(sources.shape[1]) / sfreq

    comps = []
    for i in range(ica.n_components_):
        tc = sources[i]
        freqs, psd = compute_psd_welch(tc.reshape(1, -1), eff_sfreq)
        comps.append(
            {
                "index": i,
                "time_course": tc.tolist(),
                "times_s": times.tolist(),
                "freqs": freqs.tolist(),
                "psd": (psd[0] * 1e12).tolist(),
            }
        )

    topo = None
    try:
        w = ica.get_components()
        if w.ndim == 2:
            topo = compute_component_topomaps(
                raw_eeg.info,
                list(raw_eeg.ch_names),
                w,
                ica.n_components_,
            )
    except Exception:
        topo = None

    probs, iclabel_ok, class_names = label_components(raw, ica)
    pre_exclude: list[int] = []
    class_probs = None
    if probs is not None and iclabel_ok:
        class_probs = probs.tolist()
        pre_exclude = preselect_artifact_components(probs)

    return {
        "components": comps,
        "topography": topo,
        "topography_available": topo is not None,
        "iclabel_available": iclabel_ok,
        "iclabel_class_names": class_names if iclabel_ok else None,
        "iclabel_probabilities": class_probs,
        "pre_exclude": pre_exclude,
        "n_components": ica.n_components_,
    }


def apply_ica_exclusion(
    raw: mne.io.BaseRaw,
    ica: mne.preprocessing.ICA,
    exclude: list[int],
) -> mne.io.BaseRaw:
    out = raw.copy()
    ica.exclude = list(exclude)
    ica.apply(out, verbose=False)
    return out