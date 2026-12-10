import numpy as np
import pytest
from scipy import signal as scipy_signal

from eeg_core.filters import apply_bandpass, apply_notch, filter_frequency_response


def _synthetic_mix(fs=500.0, duration=5.0):
    t = np.arange(0, duration, 1 / fs)
    return np.sin(2 * np.pi * 5 * t) + np.sin(2 * np.pi * 20 * t) + np.sin(2 * np.pi * 60 * t)


@pytest.mark.parametrize("ftype", ["butterworth", "cheby1", "cheby2", "fir"])
def test_bandpass_attenuation_and_zero_phase(ftype):
    fs = 500.0
    x = _synthetic_mix(fs)
    data = x.reshape(1, -1)
    y = apply_bandpass(data, fs, 8.0, 30.0, filter_type=ftype, order=4)
    f, pxx_before = scipy_signal.welch(x, fs=fs, nperseg=1024)
    f, pxx_after = scipy_signal.welch(y[0], fs=fs, nperseg=1024)

    def band_power(pxx, f, f0, bw=2):
        mask = (f >= f0 - bw) & (f <= f0 + bw)
        return np.mean(pxx[mask])

    p5_b, p20_b, p60_b = band_power(pxx_before, f, 5), band_power(pxx_before, f, 20), band_power(pxx_before, f, 60)
    p5_a, p20_a, p60_a = band_power(pxx_after, f, 5), band_power(pxx_after, f, 20), band_power(pxx_after, f, 60)

    assert p5_a < p5_b * 0.3
    assert p60_a < p60_b * 0.3
    assert p20_a > p20_b * 0.3

    corr = scipy_signal.correlate(x, y[0], mode="same")
    lag = np.argmax(corr) - len(x) // 2
    assert abs(lag) <= 2


def test_notch_removes_50hz():
    fs = 500.0
    t = np.arange(0, 4, 1 / fs)
    x = np.sin(2 * np.pi * 10 * t) + np.sin(2 * np.pi * 50 * t)
    data = x.reshape(1, -1)
    y = apply_notch(data, fs, 50.0)
    f, pxx = scipy_signal.welch(y[0], fs=fs, nperseg=1024)
    idx50 = np.argmin(np.abs(f - 50))
    idx10 = np.argmin(np.abs(f - 10))
    assert pxx[idx50] < pxx[idx10] * 0.05