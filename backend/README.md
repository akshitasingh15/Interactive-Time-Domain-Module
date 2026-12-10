# EEG preprocessing API

FastAPI service and the `eeg_core` package used by the [EEG Preprocessing Explorer](../README.md).

## Setup

Windows (PowerShell), from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

API: [http://127.0.0.1:8000](http://127.0.0.1:8000)  
Docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

CORS allows `http://localhost:5173` and `http://127.0.0.1:5173`.

## Tests

```bash
pytest -q
```

`pytest.ini` points collection at `tests/` and registers the `slow` mark.

## Notes

- `POST /api/sessions/preloaded` with `{"dataset_id": "eegbci_s01_r04"}` downloads PhysioNet EEG Motor Movement/Imagery (subject 1, run 4) on first use, then loads it through the same path as an upload. The other dataset ids (`rest`, `noisy`, `mi`, `sleep`) are synthetic and stay local.
- `GET /api/sessions/{id}/signal` decimates with a per-block min/max envelope when a request would exceed `max_points` (default 5000).
- ICA labelling uses `mne-icalabel` with the ONNX Runtime backend. Topographies are channel positions plus mixing weights, not a PNG.
- `POST /api/sessions/{id}/reset` clears every snapshot. The original recording is left as it was loaded.
