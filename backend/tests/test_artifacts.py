import numpy as np
import mne

from eeg_core.artifacts import threshold_repair
from eeg_core.pipeline import PipelineState


def test_threshold_repair():
    sfreq = 1000.0
    x = np.zeros(500)
    x[250] = 200e-6
    data = x.reshape(1, -1)
    out, log = threshold_repair(data, sfreq, threshold_uv=100, margin_ms=50)
    assert not np.array_equal(out[0, 200:301], x[200:301])
    assert log["total_segments"] >= 1
    assert log["margin_ms"] == 50


def test_both_ordering_ica_then_threshold():
    rng = np.random.default_rng(0)
    sfreq = 250.0
    data = rng.standard_normal((16, int(sfreq * 10))) * 1e-5
    info = mne.create_info([f"Ch{i}" for i in range(16)], sfreq, "eeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    ps = PipelineState(raw)
    from eeg_core.ica import fit_ica

    ica, _ = fit_ica(raw, n_components=8)
    ps.ica_object = ica
    snap = ps.apply_artifact_removal({"method": "both", "threshold_uv": 100})
    ordering = snap.extra.get("ordering", [])
    assert ordering.index("ica") < ordering.index("threshold")