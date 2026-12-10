"""Validation rules V-01 through V-09."""

from typing import Any, Optional


class ValidationError(Exception):
    def __init__(self, code: str, message: str, field: Optional[str] = None):
        self.code = code
        self.message = message
        self.field = field
        super().__init__(message)


def validate_bandpass(
    high_pass: Optional[float],
    low_pass: Optional[float],
    sfreq: float,
) -> None:
    """V-01: 0 < high-pass < low-pass < Nyquist (when both set)."""
    nyquist = sfreq / 2.0
    if high_pass is not None and high_pass <= 0:
        raise ValidationError("V-01", "High-pass must be greater than 0 Hz", "high_pass")
    if low_pass is not None and low_pass >= nyquist:
        raise ValidationError(
            "V-01",
            f"Low-pass must be below Nyquist ({nyquist:.1f} Hz)",
            "low_pass",
        )
    if high_pass is not None and low_pass is not None and high_pass >= low_pass:
        raise ValidationError(
            "V-01",
            "High-pass must be less than low-pass",
            "high_pass",
        )


def validate_filter_order(order: int, field: str = "order") -> None:
    if order < 1 or order > 10:
        raise ValidationError("V-01", "Filter order must be between 1 and 10", field)


def validate_notch(
    freq: float,
    harmonics: Optional[list[float]],
    sfreq: float,
) -> None:
    """V-02: notch and harmonics below Nyquist."""
    nyquist = sfreq / 2.0
    if freq <= 0 or freq >= nyquist:
        raise ValidationError(
            "V-02",
            f"Notch frequency must be between 0 and Nyquist ({nyquist:.1f} Hz)",
            "frequency",
        )
    if harmonics:
        for i, h in enumerate(harmonics):
            if h >= nyquist:
                raise ValidationError(
                    "V-02",
                    f"Harmonic {h} Hz must be below Nyquist ({nyquist:.1f} Hz)",
                    f"harmonics[{i}]",
                )


def validate_resample(target_sfreq: float, low_pass: Optional[float], original_sfreq: float) -> None:
    """V-03: target >= 2.5 * low-pass and < original rate."""
    if target_sfreq >= original_sfreq:
        raise ValidationError(
            "V-03",
            "Target sampling rate must be below the original rate",
            "target_sfreq",
        )
    if low_pass is not None and target_sfreq < 2.5 * low_pass:
        raise ValidationError(
            "V-03",
            f"Target rate must be at least 2.5× low-pass cutoff ({2.5 * low_pass:.1f} Hz)",
            "target_sfreq",
        )


def validate_epoch_window(tmin: float, tmax: float, sfreq: float) -> None:
    """V-04: tmin < tmax; at least 10 samples."""
    if tmin >= tmax:
        raise ValidationError("V-04", "tmin must be less than tmax", "tmin")
    n_samples = int(round((tmax - tmin) * sfreq))
    if n_samples < 10:
        raise ValidationError(
            "V-04",
            "Epoch window must contain at least 10 samples",
            "tmax",
        )


def validate_baseline_window(baseline_start: float, baseline_end: float, epoch_tmin: float, epoch_tmax: float) -> None:
    """V-05: baseline window within epoch."""
    if baseline_start < epoch_tmin or baseline_end > epoch_tmax:
        raise ValidationError(
            "V-05",
            "Baseline window must lie within the epoch window",
            "baseline_start",
        )
    if baseline_start >= baseline_end:
        raise ValidationError("V-05", "Baseline start must be before baseline end", "baseline_start")


def validate_start_end_labels(start_label: str, end_label: str, labels_present: set[str]) -> None:
    """V-06."""
    if start_label not in labels_present:
        raise ValidationError("V-06", f"Start label '{start_label}' not found in events", "start_label")
    if end_label not in labels_present:
        raise ValidationError("V-06", f"End label '{end_label}' not found in events", "end_label")


def validate_sliding_window(length_s: float, overlap_fraction: float) -> None:
    """V-07."""
    if length_s < 0.5:
        raise ValidationError("V-07", "Sliding window length must be at least 0.5 s", "length_s")
    if overlap_fraction < 0 or overlap_fraction >= 1.0:
        raise ValidationError("V-07", "Overlap must be from 0 to under 100%", "overlap")


def validate_ica_n_components(n_components: int, n_channels: int) -> None:
    """V-08."""
    if n_components > n_channels - 1:
        raise ValidationError(
            "V-08",
            f"ICA components must be at most channels−1 ({n_channels - 1})",
            "n_components",
        )
    if n_components < 1:
        raise ValidationError("V-08", "ICA must have at least 1 component", "n_components")


def fractal_min_samples(n_samples: int) -> bool:
    """V-09: at least 50 samples for fractal dimension."""
    return n_samples >= 50