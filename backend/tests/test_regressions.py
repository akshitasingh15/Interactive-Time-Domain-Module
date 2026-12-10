"""Regression tests for code-review fixes (items 1–13)."""

from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path

import mne
import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy import signal as scipy_signal
from scipy import stats

from app.main import app
from eeg_core.artifacts import threshold_repair
from eeg_core.epoch_data import build_variable_epochs_from_segments
from eeg_core.features import compute_features_on_signal
from eeg_core.filters import apply_bandpass, filter_frequency_response, mag_db_at
from eeg_core.ica import ICLABEL_CLASS_NAMES, fit_ica, label_components, preselect_artifact_components
from eeg_core.montage import apply_standard_montage, topomap_positions
from eeg_core.pipeline import PipelineState
from eeg_core.features import build_feature_aggregates

client = TestClient(app)


def _synth_raw(sfreq=250.0, n_ch=4, duration=20.0, rng=None):
    rng = rng or np.random.default_rng(0)
    n = int(sfreq * duration)
    data = rng.standard_normal((n_ch, n)) * 1e-5
    info = mne.create_info([f"Ch{i + 1}" for i in range(n_ch)], sfreq, "eeg")
    return mne.io.RawArray(data, info, verbose=False)


# 1) Re-apply step uses upstream input
def test_reapply_bandpass_uses_upstream_not_downstream():
    rng = np.random.default_rng(1)
    raw = _synth_raw()
    raw._data += rng.standard_normal(raw._data.shape) * 5e-6
    ps = PipelineState(raw)
    ps.apply_notch({"frequency": 50})
    bp1 = ps.apply_bandpass({"high_pass": 1, "low_pass": 40, "filter_type": "fir"})
    first = ps.snapshots["bandpass"].raw.get_data().copy()
    ps.apply_rereference({"method": "average"})
    bp_params = {"high_pass": 1, "low_pass": 40, "filter_type": "fir"}
    ps.apply_bandpass(bp_params)
    second = ps.snapshots["bandpass"].raw.get_data().copy()
    assert np.allclose(first, second)


# 2) Post-epoching resample/normalise on epochs
def test_epoch_baseline_resample_preserves_baseline_and_sfreq():
    sfreq = 200.0
    t = np.arange(0, 10, 1 / sfreq)
    data = np.ones((2, len(t))) * 5e-5
    raw = mne.io.RawArray(data, mne.create_info(["Fz", "Cz"], sfreq, "eeg"), verbose=False)
    raw.set_annotations(mne.Annotations([1.0, 4.0], [0, 0], ["A", "B"]))
    ps = PipelineState(raw)
    ps.apply_epoching({"mode": "event_locked", "labels": ["A", "B"], "tmin": -0.2, "tmax": 0.5})
    ps.apply_baseline_correction({"start": -0.2, "end": 0.0})
    base_snap = ps.snapshots["baseline_correction"].epoch_data
    ep0 = base_snap.get_epoch_array(0)
    # baseline window mean near 0 (channel 0)
    n_base = int(0.2 * sfreq)
    assert np.abs(np.mean(ep0[0, :n_base])) < 1e-7
    ps.last_low_pass = 40
    ps.apply_resampling({"target_sfreq": 100.0})
    assert ps.snapshots["resampling"].sfreq == pytest.approx(100.0)
    ec = ps.snapshots["resampling"].epoch_data
    ep0r = ec.get_epoch_array(0)
    n_base_r = int(0.2 * 100.0)
    assert np.abs(np.mean(ep0r[0, :n_base_r])) < 1e-6


def test_normalise_after_epoching_changes_data():
    raw = _synth_raw(n_ch=2, duration=5)
    raw.set_annotations(mne.Annotations([1.0], [0], ["A"]))
    ps = PipelineState(raw)
    ps.apply_epoching({"mode": "event_locked", "labels": ["A"], "tmin": 0, "tmax": 1.0})
    before = ps.snapshots["epoching"].epoch_data.mne_epochs.get_data().copy()
    ps.apply_normalise({"method": "zscore"})
    after = ps.snapshots["normalise"].epoch_data.mne_epochs.get_data()
    assert not np.allclose(before, after)


# 3) ICLabel full probability matrix
def test_iclabel_preselect_logic_unit():
    probs = np.zeros((3, 7))
    probs[0, 2] = 0.85  # eye
    probs[1, 0] = 0.99
    probs[2, 1] = 0.81
    assert preselect_artifact_components(probs) == [0, 2]


