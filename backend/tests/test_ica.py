import numpy as np
import mne

from eeg_core.ica import fit_ica


def test_ica_fit_16_channels():
    rng = np.random.default_rng(7)
    sfreq = 250.0
    n = int(sfreq * 60)
    data = rng.standard_normal((16, n)) * 1e-5
    info = mne.create_info([f"EEG{i:03d}" for i in range(1, 17)], sfreq, "eeg")
    raw = mne.io.RawArray(data, info, verbose=False)
    ica, meta = fit_ica(raw, n_components=12)
    assert ica.n_components_ == 12
    assert meta["random_state"] == 97