import pytest

from eeg_core.validation import (
    ValidationError,
    validate_bandpass,
    validate_baseline_window,
    validate_epoch_window,
    validate_filter_order,
    validate_ica_n_components,
    validate_notch,
    validate_resample,
    validate_sliding_window,
    validate_start_end_labels,
)


def test_v01_bandpass():
    with pytest.raises(ValidationError) as exc:
        validate_bandpass(40, 10, 250.0)
    assert exc.value.field == "high_pass"
    with pytest.raises(ValidationError):
        validate_bandpass(1, 200, 250.0)


def test_v02_notch():
    with pytest.raises(ValidationError) as exc:
        validate_notch(200, None, 250.0)
    assert exc.value.field == "frequency"


def test_v03_resample():
    with pytest.raises(ValidationError) as exc:
        validate_resample(300, 40, 250.0)
    assert exc.value.field == "target_sfreq"
    with pytest.raises(ValidationError):
        validate_resample(80, 40, 250.0)


def test_v04_epoch():
    with pytest.raises(ValidationError):
        validate_epoch_window(0.5, 0.1, 250.0)
    with pytest.raises(ValidationError):
        validate_epoch_window(0, 0.001, 250.0)


def test_v05_baseline():
    with pytest.raises(ValidationError):
        validate_baseline_window(-0.5, 0, -0.2, 0.8)


def test_v06_labels():
    with pytest.raises(ValidationError) as exc:
        validate_start_end_labels("A", "B", {"C"})
    assert exc.value.field == "start_label"


def test_v07_sliding():
    with pytest.raises(ValidationError):
        validate_sliding_window(0.1, 0.0)
    with pytest.raises(ValidationError):
        validate_sliding_window(1.0, 1.0)


def test_v08_ica():
    with pytest.raises(ValidationError) as exc:
        validate_ica_n_components(10, 10)
    assert exc.value.field == "n_components"


def test_filter_order():
    with pytest.raises(ValidationError):
        validate_filter_order(11)