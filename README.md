# EEG Preprocessing Explorer

An interactive web app for learning EEG preprocessing. You load a recording, walk through a fixed pipeline one step at a time, and then compute time-domain features per channel and per epoch. It was built for the BCI course project.

The interface is a React app. All signal processing runs in a local FastAPI service using MNE-Python and SciPy. Recordings stay on the machine that is running the API: each session lives in a temporary folder, expires after 60 minutes of inactivity, and can be wiped immediately with **Delete my data**.

The PhysioNet recording is the one exception that needs a network connection. The first time you open it, MNE downloads subject 1, run 4 of the EEG Motor Movement/Imagery dataset and caches the file. The four synthetic recordings are generated locally and do not need a download.

## Quick start

You need two terminals. [Python](https://www.python.org/) 3.11 or newer (3.13 is what this project was developed on) and [Node.js](https://nodejs.org/) 20.19 or newer.

**Terminal 1 — API**

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

macOS or Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API listens on [http://127.0.0.1:8000](http://127.0.0.1:8000). Interactive docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). A quick health check is `GET /health`.

**Terminal 2 — interface**

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The dev server proxies `/api` to port 8000, so the page and the API have to be running together.

If PowerShell blocks the virtualenv activate script, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that window and try again.

## Commands

| Command | Where | What it does |
| --- | --- | --- |
| `uvicorn app.main:app --reload` | `backend/` | API with auto-reload |
| `pytest -q` | `backend/` | Automated tests (62) |
| `npm run dev` | `frontend/` | Development server with hot reload |
| `npm run build` | `frontend/` | Type-check and production build into `frontend/dist/` |
| `npm run preview` | `frontend/` | Serve the production build locally |
| `npm run lint` | `frontend/` | oxlint |

`pytest` is the test suite to trust. `scripts/e2e_pipeline.py` and `scripts/verify_qa_flow.py` are optional smoke scripts. They expect the API to already be running, and the PhysioNet scripts also need the dataset download to succeed.

## How the app is organised

Three pages, in order:

1. **Data.** Pick a recording or upload one, then inspect metadata, events, the raw trace, and a Welch PSD.
2. **Preprocess.** Apply the pipeline. Each step has its own parameters, a status (not run, done, stale, or skipped), and a before/after view.
3. **Features.** Choose a stage, channels, and features. Results show up as a table, bar chart, heatmap, and per-label comparison.

Preprocess and Features stay disabled until a session exists. Changing an earlier step marks every later snapshot stale. **Reset** throws away every snapshot. The original recording is never overwritten.

Raw traces sent to the browser are decimated to at most 5,000 points per channel (min/max envelope), so long files stay responsive.

## Data

Five recordings are built in:

| Id | Recording | What it is for |
| --- | --- | --- |
| `rest` | Resting state, eyes open then closed | Alpha increase over occipital channels after 15 s, plus blinks, drift, and 50 Hz hum |
| `noisy` | Noisy recording | 60 Hz and its harmonic, muscle bursts, baseline wander, and an electrode pop |
| `mi` | Motor imagery | Mu and beta suppression over C3/CP3 during imagined right-hand movement |
| `sleep` | Single-channel sleep | Delta waves and short spindles on Cz. Average re-reference is a no-op here |
| `eegbci_s01_r04` | PhysioNet S001 R04 | 64-channel motor imagery, about 160 Hz and 124 s, with annotations |

You can also upload `.edf`, `.bdf`, `.fif`, `.set`, `.gdf`, or `.csv`. Files larger than 50 MB are rejected, and a recording shorter than 2 seconds or with no EEG channels is rejected. CSV files do not carry a sampling rate, so the app asks for it, along with orientation (channels × samples or the reverse), whether there is a header row, and units (µV or volts). Non-EEG channels (EOG, ECG, EMG, stim, trigger, and similar names) are detected and left out of processing unless you keep them.

Channel names that match the 10–20 system get a standard montage, which ICA topographies need.

## Pipeline

Each step is optional. The order is fixed:

| Step | What it does |
| --- | --- |
| 1. Channels | Drop non-EEG or unwanted electrodes. At least one channel has to remain. |
| 2. Detrend | Remove a per-channel mean or a linear drift. |
| 3. Notch | FIR notch at 50 Hz, 60 Hz, or a custom frequency, with optional harmonics. The frequency and its harmonics must sit below Nyquist. |
| 4. Band-pass | High-pass, low-pass, or both. FIR (zero-phase, Hamming by default) or IIR Butterworth, Chebyshev I, or Chebyshev II, applied forward and back with `sosfiltfilt`. Either cutoff may be left blank. The filter-response tab shows the effective magnitude in dB. |
| 5. Re-reference | Keep the original reference, common average (needs at least two EEG channels), linked mastoids or earlobes when those channels exist (`M1`/`M2`, `A1`/`A2`, or `TP9`/`TP10`), or a custom set of channels. |
| 6. Artifacts | Amplitude-threshold repair (with a margin around each crossing), ICA, or ICA followed by the threshold repair. |
| 7. Epoching | Sliding windows, event-locked epochs (`tmin`/`tmax` and chosen labels), or start-label to end-label segments. Start/end segments may have different lengths. |
| 8. Baseline | Subtract a baseline window. Only equal-length event-locked epochs can use this, and the window has to lie inside the epoch. |
| 9. Resampling | New sampling rate, with the anti-alias protection MNE applies. The target must be at least 2.5× the low-pass cutoff and below the current rate. |
| 10. Normalise | Per-channel z-score or min–max. Amplitude features (mean, standard deviation, RMS, Hjorth activity, peak-to-peak, area under the curve) stop meaning much after this, and the results page says so. |

On the artifact step, ICA can be extended Infomax or FastICA, with a fixed random seed (`97`). Fitting runs as a background job with a progress endpoint. ICLabel (ONNX runtime) labels each component as brain, muscle, eye, heart, line noise, channel noise, or other. Components whose strongest non-brain probability is above 0.8 are pre-selected; you can change the selection before applying. ICA is blocked below 8 channels and warned below 16. The component panel shows a topography (when a montage exists), the time course, the spectrum, and the class probabilities.

Every preprocessing step includes a short **Learn more** note: the problem, the fix, and what the result should look like. Plots support hover, drag-to-zoom, pan, double-click to reset, legend toggling, and PNG export. **Compare electrodes** stacks selected channels for the current stage.

## Features

Computed on any saved stage, for the channels you pick. On epoched data each value is per channel and per epoch, with mean and standard deviation across epochs and per label. On continuous data each value covers the whole channel.

| Feature | Definition used here |
| --- | --- |
| Mean | Average of the samples |
| Standard deviation | Square root of variance. `ddof` is 1 by default and can be changed |
| Skewness | Third standardised moment, SciPy’s default |
| Kurtosis | Excess kurtosis (fourth moment minus 3), SciPy’s default |
| Zero crossings | Sign changes after removing the mean. Also reported per second. An optional amplitude threshold treats small samples as zero |
| Hjorth activity | Variance of the signal |
| Hjorth mobility | sqrt( var(diff) / var(signal) ) |
| Hjorth complexity | Mobility of the first difference, divided by mobility of the signal |
| Fractal dimension | Higuchi (`kmax` 10) by default. Petrosian and Katz are available. Needs at least 50 samples, otherwise NaN |
| RMS | Root mean square |
| Peak-to-peak | Max minus min |
| Area under curve | Trapezoidal integral of the absolute signal, in amplitude × seconds |
| Line length | Sum of absolute first differences |

A constant signal, or a window that is too short for skewness, kurtosis, or fractal dimension, returns NaN for that feature and flags it. The request itself does not fail.

The table is sortable, searchable, and paged. You can export it as CSV in long or wide form. Any stage can be downloaded as `.fif`, continuous data also as `.edf`, and any stage as `.csv`. The pipeline log (parameters, ICA exclusions, random seed, library versions, timestamps) downloads as JSON.

## Project layout

```
backend/
  app/            FastAPI routes, sessions, jobs, error bodies
  eeg_core/       Loading, filters, ICA, epochs, features, validation
  tests/          Pytest suite and the synthetic waveform fixture
  requirements.txt
frontend/
  src/pages/      Data, Preprocess, Features
  src/components/ Plots, ICA panel, compare drawer, step notes
  src/api.ts      Client for /api
docs/FRD.md       Functional requirements (v1.0, 14 November 2026)
scripts/          Optional end-to-end checks against a running API
```

Routes all live under `/api`. Validation errors use `{ "error": { "code", "message", "field" } }` and return HTTP 400. Unexpected exceptions are turned into a readable message. Stack traces are not sent to the page.

## Tests

From `backend/` with the virtualenv active:

```bash
pytest -q
```

62 tests cover loading and the synthetic presets (including a check that the generated waveforms match the reference generator), notch attenuation at 50 Hz, zero-phase band-pass for FIR and the three IIR types, threshold repair, ICA fitting and ICLabel pre-selection, common-average behaviour, epoching (including variable-length segments), baseline and resampling, normalisation, feature values against SciPy, CSV and export downloads, and API validation (bad parameters return 400).

`test_iclabel_probability_matrix_shape` is marked `slow` because it fits ICA. It still runs with a normal `pytest` invocation.

## Tech stack

- **Frontend:** React 19, TypeScript, Vite, React Router, Plotly.
- **Backend:** FastAPI, Uvicorn, MNE-Python, MNE-ICALabel, ONNX Runtime, SciPy, NumPy, pandas, scikit-learn.

The browser does not filter or score the signal. It asks the API for decimated traces, spectra, feature tables, and file downloads.

## Documentation

The original requirements, including requirement IDs, validation rules, and the API list, are in [docs/FRD.md](docs/FRD.md).

## Team

See the contribution statement submitted with the project.
