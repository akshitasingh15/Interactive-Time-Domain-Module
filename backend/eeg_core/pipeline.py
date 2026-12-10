"""Pipeline steps, snapshots, stale propagation."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

import mne
import numpy as np

from eeg_core.artifacts import threshold_repair
from eeg_core.epoch_data import EpochContainer, build_variable_epochs_from_segments, epoch_container_from_snap
from eeg_core.features import NORMALISE_WARNING
from eeg_core.filters import apply_bandpass, apply_detrend, apply_notch
from eeg_core.montage import apply_standard_montage
from eeg_core.validation import (
    ValidationError,
    validate_baseline_window,
    validate_epoch_window,
    validate_resample,
    validate_sliding_window,
    validate_start_end_labels,
)

PIPELINE_STEPS = [
    "channel_selection",
    "detrend",
    "notch",
    "bandpass",
    "rereference",
    "artifact_removal",
    "epoching",
    "baseline_correction",
    "resampling",
    "normalise",
]

RAW_STAGE = "raw"
EPOCH_LIKE_STEPS = {"epoching", "baseline_correction", "resampling", "normalise"}


@dataclass
class StageSnapshot:
    name: str
    parameters: dict[str, Any]
    status: str
    sfreq: float
    n_channels: int
    epoch_count: int
    created_at: str
    raw: Optional[mne.io.BaseRaw] = None
    epochs: Optional[mne.Epochs] = None
    epoch_data: Optional[EpochContainer] = None
    extra: dict[str, Any] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PipelineState:
    def __init__(self, raw: mne.io.BaseRaw):
        self.raw_original = raw.copy()
        apply_standard_montage(self.raw_original)
        self.snapshots: dict[str, StageSnapshot] = {}
        self.log: list[dict[str, Any]] = []
        self.ica_object = None
        self.ica_meta: dict[str, Any] = {}
        self.last_low_pass: Optional[float] = None
        self.ica_excluded: list[int] = []

    def reset(self) -> None:
        self.snapshots.clear()
        self.ica_object = None
        self.ica_meta = {}
        self.last_low_pass = None
        self.ica_excluded = []

    def _input_for(self, step: str) -> mne.io.BaseRaw:
        """Latest done snapshot strictly upstream of `step`, else original raw."""
        idx = PIPELINE_STEPS.index(step)
        for s in reversed(PIPELINE_STEPS[:idx]):
            snap = self.snapshots.get(s)
            if snap and snap.status == "done" and snap.raw is not None:
                return snap.raw.copy()
        return self.raw_original.copy()

    def _epochs_upstream(self, step: str) -> Optional[EpochContainer]:
        idx = PIPELINE_STEPS.index(step)
        for s in reversed(PIPELINE_STEPS[:idx]):
            snap = self.snapshots.get(s)
            if snap and snap.status == "done":
                ec = epoch_container_from_snap(snap)
                if ec is not None:
                    return ec
        return None

    def get_active_raw(self) -> mne.io.BaseRaw:
        for step in reversed(PIPELINE_STEPS):
            snap = self.snapshots.get(step)
            if snap and snap.status == "done" and snap.raw is not None:
                return snap.raw.copy()
        return self.raw_original.copy()

    def raw_for_ica(self) -> mne.io.BaseRaw:
        return self._input_for("artifact_removal")

    def get_stage_data(self, stage: str) -> tuple[mne.io.BaseRaw, Optional[EpochContainer]]:
        if stage == RAW_STAGE:
            return self.raw_original.copy(), None
        snap = self.snapshots.get(stage)
        if snap is None or snap.status != "done":
            raise ValidationError(
                "STAGE",
                f"Stage '{stage}' is not available. Apply that step first or choose another stage.",
                "stage",
            )
        ec = epoch_container_from_snap(snap)
        raw = snap.raw.copy() if snap.raw is not None else self.raw_original.copy()
        if ec is not None:
            info = mne.create_info(ec.ch_names, ec.sfreq, "eeg")
            if ec.mne_epochs is not None:
                raw = ec.mne_epochs.copy().pick(ec.ch_names)
            else:
                raw = mne.io.RawArray(np.zeros((len(ec.ch_names), 1)), info, verbose=False)
                raw.info["sfreq"] = ec.sfreq
        return raw, ec

    def mark_downstream_stale(self, step: str) -> None:
        try:
            idx = PIPELINE_STEPS.index(step)
        except ValueError:
            return
        for s in PIPELINE_STEPS[idx + 1 :]:
            if s in self.snapshots:
                self.snapshots[s].status = "stale"

    def _store(self, step: str, raw: mne.io.BaseRaw, params: dict, extra: Optional[dict] = None) -> StageSnapshot:
        snap = StageSnapshot(
            name=step,
            parameters=copy.deepcopy(params),
            status="done",
            sfreq=float(raw.info["sfreq"]),
            n_channels=len(raw.ch_names),
            epoch_count=0,
            created_at=_now(),
            raw=raw,
            extra=extra or {},
        )
        self.snapshots[step] = snap
        self.mark_downstream_stale(step)
        entry = {"step": step, "parameters": params, "timestamp": _now(), **(extra or {})}
        if step == "artifact_removal" and extra and "ica_exclude" in extra:
            self.ica_excluded = list(extra["ica_exclude"])
            entry["ica_exclude"] = self.ica_excluded
        self.log.append(entry)
        return snap

    def _store_epochs(
        self,
        step: str,
        ec: EpochContainer,
        raw_ref: mne.io.BaseRaw,
        params: dict,
        extra: Optional[dict] = None,
    ) -> StageSnapshot:
        snap = StageSnapshot(
            name=step,
            parameters=copy.deepcopy(params),
            status="done",
            sfreq=float(ec.sfreq),
            n_channels=len(ec.ch_names),
            epoch_count=len(ec),
            created_at=_now(),
            raw=raw_ref,
            epochs=ec.mne_epochs,
            epoch_data=ec,
            extra={**(extra or {}), **ec.extra},
        )
        self.snapshots[step] = snap
        self.mark_downstream_stale(step)
        self.log.append({"step": step, "parameters": params, "timestamp": _now(), **(extra or {}), **ec.extra})
        return snap

    def apply_channel_selection(self, params: dict) -> StageSnapshot:
        raw = self._input_for("channel_selection")
        include = params.get("include")
        exclude = params.get("exclude") or []
        if include:
            raw.pick(include)
        else:
            from eeg_core.io import detect_non_eeg_channels

            if params.get("exclude_non_eeg", True):
                bad = detect_non_eeg_channels(raw.ch_names)
                exclude = list(set(exclude) | set(bad))
            if exclude:
                raw.drop_channels([c for c in exclude if c in raw.ch_names])
        if len(raw.ch_names) == 0:
            raise ValidationError("VA-04", "No channels left after selection", "include")
        apply_standard_montage(raw)
        return self._store("channel_selection", raw, params)

    def apply_detrend(self, params: dict) -> StageSnapshot:
        raw = self._input_for("detrend")
        data = apply_detrend(raw.get_data(), params.get("method", "none"))
        raw_new = raw.copy()
        raw_new._data = data
        return self._store("detrend", raw_new, params)

    def apply_notch(self, params: dict) -> StageSnapshot:
        raw = self._input_for("notch")
        data = apply_notch(raw.get_data(), raw.info["sfreq"], float(params.get("frequency", 50)), params.get("harmonics"))
        raw_new = raw.copy()
        raw_new._data = data
        return self._store("notch", raw_new, params)

    def apply_bandpass(self, params: dict) -> StageSnapshot:
        raw = self._input_for("bandpass")
        hp, lp = params.get("high_pass"), params.get("low_pass")
        if hp is not None:
            hp = float(hp)
        if lp is not None:
            lp = float(lp)
            self.last_low_pass = lp
        data = apply_bandpass(
            raw.get_data(),
            raw.info["sfreq"],
            hp,
            lp,
            filter_type=params.get("filter_type", "fir"),
            order=int(params.get("order", 4)),
            rp=float(params.get("rp", 0.5)),
            rs=float(params.get("rs", 40)),
            fir_window=params.get("fir_window", "hamming"),
        )
        raw_new = raw.copy()
        raw_new._data = data
        return self._store("bandpass", raw_new, params)

    def apply_rereference(self, params: dict) -> StageSnapshot:
        raw = self._input_for("rereference")
        raw_new = raw.copy()
        method = params.get("method", "original")
        if method == "average":
            n_eeg = len(mne.pick_types(raw_new.info, eeg=True, exclude=[]))
            if n_eeg < 2:
                return self._store(
                    "rereference",
                    raw.copy(),
                    params,
                    {
                        "warning": (
                            "This recording has only one channel, so there is nothing to average. "
                            "The signal passes through unchanged."
                        )
                    },
                )
            raw_new.set_eeg_reference("average", verbose=False)
        elif method == "linked_mastoids":
            for pair in (["M1", "M2"], ["A1", "A2"], ["TP9", "TP10"]):
                if all(c in raw_new.ch_names for c in pair):
                    raw_new.set_eeg_reference(pair, verbose=False)
                    break
            else:
                raise ValidationError("RF-01", "Linked mastoid channels not found", "method")
        elif method == "custom":
            refs = params.get("channels", [])
            if not refs:
                raise ValidationError("RF-01", "Custom reference requires channels", "channels")
            raw_new.set_eeg_reference(refs, verbose=False)
        elif method != "original":
            raise ValidationError("INVALID", f"Unknown reference: {method}", "method")
        return self._store("rereference", raw_new, params)

    def apply_artifact_removal(self, params: dict) -> StageSnapshot:
        raw = self._input_for("artifact_removal")
        extra: dict[str, Any] = {"ordering": []}
        method = params.get("method", "none")
        if method == "none":
            return self._store("artifact_removal", raw.copy(), params, extra)

        margin_ms = float(params.get("margin_ms", 50.0))

        if method == "both":
            if self.ica_object is None:
                raise ValidationError("AR", "ICA must be fitted before 'both'", "method")
            raw_work = raw.copy()
            exclude = params.get("exclude", [])
            self.ica_object.exclude = exclude
            self.ica_object.apply(raw_work, verbose=False)
            extra["ordering"].append("ica")
            data, tlog = threshold_repair(raw_work.get_data(), raw_work.info["sfreq"], float(params.get("threshold_uv", 100)), margin_ms)
            raw_work._data = data
            extra["threshold"] = tlog
            extra["ordering"].append("threshold")
            extra["ica_exclude"] = exclude
            return self._store("artifact_removal", raw_work, params, extra)

        if method == "threshold":
            data, tlog = threshold_repair(raw.get_data(), raw.info["sfreq"], float(params.get("threshold_uv", 100)), margin_ms)
            raw_new = raw.copy()
            raw_new._data = data
            extra["threshold"] = tlog
            extra["ordering"].append("threshold")
            return self._store("artifact_removal", raw_new, params, extra)

        if method == "ica":
            if self.ica_object is None:
                raise ValidationError("AR", "Run ICA fit first", "method")
            excl = params.get("exclude", [])
            raw_new = raw.copy()
            self.ica_object.exclude = excl
            self.ica_object.apply(raw_new, verbose=False)
            extra["ica_exclude"] = excl
            extra["ordering"].append("ica")
            return self._store("artifact_removal", raw_new, params, extra)

        raise ValidationError("INVALID", f"Unknown artifact method: {method}", "method")

    def apply_epoching(self, params: dict) -> StageSnapshot:
        raw = self._input_for("epoching")
        sfreq = raw.info["sfreq"]
        mode = params.get("mode", "continuous")
        raw_ref = raw.copy()

        if mode == "sliding":
            length_s = float(params.get("length_s", 2.0))
            overlap = float(params.get("overlap", 0.0))
            validate_sliding_window(length_s, overlap)
            step = length_s * (1 - overlap)
            events, t, eid = [], 0.0, 0
            duration = raw.n_times / sfreq
            while t + length_s <= duration + 1e-9:
                events.append([int(t * sfreq), 0, eid])
                eid += 1
                t += step
            if not events:
                raise ValidationError("EP", "No epochs fit", "length_s")
            epochs = mne.Epochs(
                raw,
                np.array(events),
                event_id={"window": 0},
                tmin=0,
                tmax=length_s - 1.0 / sfreq,
                baseline=None,
                preload=True,
                verbose=False,
            )
            ec = EpochContainer(float(sfreq), list(epochs.ch_names), epochs.info, True, mne_epochs=epochs)
            ec.extra = {"equal_length": True, "epoch_count": len(epochs)}
            return self._store_epochs("epoching", ec, raw_ref, params, ec.extra)

        if mode == "event_locked":
            labels = params.get("labels") or []
            tmin, tmax = float(params.get("tmin", -0.2)), float(params.get("tmax", 0.8))
            validate_epoch_window(tmin, tmax, sfreq)
            if not labels:
                raise ValidationError("EP", "Select labels", "labels")
            event_id = {lbl: i + 1 for i, lbl in enumerate(labels)}
            events, _ = mne.events_from_annotations(raw, event_id=event_id, verbose=False)
            if len(events) == 0:
                raise ValidationError("EP", "No matching events", "labels")
            epochs = mne.Epochs(raw, events, event_id=event_id, tmin=tmin, tmax=tmax, baseline=None, preload=True, verbose=False)
            ec = EpochContainer(float(sfreq), list(epochs.ch_names), epochs.info, True, mne_epochs=epochs)
            ec.extra = {"equal_length": True, "epoch_tmin": tmin, "epoch_tmax": tmax}
            return self._store_epochs("epoching", ec, raw_ref, params, ec.extra)

        if mode == "start_end":
            start_label = params.get("start_label", "")
            end_label = params.get("end_label", "")
            validate_start_end_labels(start_label, end_label, set(str(d) for d in raw.annotations.description))
            onsets, descs = list(raw.annotations.onset), list(raw.annotations.description)
            triples: list[tuple[float, float, str]] = []
            i = 0
            while i < len(descs):
                if str(descs[i]) == start_label:
                    t0 = onsets[i]
                    j = i + 1
                    while j < len(descs):
                        if str(descs[j]) == end_label:
                            triples.append((t0, onsets[j], start_label))
                            break
                        j += 1
                i += 1
            if not triples:
                raise ValidationError("EP", "No segments", "start_label")
            ec = build_variable_epochs_from_segments(raw, triples)
            durs = [t1 - t0 for t0, t1, _ in triples]
            extra = {
                "equal_length": False,
                "variable_length": True,
                "min_duration_s": float(min(durs)),
                "max_duration_s": float(max(durs)),
            }
            ec.extra = extra
            return self._store_epochs("epoching", ec, raw_ref, params, extra)

        return self._store("epoching", raw.copy(), {**params, "skipped": True})

    def apply_baseline_correction(self, params: dict) -> StageSnapshot:
        ec = self._epochs_upstream("baseline_correction")
        if ec is None:
            raise ValidationError("BC", "Requires epoching", "baseline_correction")
        if not ec.equal_length:
            raise ValidationError("BC", "Only equal-length event-locked epochs", "mode")
        tmin = ec.extra.get("epoch_tmin", ec.mne_epochs.tmin)
        tmax = ec.extra.get("epoch_tmax", ec.mne_epochs.tmax)
        b0, b1 = float(params.get("start", tmin)), float(params.get("end", 0.0))
        validate_baseline_window(b0, b1, tmin, tmax)
        new_ec = ec.apply_baseline(b0, b1)
        raw_ref = self.snapshots.get("epoching").raw if self.snapshots.get("epoching") else self._input_for("baseline_correction")
        return self._store_epochs("baseline_correction", new_ec, raw_ref.copy(), params)

    def apply_resampling(self, params: dict) -> StageSnapshot:
        target = float(params["target_sfreq"])
        ec = self._epochs_upstream("resampling")
        if ec is not None:
            validate_resample(target, self.last_low_pass, ec.sfreq)
            new_ec = ec.resample(target)
            raw_ref = self.snapshots.get("epoching").raw if self.snapshots.get("epoching") else self._input_for("resampling")
            return self._store_epochs("resampling", new_ec, raw_ref.copy(), params)

        raw = self._input_for("resampling")
        validate_resample(target, self.last_low_pass, raw.info["sfreq"])
        return self._store("resampling", raw.copy().resample(target, npad="auto", verbose=False), params)

    def apply_normalise(self, params: dict) -> StageSnapshot:
        method = params.get("method", "none")
        extra: dict[str, Any] = {}
        if method != "none":
            extra["warning"] = NORMALISE_WARNING

        ec = self._epochs_upstream("normalise")
        if ec is not None:
            new_ec = ec.normalise(method)
            raw_ref = self.snapshots.get("epoching").raw if self.snapshots.get("epoching") else self._input_for("normalise")
            snap = self._store_epochs("normalise", new_ec, raw_ref.copy(), params, extra)
            snap.extra.update(extra)
            return snap

        raw = self._input_for("normalise")
        from eeg_core.features import apply_normalise

        data = apply_normalise(raw.get_data(), method)
        raw_new = raw.copy()
        raw_new._data = data
        return self._store("normalise", raw_new, params, extra)

    def is_average_referenced(self) -> bool:
        ref = self.snapshots.get("rereference")
        if ref and ref.status == "done":
            if ref.parameters.get("method") in ("average", "linked_mastoids"):
                return True
        try:
            raw = self.raw_for_ica()
            return bool(raw.info.get("custom_ref_applied", False))
        except Exception:
            return False

    def steps_status(self) -> list[dict]:
        last_done = max(
            (i for i, s in enumerate(PIPELINE_STEPS) if self.snapshots.get(s) and self.snapshots[s].status == "done"),
            default=-1,
        )
        out = []
        for i, step in enumerate(PIPELINE_STEPS):
            snap = self.snapshots.get(step)
            if snap is None:
                status = "skipped" if i < last_done else "not_run"
                out.append({"step": step, "status": status, "snapshot": None})
            else:
                out.append(
                    {
                        "step": step,
                        "status": snap.status,
                        "snapshot": {
                            "name": snap.name,
                            "parameters": snap.parameters,
                            "sfreq": snap.sfreq,
                            "n_channels": snap.n_channels,
                            "epoch_count": snap.epoch_count,
                            "created_at": snap.created_at,
                            "extra": snap.extra,
                        },
                    }
                )
        return out

    def pipeline_log_export(self) -> dict:
        import fastapi
        import mne
        import mne_icalabel
        import numpy
        import scipy

        return {
            "steps": self.log,
            "ica_random_seed": __import__("eeg_core.ica", fromlist=["ICA_RANDOM_STATE"]).ICA_RANDOM_STATE,
            "ica_excluded_components": list(self.ica_excluded),
            "library_versions": {
                "mne": mne.__version__,
                "mne_icalabel": mne_icalabel.__version__,
                "numpy": numpy.__version__,
                "scipy": scipy.__version__,
                "fastapi": fastapi.__version__,
            },
        }