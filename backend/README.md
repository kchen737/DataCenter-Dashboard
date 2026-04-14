# Backend Data Pipeline

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
```

## Rebuild Processed Outputs

```bash
.venv/bin/python backend/process_data.py
```

This writes:

- `backend/output/municipality_metrics.csv`
- `backend/output/municipality_metrics.json`
- `backend/output/municipality_latest.json`
- `backend/output/utility_territories.geojson`
- `backend/output/summary.json`

## Run The API

```bash
.venv/bin/uvicorn backend.api:app --reload
```

Available endpoints:

- `GET /api/health`
- `GET /api/municipalities`
- `GET /api/municipalities/all-years`
- `GET /api/utilities`
- `GET /api/summary`


# To view the dashboard
```bash
cd frontend
npm install
npm run dev
```

## Data Note

The provided municipal GeoJSON file does not contain municipality boundary geometry, so municipality metrics are exported as JSON/CSV records. The utility territory GeoJSON is the map-ready polygon layer from the six provided files.
