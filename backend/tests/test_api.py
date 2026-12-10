import io

import mne
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _synthetic_csv_bytes(fs=250.0, n_ch=4, duration=4.0, rng=None):
    rng = rng or np.random.default_rng(1)
    n = int(fs * duration)
    data = rng.standard_normal((n_ch, n)) * 10.0
    import pandas as pd

    buf = io.StringIO()
    pd.DataFrame(data).to_csv(buf, index=False, header=False)
    return buf.getvalue().encode()


def test_api_smoke():
    csv = _synthetic_csv_bytes()
    r = client.post("/api/sessions", files={"file": ("test.csv", csv, "text/csv")})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert r.json().get("csv_form_required")

    r = client.post(
        f"/api/sessions/{sid}/csv-metadata",
        json={
            "sfreq": 250,
            "orientation": "channels_x_samples",
            "header": False,
            "channel_names": ["Ch1", "Ch2", "Ch3", "Ch4"],
            "units": "uV",
        },
    )
    assert r.status_code == 200

    r = client.get(f"/api/sessions/{sid}/info")
    assert r.status_code == 200
    assert r.json()["n_channels"] == 4

    r = client.post(f"/api/sessions/{sid}/steps/bandpass", json={"high_pass": 1, "low_pass": 40, "filter_type": "fir"})
    assert r.status_code == 200

    r = client.get(f"/api/sessions/{sid}/signal", params={"stage": "bandpass", "channels": "Ch1,Ch2", "duration": 2})
    assert r.status_code == 200
    assert len(r.json()["data_uv"]) == 2

    r = client.get(f"/api/sessions/{sid}/psd", params={"stage": "bandpass", "channels": "Ch1,Ch2,Ch3"})
    assert r.status_code == 200

    r = client.post(f"/api/sessions/{sid}/features", json={"stage": "bandpass", "channels": ["Ch1", "Ch2"]})
    assert r.status_code == 200
    assert r.json()["n_rows"] == 2

    r = client.post(f"/api/sessions/{sid}/steps/normalise", json={"method": "none"})
    assert r.status_code == 200
    assert r.json().get("warning") is None

    r = client.post(f"/api/sessions/{sid}/steps/normalise", json={"method": "zscore"})
    assert r.status_code == 200
    assert r.json().get("warning")

    r = client.delete(f"/api/sessions/{sid}")
    assert r.status_code == 200


def test_validation_returns_400_not_500():
    csv = _synthetic_csv_bytes()
    r = client.post("/api/sessions", files={"file": ("t.csv", csv, "text/csv")})
    sid = r.json()["session_id"]
    client.post(
        f"/api/sessions/{sid}/csv-metadata",
        json={"sfreq": 250, "orientation": "channels_x_samples", "header": False, "channel_names": ["Ch1", "Ch2", "Ch3", "Ch4"]},
    )
    r = client.post(f"/api/sessions/{sid}/steps/bandpass", json={"high_pass": 50, "low_pass": 10})
    assert r.status_code == 400
    assert "error" in r.json()
    assert r.json()["error"].get("field")
    client.delete(f"/api/sessions/{sid}")


def test_ica_synthetic_16ch():
    rng = np.random.default_rng(0)
    sfreq = 250.0
    data = rng.standard_normal((16, int(sfreq * 20))) * 1e-5
    info = mne.create_info([f"Ch{i}" for i in range(16)], sfreq, "eeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    import tempfile
    from pathlib import Path

    p = Path(tempfile.mkdtemp()) / "synth.fif"
    raw.save(p, overwrite=True)
    r = client.post("/api/sessions", files={"file": ("synth.fif", p.read_bytes(), "application/octet-stream")})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/ica/fit", json={"n_components": 10, "method": "fastica"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    import time

    for _ in range(300):
        st = client.get(f"/api/jobs/{job_id}").json()
        if st["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    assert st["status"] == "done"
    r = client.get(f"/api/sessions/{sid}/ica/components")
    assert r.status_code == 200
    assert "components" in r.json()
    client.delete(f"/api/sessions/{sid}")