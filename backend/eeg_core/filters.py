"""Band-pass, notch, filter frequency response."""

from __future__ import annotations

from typing import Any, Optional

import mne
import numpy as np
from scipy import signal as scipy_signal

from eeg_core.validation import (
    ValidationError,
    validate_bandpass,
    validate_filter_order,
    validate_notch,
)


def apply_notch(
    data: np.ndarray,
    sfreq: float,
    freq: float,
    harmonics: Optional[list[float]] = None,
) -> np.ndarray:
    freqs = [freq]
    if harmonics:
        freqs.extend(harmonics)
    validate_notch(freq, harmonics or [], sfreq)
    out = data.copy()
    for f in freqs:
        out = mne.filter.notch_filter(out, sfreq, freqs=f, method="fir", verbose=False)
    return out


def apply_detrend(data: np.ndarray, method: str) -> np.ndarray:
    if method == "none":
        return data
    out = data.copy()
    if method == "mean":
        out = out - out.mean(axis=1, keepdims=True)
    elif method == "linear":
        n = data.shape[1]
        x = np.arange(n, dtype=np.float64)
        for i in range(data.shape[0]):
            coeffs = np.polyfit(x, out[i], 1)
            out[i] = out[i] - np.polyval(coeffs, x)
    else:
        raise ValidationError("INVALID", f"Unknown detrend method: {method}", "method")
    return out


def _design_iir_sos(
    sfreq: float,
    high_pass: Optional[float],
    low_pass: Optional[float],
    filter_type: str,
    order: int,
    rp: float,
    rs: float,
) -> np.ndarray:
    nyq = sfreq / 2.0
    if high_pass is not None and low_pass is not None:
        wn = [high_pass / nyq, low_pass / nyq]
        wn[0] = max(wn[0], 1e-6)
        wn[1] = min(wn[1], 1.0 - 1e-6)
        btype = "band"
    elif high_pass is not None:
        wn = max(high_pass / nyq, 1e-6)
        btype = "highpass"
    elif low_pass is not None:
        wn = min(low_pass / nyq, 1.0 - 1e-6)
        btype = "lowpass"
    else:
        raise ValidationError("INVALID", "At least one cutoff required for IIR", "high_pass")

    if filter_type == "butterworth":
        return scipy_signal.butter(order, wn, btype=btype, output="sos")
    if filter_type == "cheby1":
        return scipy_signal.cheby1(order, rp, wn, btype=btype, output="sos")
    if filter_type == "cheby2":
        return scipy_signal.cheby2(order, rs, wn, btype=btype, output="sos")
    raise ValidationError("INVALID", f"Unknown filter type: {filter_type}", "filter_type")


def apply_bandpass(
    data: np.ndarray,
    sfreq: float,
    high_pass: Optional[float],
    low_pass: Optional[float],
    filter_type: str = "fir",
    order: int = 4,
    rp: float = 0.5,
    rs: float = 40.0,
    fir_window: str = "hamming",
) -> np.ndarray:
    validate_bandpass(high_pass, low_pass, sfreq)
    validate_filter_order(order)
    if high_pass is None and low_pass is None:
        return data

    if filter_type == "fir":
        return mne.filter.filter_data(
            data,
            sfreq,
            l_freq=high_pass,
            h_freq=low_pass,
            method="fir",
            fir_window=fir_window,
            phase="zero",
            verbose=False,
        )

    sos = _design_iir_sos(sfreq, high_pass, low_pass, filter_type, order, rp, rs)
    return scipy_signal.sosfiltfilt(sos, data, axis=1)


def _fir_impulse_response(
    sfreq: float,
    high_pass: Optional[float],
    low_pass: Optional[float],
    fir_window: str,
) -> tuple[np.ndarray, int]:
    duration_s = max(30.0, 4.0 / (high_pass or 0.1))
    n_samp = int(sfreq * duration_s)
    if n_samp % 2 == 0:
        n_samp += 1
    center = n_samp // 2
    impulse = np.zeros((1, n_samp))
    impulse[0, center] = 1.0
    filtered = mne.filter.filter_data(
        impulse,
        sfreq,
        l_freq=high_pass,
        h_freq=low_pass,
        method="fir",
        fir_window=fir_window,
        phase="zero",
        verbose=False,
    )
    return filtered[0], center


def filter_frequency_response(
    sfreq: float,
    high_pass: Optional[float],
    low_pass: Optional[float],
    filter_type: str = "butterworth",
    order: int = 4,
    rp: float = 0.5,
    rs: float = 40.0,
    fir_window: str = "hamming",
    n_freqs: int = 512,
) -> dict[str, Any]:
    validate_bandpass(high_pass, low_pass, sfreq)
    validate_filter_order(order)
    freqs = np.linspace(0.01, sfreq / 2.0, n_freqs)
    result: dict[str, Any] = {"freqs": freqs.tolist(), "stable": True}

    if filter_type == "fir":
        # MNE zero-phase FIR: impulse response is the effective frequency response.
        h_imp, _ = _fir_impulse_response(sfreq, high_pass, low_pass, fir_window)
        _, h = scipy_signal.freqz(h_imp, worN=freqs, fs=sfreq)
        mag_db = 20 * np.log10(np.maximum(np.abs(h), 1e-12))
        result["magnitude_db"] = mag_db.tolist()
        result["response_note"] = "FIR zero-phase (MNE): magnitude of designed impulse response."
        return result

    # IIR sosfiltfilt applies the filter forward and backward → effective |H|².
    sos = _design_iir_sos(sfreq, high_pass, low_pass, filter_type, order, rp, rs)
    _, h = scipy_signal.sosfreqz(sos, worN=freqs, fs=sfreq)
    mag_db = 40 * np.log10(np.maximum(np.abs(h), 1e-12))
    result["magnitude_db"] = mag_db.tolist()
    result["response_note"] = "IIR zero-phase (sosfiltfilt): 40·log10|H| = effective |H|² response."
    z, p, k = scipy_signal.sos2zpk(sos)
    result["stable"] = bool(np.all(np.abs(p) < 1.0))
    if not result["stable"]:
        result["stability_warning"] = "Filter is unstable; poles outside unit circle."
    return result


def mag_db_at(freqs: np.ndarray, mag_db: list[float], f0: float) -> float:
    arr = np.asarray(mag_db)
    return float(arr[np.argmin(np.abs(freqs - f0))])