@pytest.mark.slow
def test_iclabel_probability_matrix_shape():
    sfreq = 250.0
    n = int(sfreq * 60)
    std = [
        "Fp1", "Fp2", "F7", "F3", "Fz", "F4", "F8",
        "T7", "C3", "Cz", "C4", "T8", "P7", "P3", "Pz", "P4",
    ]
    rng = np.random.default_rng(5)
    data = rng.standard_normal((16, n)) * 1e-5
    raw = mne.io.RawArray(data, mne.create_info(std, sfreq, "eeg"), verbose=False)
    apply_standard_montage(raw)
    raw.filter(1, 40, verbose=False)
    raw.set_eeg_reference("average", verbose=False)
    ica, _ = fit_ica(raw, n_components=10)
    probs, ok, names_out = label_components(raw, ica)
    if not ok:
        pytest.skip("ICLabel/onnx not available in this environment")
    assert probs.shape[1] == 7
    assert names_out == ICLABEL_CLASS_NAMES
    assert np.allclose(probs.sum(axis=1), 1.0, atol=1e-4)


# 4) Topography positions not zero
def test_topography_positions_standard_1020():
    names = ["Fp1", "Fp2", "F3", "F4", "Cz"]
    raw = _synth_raw(n_ch=len(names))
    raw.rename_channels({f"Ch{i + 1}": n for i, n in enumerate(names)})
    apply_standard_montage(raw)
    pos = topomap_positions(raw.info, names)
    assert pos is not None
    arr = np.asarray(pos)
    assert np.any(np.abs(arr) > 1e-3)
    assert len(np.unique(arr.round(4), axis=0)) > 1


# 5) FIR frequency response
def test_fir_frequency_response_passband_and_stopband():
    sfreq = 250.0
    resp = filter_frequency_response(sfreq, 8, 30, filter_type="fir")
    freqs = np.asarray(resp["freqs"])
    mag = resp["magnitude_db"]
    assert mag_db_at(freqs, mag, 15) > -1.0
    assert mag_db_at(freqs, mag, 2) <= -20
    assert mag_db_at(freqs, mag, 50) <= -20
    t = np.arange(0, 5, 1 / sfreq)
    sig = np.sin(2 * np.pi * 15 * t)
    out = apply_bandpass(sig.reshape(1, -1), sfreq, 8, 30, filter_type="fir")[0]
    p_in = np.mean(sig**2)
    p_out = np.mean(out**2)
    assert p_out > 0.5 * p_in


# 6) One-sided IIR
@pytest.mark.parametrize("ftype", ["butterworth", "cheby1", "cheby2"])
def test_iir_lowpass_only(ftype):
    sfreq = 500.0
    t = np.arange(0, 4, 1 / sfreq)
    x = np.sin(2 * np.pi * 10 * t) + np.sin(2 * np.pi * 60 * t)
    y = apply_bandpass(x.reshape(1, -1), sfreq, None, 30, filter_type=ftype)[0]
    f, pxx = scipy_signal.welch(y, fs=sfreq, nperseg=1024)

    def bp(pxx, f, c):
        m = (f >= c - 2) & (f <= c + 2)
        return np.mean(pxx[m])

    assert bp(pxx, f, 10) > bp(pxx, f, 60) * 3


@pytest.mark.parametrize("ftype", ["butterworth", "cheby1", "cheby2"])
def test_iir_highpass_only(ftype):
    sfreq = 500.0
    t = np.arange(0, 4, 1 / sfreq)
    drift = np.linspace(-1, 1, len(t))
    x = 0.2 * np.sin(2 * np.pi * 0.2 * t) + drift * 1e-5
    y = apply_bandpass(x.reshape(1, -1), sfreq, 1.0, None, filter_type=ftype)[0]
    assert np.std(y - y.mean()) < np.std(x - x.mean())


# 7) Variable-length start/end epochs
def test_start_end_variable_epoch_lengths():
    sfreq = 100.0
    n = int(sfreq * 10)
    raw = mne.io.RawArray(np.zeros((2, n)), mne.create_info(["Fz", "Cz"], sfreq, "eeg"), verbose=False)
    raw.set_annotations(
        mne.Annotations([1.0, 3.0, 4.0, 9.0], [0, 0, 0, 0], ["go", "stop", "go", "stop"])
    )
    ps = PipelineState(raw)
    ps.apply_epoching({"mode": "start_end", "start_label": "go", "end_label": "stop"})
    ec = ps.snapshots["epoching"].epoch_data
    assert len(ec) == 2
    assert ec.get_epoch_array(0).shape[1] == int(2 * sfreq)
    assert ec.get_epoch_array(1).shape[1] == int(5 * sfreq)
    assert ec.get_epoch_label(0) == "go"
    rows = []
    from eeg_core.features import compute_features_on_signal

    for ei in range(len(ec)):
        for ci, ch in enumerate(ec.ch_names):
            x = ec.get_epoch_array(ei)[ci]
            ft = compute_features_on_signal(x, sfreq, ["mean", "std"])
            rows.append({"channel": ch, "epoch_id": ei, "label": ec.get_epoch_label(ei), **ft["values"]})
    assert len(rows) == 4


