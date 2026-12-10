"""Time-domain features FE-01..FE-05."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from scipy import stats

from eeg_core.validation import fractal_min_samples

NORMALISE_WARNING = (
    "Normalisation (z-score or min-max) makes amplitude-based features "
    "(mean, std, RMS, Hjorth activity, peak-to-peak, AUC) meaningless or "
    "identical across channels."
)


def higuchi_fd(x: np.ndarray, kmax: int = 10) -> float:
    """Higuchi fractal dimension (1–2 for typical EEG-like signals)."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    if n < 50:
        return float("nan")
    lk = np.zeros(kmax)
    for k in range(1, kmax + 1):
        ll = np.zeros(k)
        for m in range(k):
            n_max = int((n - m - 1) / k)
            if n_max < 1:
                ll[m] = np.nan
                continue
            path = x[m + np.arange(n_max + 1) * k]
            ll[m] = np.sum(np.abs(np.diff(path))) * (n - 1) / (n_max * k * k)
        mean_ll = np.nanmean(ll)
        if mean_ll <= 0 or np.isnan(mean_ll):
            lk[k - 1] = np.nan
        else:
            lk[k - 1] = np.log(mean_ll)
    xx = np.log(1.0 / np.arange(1, kmax + 1))
    valid = ~np.isnan(lk)
    if valid.sum() < 2:
        return float("nan")
    slope, _ = np.polyfit(xx[valid], lk[valid], 1)
    return float(slope)


def petrosian_fd(x: np.ndarray) -> float:
    n = len(x)
    if n < 50:
        return float("nan")
    x = np.asarray(x, dtype=np.float64)
    N_delta = np.sum(np.diff(np.sign(np.diff(x))) != 0)
    if N_delta == 0:
        return float("nan")
    return float(np.log10(n) / (np.log10(n) + np.log10(n / (n + 0.4 * N_delta))))


def katz_fd(x: np.ndarray) -> float:
    n = len(x)
    if n < 50:
        return float("nan")
    x = np.asarray(x, dtype=np.float64)
    L = np.sum(np.sqrt(1 + np.diff(x) ** 2))
    d = np.max(np.abs(x - x[0]))
    if d < 1e-20 or L < 1e-20:
        return float("nan")
    return float(np.log10(n) / (np.log10(d / L) + np.log10(n)))


def zero_crossings(x: np.ndarray, threshold: float = 0.0) -> tuple[int, float]:
    x = x - np.mean(x)
    if threshold > 0:
        x = np.where(np.abs(x) < threshold, 0, x)
    signs = np.sign(x)
    signs[signs == 0] = 1
    crossings = int(np.sum(np.abs(np.diff(signs)) > 0))
    return crossings, crossings


