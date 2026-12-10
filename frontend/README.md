# EEG preprocessing interface

React, TypeScript, and Vite interface for the [EEG Preprocessing Explorer](../README.md).

Start the API from `backend/` first (`uvicorn app.main:app --reload` on port 8000). Then, from this folder:

```bash
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). Requests to `/api` are proxied to port 8000.

| Command | What it does |
| --- | --- |
| `npm run dev` | Development server with hot reload |
| `npm run build` | Type-check and production build into `dist/` |
| `npm run preview` | Serve that build locally |
| `npm run lint` | oxlint |

The production build still needs the API. It does not process EEG in the browser.