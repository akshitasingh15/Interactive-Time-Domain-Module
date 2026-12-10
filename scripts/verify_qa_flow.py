"""QA verification: PhysioNet pipeline with ICA + epoching."""
from __future__ import annotations

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8000/api"


def req(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json"} if data else {}
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(r, timeout=600) as resp:
        return json.loads(resp.read().decode())


def main() -> int:
    print("load preloaded")
    s = req("POST", "/sessions/preloaded", {"dataset_id": "eegbci_s01_r04"})
    sid = s["session_id"]
    info = req("GET", f"/sessions/{sid}/info")
    print(" channels sample", info["channel_names"][:5])
    req("POST", f"/sessions/{sid}/steps/notch", {"frequency": 60})
    req("POST", f"/sessions/{sid}/steps/bandpass", {
        "high_pass": 1.0,
        "low_pass": 40.0,
        "filter_type": "cheby2",
        "order": 4,
        "rs": 40,
    })
    req("POST", f"/sessions/{sid}/steps/rereference", {"method": "average"})
    job = req("POST", f"/sessions/{sid}/ica/fit", {"method": "infomax", "n_components": 20})
    jid = job["job_id"]
    for _ in range(180):
        st = req("GET", f"/jobs/{jid}")
        if st["status"] in ("done", "failed"):
            break
        time.sleep(1)
    comps = req("GET", f"/sessions/{sid}/ica/components")
    print(
        " ICA iclabel_available=",
        comps["iclabel_available"],
        "topography=",
        comps["topography_available"],
        "pre_exclude=",
        len(comps.get("pre_exclude", [])),
    )
    req("POST", f"/sessions/{sid}/steps/artifact_removal", {"method": "ica", "exclude": comps.get("pre_exclude", [])})
    ev = req("GET", f"/sessions/{sid}/events")
    labels = sorted({row["label"] for row in ev.get("summary", []) if row["label"].startswith("T")})[:2]
    if len(labels) < 2:
        labels = ["T1", "T2"]
    req("POST", f"/sessions/{sid}/steps/epoching", {
        "mode": "event_locked",
        "labels": labels,
        "tmin": -0.5,
        "tmax": 2.0,
    })
    ch = ",".join(info["channel_names"][:5])
    sig = req("GET", f"/sessions/{sid}/signal?stage=epoching&channels={ch}&epoch_index=0&max_points=2000")
    psd = req("GET", f"/sessions/{sid}/psd?stage=epoching&channels={ch}")
    feat = req("POST", f"/sessions/{sid}/features", {"stage": "epoching", "channels": info["channel_names"][:8]})
    print(" signal ch", len(sig["channels"]), "psd ch", len(psd["channels"]), "features rows", feat["n_rows"])
    req("DELETE", f"/sessions/{sid}")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())