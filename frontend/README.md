# React Frontend

## Install

```bash
cd frontend
npm install
```

## Run

```bash
npm run dev
```

Vite serves the UI on `http://127.0.0.1:5173` and proxies `/api/*` requests to the FastAPI backend on `http://127.0.0.1:8000`.

Start the backend in a separate terminal:

```bash
.venv/bin/uvicorn backend.api:app --reload
```
