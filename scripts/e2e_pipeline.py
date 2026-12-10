"""End-to-end API smoke test for EEG preprocessing pipeline."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8000/api"


def req(method: str, path: str, body: dict | None = None) -> dict:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=600) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode())
        raise


def main() -> int:
    print("1. Preloaded dataset")
    sess = req("POST", "/sessions/preloaded", {"dataset_id": "eegbci_s01_r04"})
    sid = sess["session_id"]
    print("   session", sid)

    print("2. Notch")
    req("POST", f"/sessions/{sid}/steps/notch", {"frequency": 60})

    for ftype in ("butterworth", "cheby1", "cheby2", "fir"):
        print("3. Bandpass", ftype)
        body = {
            "high_pass": 1.0,
            "low_pass": 40.0,
            "filter_type": ftype,
            "order": 4,
            "rp": 0.5,
            "rs": 40,
            "fir_window": "hamming",
        }
        req("POST", f"/sessions/{sid}/steps/bandpass", body)
        fr = req("GET", f"/sessions/{sid}/filter-response?type={ftype}&high=1&low=40&order=4")
        assert "magnitude_db" in fr

    print("4. Average reference")
    req("POST", f"/sessions/{sid}/steps/rereference", {"method": "average"})

    print("5. ICA fit")
    job = req("POST", f"/sessions/{sid}/ica/fit", {"method": "infomax", "n_components": 15})
    jid = job["job_id"]
    for _ in range(120):
        st = req("GET", f"/jobs/{jid}")
        if st["status"] in ("completed", "done", "failed"):
            break
        time.sleep(1)
    if st["status"] not in ("completed", "done"):
        print("ICA job:", st)
        return 1

    comps = req("GET", f"/sessions/{sid}/ica/components")
    excl = comps.get("pre_exclude", [])[:2]
    req("POST", f"/sessions/{sid}/steps/artifact_removal", {"method": "ica", "exclude": excl})

    print("6. Epoching (sliding)")
    req("POST", f"/sessions/{sid}/steps/epoching", {"mode": "sliding", "length_s": 2.0, "overlap": 0.0})

    print("7. Features")
    feat = req("POST", f"/sessions/{sid}/features", {"features": ["mean", "rms", "std"]})
    assert feat["n_rows"] > 0

    print("8. Synthetic CSV upload")
    import numpy as np

    n_ch, n_samp, sf = 16, 8000, 200.0
    t = np.arange(n_samp) / sf
    data = np.sin(2 * np.pi * 10 * t) + 0.1 * np.random.randn(n_samp)
    mat = np.vstack([data + i * 0.01 for i in range(n_ch)])
    csv_path = Path(tempfile.mkdtemp()) / "synthetic.csv"
    np.savetxt(csv_path, mat, delimiter=",")
    with open(csv_path, "rb") as f:
        multipart = f.read()
    # simple multipart
    boundary = b"----eegboundary"
    body = (
        b"--" + boundary + b"\r\n"
        b'Content-Disposition: form-data; name="file"; filename="synthetic.csv"\r\n'
        b"Content-Type: text/csv\r\n\r\n"
        + multipart
        + b"\r\n--" + boundary + b"--\r\n"
    )
    up = urllib.request.Request(
        f"{BASE}/sessions",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary.decode()}"},
        method="POST",
    )
    with urllib.request.urlopen(up, timeout=60) as resp:
        csv_sess = json.loads(resp.read().decode())
    csid = csv_sess["session_id"]
    req(
        "POST",
        f"/sessions/{csid}/csv-metadata",
        {
            "sfreq": sf,
            "orientation": "channels_x_samples",
            "header": False,
            "units": "uV",
        },
    )
    req("POST", f"/sessions/{csid}/steps/notch", {"frequency": 50})

    print("OK — all flows passed")
    req("DELETE", f"/sessions/{sid}")
    req("DELETE", f"/sessions/{csid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())