def compute_features_on_signal(
    x: np.ndarray,
    sfreq: float,
    feature_names: list[str],
    ddof: int = 1,
    fractal_method: str = "higuchi",
    kmax: int = 10,
    zc_threshold: float = 0.0,
) -> dict[str, Any]:
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    values: dict[str, float] = {}
    nan_flags: list[str] = []
    const = np.std(x) < 1e-15 or n < 2

    def set_nan(name: str):
        values[name] = float("nan")
        nan_flags.append(name)

    if "mean" in feature_names:
        values["mean"] = float(np.mean(x)) if n else float("nan")

    if "std" in feature_names:
        if const:
            values["std"] = 0.0 if n else float("nan")
        else:
            values["std"] = float(np.std(x, ddof=ddof))

    if "skewness" in feature_names:
        if const or n < 3:
            set_nan("skewness")
        else:
            values["skewness"] = float(stats.skew(x))

    if "kurtosis" in feature_names:
        if const or n < 4:
            set_nan("kurtosis")
        else:
            values["kurtosis"] = float(stats.kurtosis(x))

    if "zero_crossings" in feature_names:
        zc, _ = zero_crossings(x, zc_threshold)
        values["zero_crossings"] = float(zc)
        values["zero_crossings_per_s"] = float(zc / (n / sfreq)) if n else float("nan")

    if "hjorth_activity" in feature_names:
        values["hjorth_activity"] = float(np.var(x)) if n else float("nan")

    if "hjorth_mobility" in feature_names or "hjorth_complexity" in feature_names:
        if const or n < 2:
            if "hjorth_mobility" in feature_names:
                set_nan("hjorth_mobility")
            if "hjorth_complexity" in feature_names:
                set_nan("hjorth_complexity")
        else:
            d = np.diff(x)
            var_x = np.var(x)
            var_d = np.var(d)
            mob = np.sqrt(var_d / var_x) if var_x > 0 else float("nan")
            if "hjorth_mobility" in feature_names:
                values["hjorth_mobility"] = float(mob)
            if "hjorth_complexity" in feature_names:
                if np.isnan(mob) or mob == 0:
                    set_nan("hjorth_complexity")
                else:
                    dd = np.diff(d)
                    mob_d = np.sqrt(np.var(dd) / var_d) if var_d > 0 else float("nan")
                    values["hjorth_complexity"] = float(mob_d / mob) if not np.isnan(mob_d) else float("nan")

    if "fractal_dimension" in feature_names:
        if not fractal_min_samples(n):
            set_nan("fractal_dimension")
        else:
            if fractal_method == "higuchi":
                values["fractal_dimension"] = higuchi_fd(x, kmax)
            elif fractal_method == "petrosian":
                values["fractal_dimension"] = petrosian_fd(x)
            elif fractal_method == "katz":
                values["fractal_dimension"] = katz_fd(x)
            else:
                values["fractal_dimension"] = higuchi_fd(x, kmax)

    if "rms" in feature_names:
        values["rms"] = float(np.sqrt(np.mean(x**2))) if n else float("nan")

    if "peak_to_peak" in feature_names:
        values["peak_to_peak"] = float(np.ptp(x)) if n else float("nan")

    if "auc" in feature_names:
        dt = 1.0 / sfreq
        values["auc"] = float(np.trapezoid(np.abs(x), dx=dt)) if n else float("nan")

    if "line_length" in feature_names:
        values["line_length"] = float(np.sum(np.abs(np.diff(x)))) if n > 1 else float("nan")

    return {"values": values, "nan_flags": nan_flags}


def apply_normalise(data: np.ndarray, method: str) -> np.ndarray:
    if method == "none":
        return data
    out = data.copy()
    if method == "zscore":
        for i in range(out.shape[0]):
            sd = np.std(out[i])
            if sd > 1e-20:
                out[i] = (out[i] - np.mean(out[i])) / sd
            else:
                out[i] = out[i] - np.mean(out[i])
    elif method == "minmax":
        for i in range(out.shape[0]):
            mn, mx = out[i].min(), out[i].max()
            if mx - mn > 1e-20:
                out[i] = (out[i] - mn) / (mx - mn)
    return out


def build_feature_aggregates(rows: list[dict], feature_names: list[str]) -> dict[str, Any]:
    """FE-03: per-channel and per-label aggregates."""
    import pandas as pd

    if not rows:
        return {"per_channel": [], "per_label_channel": []}
    df = pd.DataFrame(rows)
    per_ch = []
    has_epochs = df["epoch_id"].notna().any()
    if has_epochs:
        for ch, g in df.groupby("channel"):
            entry = {"channel": ch, "n_epochs": int(len(g))}
            for f in feature_names:
                if f in g.columns:
                    vals = g[f].dropna()
                    if len(vals):
                        entry[f"{f}_mean"] = float(vals.mean())
                        entry[f"{f}_std"] = float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
            per_ch.append(entry)
        per_lbl = []
        for (lbl, ch), g in df.groupby(["label", "channel"]):
            entry = {"label": lbl, "channel": ch, "n": int(len(g))}
            for f in feature_names:
                if f in g.columns:
                    vals = g[f].dropna()
                    if len(vals):
                        entry[f"{f}_mean"] = float(vals.mean())
                        entry[f"{f}_std"] = float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
            per_lbl.append(entry)
        return {"per_channel": per_ch, "per_label_channel": per_lbl}
    for _, row in df.iterrows():
        per_ch.append({"channel": row["channel"], **{f: row.get(f) for f in feature_names if f in row}})
    return {"per_channel": per_ch, "per_label_channel": []}