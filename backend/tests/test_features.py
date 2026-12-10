import numpy as np
import pytest

from eeg_core.features import compute_features_on_signal, higuchi_fd


def test_constant_signal_ac07():
    x = np.ones(500)
    ft = compute_features_on_signal(x, 250.0, ["std", "skewness", "kurtosis"])
    assert ft["values"]["std"] == 0.0
    assert "skewness" in ft["nan_flags"]
    assert "kurtosis" in ft["nan_flags"]


def test_sine_zero_crossings_ac07():
    f, T, fs = 10.0, 1.0, 1000.0
    t = np.arange(0, T, 1 / fs)
    x = np.sin(2 * np.pi * f * t)
    ft = compute_features_on_signal(x, fs, ["zero_crossings"])
    expected = 2 * f * T
    assert ft["values"]["zero_crossings"] == pytest.approx(expected, rel=0.05)


def test_higuchi_white_noise_vs_sine():
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(2000)
    sine = np.sin(2 * np.pi * 5 * np.arange(2000) / 250.0)
    fd_noise = higuchi_fd(noise, kmax=10)
    fd_sine = higuchi_fd(sine, kmax=10)
    assert fd_noise == pytest.approx(2.0, abs=0.35)
    assert fd_sine == pytest.approx(1.0, abs=0.35)