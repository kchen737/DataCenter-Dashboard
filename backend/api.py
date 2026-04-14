from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from backend.process_data import OUTPUT_DIR, build_outputs


app = FastAPI(title="DataCenter Dashboard API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def ensure_outputs() -> None:
    required = [
        OUTPUT_DIR / "municipality_metrics.json",
        OUTPUT_DIR / "municipality_latest.json",
        OUTPUT_DIR / "utility_territories.geojson",
        OUTPUT_DIR / "data_centers.json",
        OUTPUT_DIR / "summary.json",
    ]
    if not all(path.exists() for path in required):
        build_outputs()


def read_json(path: Path) -> JSONResponse:
    with path.open(encoding="utf-8") as handle:
        return JSONResponse(content=json.load(handle))


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/municipalities")
def municipalities() -> JSONResponse:
    ensure_outputs()
    return read_json(OUTPUT_DIR / "municipality_latest.json")


@app.get("/api/municipalities/all-years")
def municipalities_all_years() -> JSONResponse:
    ensure_outputs()
    return read_json(OUTPUT_DIR / "municipality_metrics.json")


@app.get("/api/utilities")
def utilities() -> FileResponse:
    ensure_outputs()
    return FileResponse(OUTPUT_DIR / "utility_territories.geojson", media_type="application/geo+json")


@app.get("/api/summary")
def summary() -> JSONResponse:
    ensure_outputs()
    return read_json(OUTPUT_DIR / "summary.json")


@app.get("/api/data-centers")
def data_centers() -> JSONResponse:
    ensure_outputs()
    return read_json(OUTPUT_DIR / "data_centers.json")
