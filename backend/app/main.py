"""FastAPI application — all routes under /api."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Optional

import mne
import numpy as np
import pandas as pd
from fastapi import APIRouter, FastAPI, File, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.errors import error_body, generic_exception_handler, json_safe, value_error_handler
from app.jobs import job_manager
from app.session import session_store
from eeg_core.epoch_data import EpochContainer
from eeg_core.features import NORMALISE_WARNING, build_feature_aggregates, compute_features_on_signal
from eeg_core.filters import filter_frequency_response
from eeg_core.ica import apply_ica_exclusion, check_ica_preconditions, component_payload, fit_ica
from eeg_core.epoch_align import epoch_sample_range
from eeg_core.inspect import compute_psd_welch, decimate_signal, flag_bad_channels, get_events_table
from eeg_core.io import PRELOADED_DATASETS, load_file, load_preloaded_eegbci, raw_metadata
from eeg_core.synthetic import load_synthetic_raw
from eeg_core.pipeline import RAW_STAGE, PipelineState
from eeg_core.validation import ValidationError

app = FastAPI(title="EEG Preprocessing API", version="1.0.0")
api = APIRouter(prefix="/api")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(ValueError, value_error_handler)
app.add_exception_handler(
    ValidationError,
    lambda req, exc: JSONResponse(status_code=400, content=error_body(exc.code, exc.message, exc.field)),
)
app.add_exception_handler(Exception, generic_exception_handler)

STEP_METHODS = {
    "channel_selection": "apply_channel_selection",
    "detrend": "apply_detrend",
    "notch": "apply_notch",
    "bandpass": "apply_bandpass",
    "rereference": "apply_rereference",
    "artifact_removal": "apply_artifact_removal",
    "epoching": "apply_epoching",
    "baseline_correction": "apply_baseline_correction",
    "resampling": "apply_resampling",
    "normalise": "apply_normalise",
}


def _require_session(session_id: str):
    sess = session_store.get(session_id)
    if not sess:
        raise ValueError("Session not found or expired")
    return sess


def _resolve_stage(sess, stage: str) -> tuple[mne.io.BaseRaw, Optional[EpochContainer]]:
    if stage == RAW_STAGE:
        return sess.pipeline.raw_original.copy(), None
    return sess.pipeline.get_stage_data(stage)


@api.get("/datasets")
def list_datasets():
    return {"datasets": PRELOADED_DATASETS}


@api.post("/sessions")
async def create_session_from_upload(file: UploadFile = File(...)):
    suffix = Path(file.filename or "data.edf").suffix
    sess_dir = session_store.base_dir / "_upload_buffer"
    sess_dir.mkdir(parents=True, exist_ok=True)
    import uuid

    buf_path = sess_dir / f"{uuid.uuid4()}{suffix}"
    content = await file.read()
    buf_path.write_bytes(content)
    if suffix.lower() == ".csv":
        placeholder = mne.io.RawArray(np.zeros((1, 100)), mne.create_info(["Ch1"], 100.0, "eeg"), verbose=False)
        meta = {"filename": file.filename or "data.csv", "format": "csv", "csv_form_required": True}
        sess = session_store.create_session(placeholder, meta, "upload", buf_path)
        sess.csv_pending = True
        return {"session_id": sess.session_id, "metadata": meta, "csv_form_required": True}
    raw = load_file(buf_path)
    meta = raw_metadata(raw, file.filename or "")
    sess = session_store.create_session(raw, meta, "upload", buf_path)
    bad = flag_bad_channels(raw, [c for c in raw.ch_names if c not in meta.get("non_eeg_channels", [])])
    return {"session_id": sess.session_id, "metadata": meta, "bad_channels": bad}


@api.post("/sessions/preloaded")
def create_preloaded(body: dict[str, Any]):
    ds_id = body.get("dataset_id", "eegbci_s01_r04")
    ds = next((d for d in PRELOADED_DATASETS if d["id"] == ds_id), None)
    if not ds:
        raise ValueError(f"Unknown dataset_id: {ds_id}")
    if ds.get("synthetic"):
        raw = load_synthetic_raw(ds["id"])
        meta = raw_metadata(raw, ds.get("short") or ds["name"])
        sess = session_store.create_session(raw, meta, "preloaded")
        bad = flag_bad_channels(raw, [c for c in raw.ch_names if c not in meta.get("non_eeg_channels", [])])
        return {"session_id": sess.session_id, "metadata": meta, "bad_channels": bad}

    cache = session_store.base_dir / "eegbci_cache"
    try:
        raw = load_preloaded_eegbci(ds["subject"], ds["run"], cache)
    except IOError as exc:
        return JSONResponse(status_code=503, content=error_body("DOWNLOAD_FAILED", str(exc)))
    meta = raw_metadata(raw, f"{ds['name']} S{ds['subject']} R{ds['run']}")
    sess = session_store.create_session(raw, meta, "preloaded")
    bad = flag_bad_channels(raw, [c for c in raw.ch_names if c not in meta.get("non_eeg_channels", [])])
    return {"session_id": sess.session_id, "metadata": meta, "bad_channels": bad}


@api.post("/sessions/{session_id}/csv-metadata")
def submit_csv_metadata(session_id: str, body: dict[str, Any]):
    sess = _require_session(session_id)
    if sess.uploaded_path is None:
        raise ValueError("No uploaded CSV for this session")
    raw = load_file(sess.uploaded_path, csv_settings=body)
    sess.pipeline = PipelineState(raw)
    meta = raw_metadata(raw, sess.metadata.get("filename", ""))
    sess.metadata = meta
    sess.csv_pending = False
    return {"metadata": meta}


@api.get("/sessions/{session_id}/info")
def session_info(session_id: str):
    sess = _require_session(session_id)
    meta = dict(sess.metadata)
    meta["bad_channels"] = flag_bad_channels(sess.pipeline.raw_original, sess.pipeline.raw_original.ch_names)
    return meta


@api.get("/sessions/{session_id}/events")
def session_events(session_id: str):
    sess = _require_session(session_id)
    data = get_events_table(sess.pipeline.raw_original)
    if isinstance(data, list):
        return {"events": data, "summary": [], "count": 0, "message": "No events found" if not data else None}
    if data["count"] == 0:
        data["message"] = "No events found in this recording"
    return data


@api.get("/sessions/{session_id}/signal")
def get_signal(
    session_id: str,
    stage: str = RAW_STAGE,
    channels: str = "",
    start: float = 0.0,
    duration: float = 10.0,
    max_points: int = 5000,
    epoch_index: int = 0,
    average_epochs: bool = Query(False),
    match_epoch_from: str = "",
):
    sess = _require_session(session_id)
    raw, ec = _resolve_stage(sess, stage)
    ch_list = [c.strip() for c in channels.split(",") if c.strip()] if channels else list(ec.ch_names if ec else raw.ch_names[:8])
    epoch_meta: dict[str, Any] = {"epoched": ec is not None}
    if ec is not None:
        picks = [ec.ch_names.index(c) for c in ch_list if c in ec.ch_names]
        ch_out = [ec.ch_names[p] for p in picks]
        sfreq = ec.sfreq
        epoch_meta["equal_length"] = ec.equal_length
        epoch_meta["epoch_count"] = len(ec)
        epoch_meta["epochs"] = [
            {"index": i, "label": ec.get_epoch_label(i)} for i in range(min(len(ec), 200))
        ]
        if average_epochs and ec.equal_length and len(ec) > 0:
            stacks = np.stack([ec.get_epoch_array(i)[picks, :] for i in range(len(ec))], axis=0)
            data = np.mean(stacks, axis=0)
            times = ec.get_epoch_times(0)
            epoch_meta["averaged"] = True
            epoch_meta["epoch_index"] = None
        else:
            ei = min(max(0, epoch_index), len(ec) - 1)
            data = ec.get_epoch_array(ei)[picks, :]
            times = ec.get_epoch_times(ei)
            epoch_meta["averaged"] = False
            epoch_meta["epoch_index"] = ei
            epoch_meta["epoch_label"] = ec.get_epoch_label(ei)
    else:
        picks = [raw.ch_names.index(c) for c in ch_list if c in raw.ch_names]
        sfreq = raw.info["sfreq"]
        ch_out = [raw.ch_names[p] for p in picks]
        if match_epoch_from:
            _, ec_ref = _resolve_stage(sess, match_epoch_from)
            if ec_ref is not None and len(ec_ref) > 0:
                epoch_meta["matched_epoch_from"] = match_epoch_from
                if average_epochs and ec_ref.equal_length:
                    stacks = []
                    for ei in range(len(ec_ref)):
                        s0, s1, times = epoch_sample_range(ec_ref, ei)
                        s0, s1 = max(0, s0), min(raw.n_times, s1)
                        if s1 <= s0:
                            continue
                        d, _ = raw.get_data(picks=picks, start=s0, stop=s1, return_times=True)
                        stacks.append(d)
                    data = np.mean(np.stack(stacks, axis=0), axis=0) if stacks else np.zeros((len(picks), 1))
                    times = epoch_sample_range(ec_ref, 0)[2]
                    epoch_meta["averaged"] = True
                else:
                    s0, s1, times = epoch_sample_range(ec_ref, epoch_index)
                    s0, s1 = max(0, s0), min(raw.n_times, s1)
                    data, _ = raw.get_data(picks=picks, start=s0, stop=s1, return_times=True)
                    epoch_meta["averaged"] = False
                    epoch_meta["epoch_index"] = epoch_index
            else:
                i0 = max(0, int(start * sfreq))
                i1 = min(raw.n_times, int((start + duration) * sfreq))
                data, times = raw.get_data(picks=picks, start=i0, stop=i1, return_times=True)
        else:
            i0 = max(0, int(start * sfreq))
            i1 = min(raw.n_times, int((start + duration) * sfreq))
            data, times = raw.get_data(picks=picks, start=i0, stop=i1, return_times=True)
    data_uv = data * 1e6
    data_d, times_d = decimate_signal(data_uv, times, max_points)
    return {
        "stage": stage,
        "channels": ch_out,
        "times_s": times_d.tolist(),
        "data_uv": data_d.tolist(),
        "decimation": "min-max blocks" if data_d.shape[1] < data_uv.shape[1] else "none",
        "sfreq": sfreq,
        "epoch_index": epoch_meta.get("epoch_index"),
        "epoch_meta": epoch_meta,
    }


@api.get("/sessions/{session_id}/psd")
def get_psd(session_id: str, stage: str = RAW_STAGE, channels: str = ""):
    sess = _require_session(session_id)
    raw, ec = _resolve_stage(sess, stage)
    if ec is not None:
        ch_list = [c.strip() for c in channels.split(",") if c.strip()] if channels else ec.ch_names
        stacks = []
        for ei in range(len(ec)):
            arr = ec.get_epoch_array(ei)
            idx = [ec.ch_names.index(c) for c in ch_list if c in ec.ch_names]
            stacks.append(arr[idx, :])
        data = np.concatenate(stacks, axis=1)
        sfreq = ec.sfreq
        ch_out = [c for c in ch_list if c in ec.ch_names]
    else:
        ch_list = [c.strip() for c in channels.split(",") if c.strip()] if channels else raw.ch_names[:8]
        picks = [raw.ch_names.index(c) for c in ch_list if c in raw.ch_names]
        data, _ = raw.get_data(picks=picks, return_times=True)
        sfreq = raw.info["sfreq"]
        ch_out = [raw.ch_names[p] for p in picks]
    freqs, psd = compute_psd_welch(data, sfreq)
    return {
        "stage": stage,
        "channels": ch_out,
        "freqs": freqs.tolist(),
        "psd_uv2_hz": (psd * 1e12).tolist(),
    }


@api.get("/sessions/{session_id}/filter-response")
def get_filter_response(
    session_id: str,
    type: str = "butterworth",
    low: Optional[float] = None,
    high: Optional[float] = None,
    order: int = 4,
    rp: float = 0.5,
    rs: float = 40.0,
    window: str = "hamming",
):
    sess = _require_session(session_id)
    sfreq = float(sess.metadata["sfreq"])
    return filter_frequency_response(sfreq, high_pass=high, low_pass=low, filter_type=type, order=order, rp=rp, rs=rs, fir_window=window)


@api.get("/sessions/{session_id}/steps")
def get_steps(session_id: str):
    return {"steps": _require_session(session_id).pipeline.steps_status()}


@api.post("/sessions/{session_id}/steps/{step}")
def apply_step(session_id: str, step: str, body: dict[str, Any]):
    sess = _require_session(session_id)
    if step not in STEP_METHODS:
        raise ValidationError("INVALID", f"Unknown step: {step}", "step")
    if step == "artifact_removal" and body.get("method") == "both" and sess.pipeline.ica_object is None:
        raise ValidationError("AR", "ICA must be fitted before 'both'", "method")
    handler = getattr(sess.pipeline, STEP_METHODS[step])(body)
    sess.feature_cache = None
    return {
        "step": step,
        "status": handler.status,
        "snapshot": {
            "name": handler.name,
            "parameters": handler.parameters,
            "sfreq": handler.sfreq,
            "n_channels": handler.n_channels,
            "epoch_count": handler.epoch_count,
            "created_at": handler.created_at,
            "extra": handler.extra,
        },
        "warning": handler.extra.get("warning"),
    }


@api.post("/sessions/{session_id}/reset")
def reset_pipeline(session_id: str):
    sess = _require_session(session_id)
    sess.pipeline.reset()
    sess.feature_cache = None
    return {"status": "reset"}


@api.post("/sessions/{session_id}/ica/fit")
def ica_fit(session_id: str, body: dict[str, Any]):
    sess = _require_session(session_id)
    raw = sess.pipeline.raw_for_ica()
    pre = check_ica_preconditions(len(raw.ch_names), raw.n_times / raw.info["sfreq"])
    if pre["blocked"]:
        raise ValidationError("AR-02", pre["warnings"][0], "n_channels")
    job_id = job_manager.create(session_id, "ica_fit")

    def run():
        ica, meta = fit_ica(
            raw,
            method=body.get("method", "infomax"),
            n_components=body.get("n_components"),
            progress_callback=lambda p, msg: job_manager.update(job_id, progress=p, message=msg),
        )
        sess.pipeline.ica_object = ica
        sess.pipeline.ica_meta = meta
        return meta

    job_manager.run_in_thread(job_id, run)
    warns = list(pre["warnings"])
    if not sess.pipeline.is_average_referenced():
        warns.append("Data is not average-referenced; ICLabel accuracy may be reduced (RF-02)")
    return {"job_id": job_id, "warnings": warns}


@api.get("/sessions/{session_id}/ica/components")
def ica_components(session_id: str):
    sess = _require_session(session_id)
    if sess.pipeline.ica_object is None:
        raise ValueError("ICA has not been fitted yet")
    raw = sess.pipeline.raw_for_ica()
    return json_safe(component_payload(raw, sess.pipeline.ica_object))


@api.post("/sessions/{session_id}/ica/apply")
def ica_apply(session_id: str, body: dict[str, Any]):
    sess = _require_session(session_id)
    if sess.pipeline.ica_object is None:
        raise ValueError("ICA has not been fitted yet")
    exclude = body.get("exclude", [])
    raw = sess.pipeline.raw_for_ica()
    cleaned = apply_ica_exclusion(raw, sess.pipeline.ica_object, exclude)
    sess.pipeline._store("artifact_removal", cleaned, {"method": "ica", "exclude": exclude}, {"ica_exclude": exclude})
    return {"status": "done", "excluded": exclude}


@api.get("/jobs/{job_id}")
def job_status(job_id: str):
    job = job_manager.get(job_id)
    if not job:
        raise ValueError("Job not found")
    return {
        "job_id": job.job_id,
        "status": job.status,
        "progress": job.progress,
        "message": job.message,
        "error": job.error,
        "result": job.result,
    }


DEFAULT_FEATURES = [
    "mean",
    "std",
    "skewness",
    "kurtosis",
    "zero_crossings",
    "hjorth_activity",
    "rms",
    "peak_to_peak",
]


def _feature_rows_from_stage(sess, stage: str, channels: list, feature_names: list, **kw) -> list[dict]:
    if stage == RAW_STAGE:
        raw, ec = sess.pipeline.raw_original.copy(), None
    else:
        raw, ec = sess.pipeline.get_stage_data(stage)

    rows = []
    picks = [c for c in channels if (ec and c in ec.ch_names) or (not ec and c in raw.ch_names)]
    if ec is not None:
        for ei in range(len(ec)):
            label = ec.get_epoch_label(ei)
            for ch in picks:
                ci = ec.ch_names.index(ch)
                x = ec.get_epoch_array(ei)[ci]
                ft = compute_features_on_signal(x, ec.sfreq, feature_names, **kw)
                rows.append(
                    {
                        "epoch_id": ei,
                        "label": label,
                        "epoch_start_s": float(ec.segments[ei].start_s) if ec.segments else None,
                        "epoch_duration_s": float(len(x) / ec.sfreq),
                        "n_samples": int(len(x)),
                        "channel": ch,
                        **ft["values"],
                        "nan_flags": ft["nan_flags"],
                    }
                )
    else:
        active = raw
        if stage != RAW_STAGE:
            active, _ = sess.pipeline.get_stage_data(stage)
        for ch in picks:
            x = active.get_data(picks=[active.ch_names.index(ch)])[0]
            ft = compute_features_on_signal(x, active.info["sfreq"], feature_names, **kw)
            rows.append(
                {
                    "epoch_id": None,
                    "label": None,
                    "epoch_start_s": None,
                    "epoch_duration_s": float(active.n_times / active.info["sfreq"]),
                    "n_samples": int(active.n_times),
                    "channel": ch,
                    **ft["values"],
                    "nan_flags": ft["nan_flags"],
                }
            )
    return rows


@api.post("/sessions/{session_id}/features")
def compute_features(session_id: str, body: dict[str, Any]):
    sess = _require_session(session_id)
    stage = body.get("stage", RAW_STAGE)
    channels = body.get("channels") or sess.metadata["channel_names"]
    feature_names = body.get("features") or DEFAULT_FEATURES
    kw = dict(
        ddof=int(body.get("ddof", 1)),
        fractal_method=body.get("fractal_method", "higuchi"),
        kmax=int(body.get("kmax", 10)),
        zc_threshold=float(body.get("zc_threshold", 0.0)),
    )
    rows = _feature_rows_from_stage(sess, stage, channels, feature_names, **kw)
    aggregates = build_feature_aggregates(rows, feature_names)
    warnings = []
    norm = sess.pipeline.snapshots.get("normalise")
    if norm and norm.parameters.get("method", "none") != "none":
        warnings.append(NORMALISE_WARNING)
    payload = {
        "rows": rows,
        "features": feature_names,
        "aggregates": aggregates,
        "warnings": warnings,
        "n_rows": len(rows),
    }
    sess.feature_cache = payload
    return payload


@api.get("/sessions/{session_id}/features/export")
def export_features(session_id: str, format: str = "long", view: str = "all"):
    sess = _require_session(session_id)
    if not sess.feature_cache:
        raise ValueError("Compute features first")
    rows = sess.feature_cache["rows"]
    df = pd.DataFrame(rows)
    if format == "wide":
        feat_cols = [c for c in df.columns if c not in ("epoch_id", "label", "epoch_start_s", "epoch_duration_s", "n_samples", "channel", "nan_flags")]
        df = df.pivot_table(index=["epoch_id", "label", "channel"], values=feat_cols, aggfunc="first").reset_index()
    out = sess.temp_dir / "features_export.csv"
    df.to_csv(out, index=False)
    return FileResponse(out, media_type="text/csv", filename="features.csv")


@api.get("/sessions/{session_id}/export/{stage}")
def export_stage(session_id: str, stage: str, format: str = "fif"):
    sess = _require_session(session_id)
    _, ec = _resolve_stage(sess, stage)
    if format == "edf":
        if ec is not None:
            return JSONResponse(status_code=400, content=error_body("EXPORT", "EDF export is for continuous data only", "format"))
        raw, _ = _resolve_stage(sess, stage)
        out = sess.temp_dir / f"export_{stage}.edf"
        mne.export.export_raw(out, raw, fmt="edf", overwrite=True, verbose=False)
        return FileResponse(out, media_type="application/octet-stream", filename=f"{stage}.edf")
    if format == "fif":
        out = sess.temp_dir / f"export_{stage}.fif"
        if ec is not None and ec.mne_epochs is not None:
            ec.mne_epochs.save(out, overwrite=True)
        else:
            raw, _ = _resolve_stage(sess, stage)
            raw.save(out, overwrite=True)
        return FileResponse(out, media_type="application/octet-stream", filename=f"{stage}.fif")
    if format == "csv":
        out = sess.temp_dir / f"export_{stage}.csv"
        if ec is not None:
            if ec.mne_epochs is not None:
                arr = ec.mne_epochs.get_data()
                flat = arr.reshape(arr.shape[0] * arr.shape[1], arr.shape[2]).T
                ch = ec.ch_names
            else:
                flat = np.concatenate([s.data for s in ec.segments], axis=1).T
                ch = ec.ch_names
            pd.DataFrame(flat, columns=ch).to_csv(out, index=False)
        else:
            raw, _ = _resolve_stage(sess, stage)
            pd.DataFrame(raw.get_data().T, columns=raw.ch_names).to_csv(out, index=False)
        return FileResponse(out, media_type="text/csv", filename=f"{stage}.csv")
    raise ValueError(f"Unsupported export format: {format}")


@api.get("/sessions/{session_id}/log")
def pipeline_log(session_id: str, download: bool = False):
    sess = _require_session(session_id)
    data = sess.pipeline.pipeline_log_export()
    if download:
        out = sess.temp_dir / "pipeline_log.json"
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return FileResponse(out, media_type="application/json", filename="pipeline_log.json")
    return data


@api.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    job_manager.delete_for_session(session_id)
    if not session_store.delete(session_id):
        raise ValueError("Session not found")
    return {"deleted": True}


app.include_router(api)


@app.get("/health")
def health():
    return {"status": "ok"}