# 8) Skewness/kurtosis scipy default
def test_skew_kurtosis_match_scipy_default():
    x = np.random.default_rng(0).standard_normal(500) * 1e-6
    ft = compute_features_on_signal(x, 250.0, ["skewness", "kurtosis"])
    assert ft["values"]["skewness"] == pytest.approx(float(stats.skew(x)), abs=1e-12)
    assert ft["values"]["kurtosis"] == pytest.approx(float(stats.kurtosis(x)), abs=1e-12)


# 9) Threshold margin_ms
def test_threshold_margin_ms_dilation():
    sfreq = 1000.0
    x = np.zeros(2000)
    x[1000] = 200e-6
    out, _ = threshold_repair(x.reshape(1, -1), sfreq, threshold_uv=100, margin_ms=50)
    repaired = out[0]
    # 50 ms = 50 samples each side -> ~101 samples touched
    region = repaired[950:1051]
    assert not np.array_equal(region, x[950:1051])
    assert np.max(np.abs(np.diff(repaired[949:1052]))) < 50e-6


# 10–11) File download exports
def test_export_download_fif_and_edf(tmp_path):
    raw = _synth_raw()
    p = tmp_path / "raw_eeg.fif"
    raw.save(p, overwrite=True)
    r = client.post("/api/sessions", files={"file": ("raw_eeg.fif", p.read_bytes(), "application/octet-stream")})
    sid = r.json()["session_id"]
    r = client.get(f"/api/sessions/{sid}/export/raw", params={"format": "edf"})
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "").lower()
    edf_path = tmp_path / "rt.edf"
    edf_path.write_bytes(r.content)
    back = mne.io.read_raw_edf(edf_path, preload=True, verbose=False)
    assert back.info["sfreq"] == pytest.approx(raw.info["sfreq"])
    assert len(back.ch_names) == len(raw.ch_names)
    client.delete(f"/api/sessions/{sid}")


# 12) Feature aggregates
def test_feature_aggregates_two_labels():
    sfreq = 100.0
    raw = _synth_raw(sfreq=sfreq, duration=8)
    raw.set_annotations(mne.Annotations([1.0, 3.0, 5.0], [0, 0, 0], ["X", "Y", "X"]))
    ps = PipelineState(raw)
    ps.apply_epoching({"mode": "event_locked", "labels": ["X", "Y"], "tmin": 0, "tmax": 1.0})
    rows = []
    ec = ps.snapshots["epoching"].epoch_data
    for ei in range(len(ec)):
        for ch in ec.ch_names:
            x = ec.get_epoch_array(ei)[0]
            rows.append({"epoch_id": ei, "label": ec.get_epoch_label(ei), "channel": ch, "mean": float(np.mean(x))})
    agg = build_feature_aggregates(rows, ["mean"])
    assert len(agg["per_label_channel"]) >= 2
    labels = {a["label"] for a in agg["per_label_channel"]}
    assert "X" in labels and "Y" in labels


# 13) Pipeline log metadata
def test_pipeline_log_has_seeds_and_versions():
    ps = PipelineState(_synth_raw())
    ps.apply_notch({"frequency": 50})
    log = ps.pipeline_log_export()
    assert log["ica_random_seed"] == 97
    assert "mne_icalabel" in log["library_versions"]
    assert "fastapi" in log["library_versions"]


def test_eegbci_download_uses_subject_keyword(monkeypatch, tmp_path):
    from eeg_core.io import _preloaded_edf_path

    seen: dict = {}

    def fake_load_data(**kwargs):
        seen.update(kwargs)
        edf = tmp_path / "downloaded.edf"
        np.save(edf.with_suffix(".npy"), np.zeros(1))
        edf.write_bytes(b"0")
        return str(edf)

    monkeypatch.setattr(mne.datasets.eegbci, "load_data", fake_load_data)
    cache = tmp_path / "cache"
    p = _preloaded_edf_path(1, 4, cache)
    assert p.exists()
    assert seen.get("subject") == 1
    assert seen.get("runs") == [4]