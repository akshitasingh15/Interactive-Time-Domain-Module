"""Regression tests for browser QA fixes (items 1–3)."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

import mne
from app.main import app
from eeg_core.filters import apply_bandpass, filter_frequency_response, mag_db_at
from eeg_core.ica import component_payload, fit_ica
from eeg_core.montage import apply_standard_montage, standardize_channel_names
client = TestClient(app)


def _synth_raw(sfreq=160.0, n_ch=4, duration=20.0, names=None, rng=None):
    rng = rng or np.random.default_rng(0)
    n = int(sfreq * duration)
    data = rng.standard_normal((n_ch, n)) * 1e-5
    names = names or [f"Ch{i + 1}" for i in range(n_ch)]
    info = mne.create_info(names, sfreq, "eeg")
    return mne.io.RawArray(data, info, verbose=False)


def test_eegbci_style_channel_names_and_montage():
    raw = _synth_raw(n_ch=4, names=["Fc5.", "C3..", "Cz..", "Oz.."])
    mapping = standardize_channel_names(raw.ch_names)
    assert mapping.get("Fc5.") == "FC5"
    assert mapping.get("C3..") == "C3"
    apply_standard_montage(raw)
    assert "FC5" in raw.ch_names
    loc = np.array(raw.info["chs"][raw.ch_names.index("C3")]["loc"][:3])
    assert np.linalg.norm(loc) > 1e-6


def test_epoch_signal_multi_channel():
    raw = _synth_raw(sfreq=160.0, n_ch=8, duration=30)
    raw.set_annotations(mne.Annotations([2.0, 4.0, 6.0], [0, 0, 0], ["A", "B", "A"]))
    up = client.post("/api/sessions", files={"file": ("t-raw.fif", _mini_fif_bytes(raw), "application/octet-stream")})
    assert up.status_code == 200
    sid = up.json()["session_id"]
    ep = client.post(
        f"/api/sessions/{sid}/steps/epoching",
        json={"mode": "event_locked", "labels": ["A", "B"], "tmin": -0.5, "tmax": 2.0},
    )
    assert ep.status_code == 200
    info = client.get(f"/api/sessions/{sid}/info").json()
    ch5 = ",".join(info["channel_names"][:5])
    resp = client.get(
        f"/api/sessions/{sid}/signal",
        params={"stage": "epoching", "channels": ch5, "epoch_index": 0, "max_points": 2000},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["channels"]) == 5
    assert len(body["data_uv"]) == 5
    psd = client.get(f"/api/sessions/{sid}/psd", params={"stage": "epoching", "channels": ch5})
    assert psd.status_code == 200
    assert len(psd.json()["channels"]) == 5


def _mini_fif_bytes(raw):
    import tempfile
    from pathlib import Path

    p = Path(tempfile.mkdtemp()) / "x-raw.fif"
    raw.save(p, overwrite=True)
    return p.read_bytes()


def _dft_at_db(signal: np.ndarray, sfreq: float, f0: float) -> float:
    fft = np.fft.rfft(signal)
    freqs = np.fft.rfftfreq(len(signal), 1 / sfreq)
    idx = int(np.argmin(np.abs(freqs - f0)))
    return 20 * np.log10(max(np.abs(fft[idx]), 1e-30))


def test_effective_iir_filter_response_matches_sine_attenuation():
    sfreq = 160.0
    hp, lp = 1.0, 40.0
    duration = 30.0
    n = int(sfreq * duration)
    t = np.arange(n) / sfreq

    for ftype in ("butterworth", "cheby1", "cheby2"):
        fr = filter_frequency_response(sfreq, hp, lp, filter_type=ftype, order=4, rs=40.0, rp=0.5)
        f_arr = np.asarray(fr["freqs"])
        mag = np.asarray(fr["magnitude_db"])
        for f0 in (5.0, 20.0, 60.0):
            expected = mag_db_at(f_arr, mag.tolist(), f0)
            sig = np.sin(2 * np.pi * f0 * t)
            out = apply_bandpass(sig.reshape(1, -1), sfreq, hp, lp, filter_type=ftype, order=4, rs=40.0)[0]
            trim = int(2 * sfreq)
            db_in = _dft_at_db(sig[trim:-trim], sfreq, f0)
            db_out = _dft_at_db(out[trim:-trim], sfreq, f0)
            measured = db_out - db_in  # effective |H|² amplitude ratio → 40·log10|H| via DFT
            assert abs(measured - expected) < 1.5, f"{ftype} @{f0}Hz exp={expected:.1f} got={measured:.1f}"

        if ftype == "cheby2":
            stop = mag_db_at(f_arr, mag.tolist(), 55.0)
            assert stop < -30  # equiripple stopband (effective |H|² ≫ single-pass rs)


_STD16 = ["Fp1", "Fp2", "F7", "F3", "Fz", "F4", "F8", "T7", "C3", "Cz", "C4", "T8", "P7", "P3", "Pz", "P4"]


def test_ica_topography_grids_nonempty_and_vary():
    raw = _synth_raw(sfreq=250.0, n_ch=16, duration=65.0, names=_STD16)
    apply_standard_montage(raw)
    ica, _ = fit_ica(raw, n_components=4)
    payload = component_payload(raw, ica)
    assert payload["topography_available"]
    topo = payload["topography"]
    assert topo["grids"]
    pos = np.array([[p["x"], p["y"]] for p in topo["positions"]])
    rmax = float(np.max(np.linalg.norm(pos, axis=1)))
    assert 0.85 <= rmax <= 1.05
    lin = np.linspace(-1.05, 1.05, topo["grid_size"])
    xi, yi = np.meshgrid(lin, lin)
    disk = xi**2 + yi**2 <= 1.0
    n_disk = int(np.sum(disk))
    variances = []
    for g in topo["grids"]:
        z = np.array([[np.nan if v is None else float(v) for v in row] for row in g["z"]])
        finite_in_disk = np.isfinite(z) & disk
        frac = float(np.sum(finite_in_disk)) / n_disk
        assert frac >= 0.75, f"only {frac:.1%} of head disk filled"
        inside = z[finite_in_disk]
        assert np.nanmax(np.abs(inside)) > 0
        variances.append(float(np.nanstd(inside)))
    assert len({round(v, 6) for v in variances}) > 1


def test_rf02_only_without_average_reference():
    raw = _synth_raw(sfreq=250.0, n_ch=16, duration=65.0)
    apply_standard_montage(raw)
    up = client.post("/api/sessions", files={"file": ("ica-raw.fif", _mini_fif_bytes(raw), "application/octet-stream")})
    sid = up.json()["session_id"]
    no_ref = client.post(f"/api/sessions/{sid}/ica/fit", json={"method": "infomax", "n_components": 5})
    assert any("RF-02" in w for w in no_ref.json().get("warnings", []))
    client.post(f"/api/sessions/{sid}/steps/rereference", json={"method": "average"})
    after_ref = client.post(f"/api/sessions/{sid}/ica/fit", json={"method": "infomax", "n_components": 5})
    assert not any("RF-02" in w for w in after_ref.json().get("warnings", []))


def test_signal_match_epoch_from_aligns_times():
    raw = _synth_raw(sfreq=160.0, n_ch=8, duration=30)
    raw.set_annotations(mne.Annotations([2.0, 4.0, 6.0], [0, 0, 0], ["A", "B", "A"]))
    up = client.post("/api/sessions", files={"file": ("ep-align.fif", _mini_fif_bytes(raw), "application/octet-stream")})
    sid = up.json()["session_id"]
    client.post(
        f"/api/sessions/{sid}/steps/epoching",
        json={"mode": "event_locked", "labels": ["A", "B"], "tmin": -0.5, "tmax": 2.0},
    )
    info = client.get(f"/api/sessions/{sid}/info").json()
    ch = info["channel_names"][0]
    before = client.get(
        f"/api/sessions/{sid}/signal",
        params={"stage": "raw", "channels": ch, "match_epoch_from": "epoching", "epoch_index": 0},
    ).json()
    after = client.get(
        f"/api/sessions/{sid}/signal",
        params={"stage": "epoching", "channels": ch, "epoch_index": 0},
    ).json()
    assert len(before["times_s"]) == len(after["times_s"])
    assert abs(before["times_s"][0] - after["times_s"][0]) < 1e-6
    assert abs(before["times_s"][-1] - after["times_s"][-1]) < 0.05


def test_pipeline_skipped_status_for_gap():
    raw = _synth_raw(sfreq=160.0, n_ch=8, duration=20)
    up = client.post("/api/sessions", files={"file": ("skip.fif", _mini_fif_bytes(raw), "application/octet-stream")})
    sid = up.json()["session_id"]
    client.post(f"/api/sessions/{sid}/steps/notch", json={"frequency": 50})
    steps = {s["step"]: s["status"] for s in client.get(f"/api/sessions/{sid}/steps").json()["steps"]}
    assert steps["channel_selection"] == "skipped"
    assert steps["detrend"] == "skipped"
    assert steps["notch"] == "done"