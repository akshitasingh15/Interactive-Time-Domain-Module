"""Synthetic preloaded datasets and signal sanity checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy import signal as scipy_signal

from app.main import app
from eeg_core.inspect import compute_psd_welch
from eeg_core.synthetic import PRESETS_BY_ID, generate_channel_data

client = TestClient(app)

SYNTHETIC_IDS = ["rest", "noisy", "mi", "sleep"]


@pytest.fixture(params=SYNTHETIC_IDS)
def synthetic_session(request):
    r = client.post("/api/sessions/preloaded", json={"dataset_id": request.param})
    assert r.status_code == 200, r.text
    body = r.json()
    sid = body["session_id"]
    yield request.param, sid, body["metadata"]
    client.delete(f"/api/sessions/{sid}")


def test_datasets_list_has_five_preloaded():
    r = client.get("/api/datasets")
    assert r.status_code == 200
    datasets = r.json()["datasets"]
    assert len(datasets) == 5
    assert [d["id"] for d in datasets[:4]] == SYNTHETIC_IDS
    assert datasets[0]["synthetic"] is True
    assert datasets[-1]["id"] == "eegbci_s01_r04"
    assert datasets[-1]["synthetic"] is False


@pytest.mark.parametrize("preset_id", SYNTHETIC_IDS)
def test_synthetic_load_metadata(preset_id):
    preset = PRESETS_BY_ID[preset_id]
    r = client.post("/api/sessions/preloaded", json={"dataset_id": preset_id})
    assert r.status_code == 200
    meta = r.json()["metadata"]
    sid = r.json()["session_id"]
    assert meta["channel_names"] == preset["labels"]
    assert meta["sfreq"] == float(preset["fs"])
    assert meta["duration_s"] == pytest.approx(float(preset["duration"]), rel=0.01)
    assert meta["has_events"] is True
    ev = client.get(f"/api/sessions/{sid}/events").json()
    assert ev["count"] == len(preset["events"])
    client.delete(f"/api/sessions/{sid}")


def _band_power(data_1d: np.ndarray, sfreq: float, fmin: float, fmax: float) -> float:
    freqs, psd = compute_psd_welch(data_1d[np.newaxis, :], sfreq)
    mask = (freqs >= fmin) & (freqs <= fmax)
    return float(np.trapz(psd[0, mask], freqs[mask]))


def test_rest_o1_alpha_increases_after_eyes_closed():
    ch_names, data_uv, sfreq, _, _ = generate_channel_data("rest")
    o1 = data_uv[ch_names.index("O1")]
    i0, i1 = int(0 * sfreq), int(15 * sfreq)
    i2, i3 = int(15 * sfreq), int(30 * sfreq)
    p_early = _band_power(o1[i0:i1], sfreq, 8, 12)
    p_late = _band_power(o1[i2:i3], sfreq, 8, 12)
    assert p_late > p_early * 1.2


def test_noisy_line_harmonics():
    ch_names, data_uv, sfreq, _, _ = generate_channel_data("noisy")
    freqs, psd = compute_psd_welch(data_uv, sfreq)
    mean_psd = np.mean(psd, axis=0)

    def peak_at(hz: float, bw: float = 1.5) -> float:
        m = (freqs >= hz - bw) & (freqs <= hz + bw)
        return float(np.max(mean_psd[m]))

    wide = float(np.median(mean_psd[(freqs > 2) & (freqs < 45)]))
    assert peak_at(60) > wide * 8
    assert peak_at(120) > wide * 2


def test_mi_c3_mu_suppressed_during_imagery():
    ch_names, data_uv, sfreq, events, _ = generate_channel_data("mi")
    c3 = data_uv[ch_names.index("C3")]

    def win_mask(t0: float, t1: float) -> np.ndarray:
        i0, i1 = int(t0 * sfreq), int(t1 * sfreq)
        return c3[i0:i1]

    # Baseline 0–3 s vs first imagery epoch 3–6 s (both outside overlapping windows)
    p_base = _band_power(win_mask(0, 3), sfreq, 9, 13)
    p_imagery = _band_power(win_mask(3.2, 5.8), sfreq, 9, 13)
    assert p_imagery < p_base * 0.75


def test_sleep_delta_dominant():
    _, data_uv, sfreq, _, _ = generate_channel_data("sleep")
    cz = data_uv[0]
    freqs, psd = compute_psd_welch(cz[np.newaxis, :], sfreq)
    low = float(np.trapz(psd[0, freqs <= 4], freqs[freqs <= 4]))
    high = float(np.trapz(psd[0, (freqs >= 8) & (freqs <= 30)], freqs[(freqs >= 8) & (freqs <= 30)]))
    assert low > high * 2


def test_ica_blocked_on_synthetic_not_500():
    r = client.post("/api/sessions/preloaded", json={"dataset_id": "rest"})
    sid = r.json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/ica/fit", json={"method": "infomax"})
    assert r.status_code == 400
    assert "fewer than 8 channels" in r.json()["error"]["message"].lower()
    client.delete(f"/api/sessions/{sid}")


def test_sleep_average_rereference_warning():
    r = client.post("/api/sessions/preloaded", json={"dataset_id": "sleep"})
    sid = r.json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/steps/rereference", json={"method": "average"})
    assert r.status_code == 200
    assert "only one channel" in (r.json().get("warning") or "").lower()
    client.delete(f"/api/sessions/{sid}")


FIXTURE_JS = Path(__file__).resolve().parent / "fixtures" / "synthetic_reference.mjs"


def _run_js_preset(preset_id: str) -> dict | None:
    import json
    import shutil
    import subprocess

    if shutil.which("node") is None:
        return None
    proc = subprocess.run(
        ["node", str(FIXTURE_JS), preset_id],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip(f"node failed for {preset_id}: {proc.stderr}")
    return json.loads(proc.stdout)


def test_waveforms_match_js_reference():
    """Full µV arrays from the reference me() must match generate_channel_data bit-for-bit (atol 1e-6)."""
    max_abs: dict[str, float] = {}
    for preset_id in SYNTHETIC_IDS:
        js = _run_js_preset(preset_id)
        if js is None:
            pytest.skip("node not on PATH")
        ch_names_py, data_py, _, _, _ = generate_channel_data(preset_id)
        ch_names_js = js["channels"]
        data_js = np.asarray(js["data_uv"], dtype=np.float64)
        assert ch_names_py == ch_names_js
        assert data_py.shape == data_js.shape
        diff = np.abs(data_py - data_js)
        max_abs[preset_id] = float(np.max(diff))
        assert np.allclose(data_py, data_js, rtol=0, atol=1e-6), (
            f"{preset_id}: max|diff|={max_abs[preset_id]:.3e} (per-preset maxima: {max_abs})"
        )