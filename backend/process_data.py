from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "backend" / "output"

MUNICIPAL_CSV = ROOT / "Historic_Municipal_Energy_Use_in_New_Jersey__Table__-772512291409682993.csv"
MUNICIPAL_GEOJSON = ROOT / "Historic_Municipal_Energy_Use_in_New_Jersey__Table__-2140958437680004089.geojson"
UTILITY_GEOJSON = ROOT / "Electric_Utilities_Territory_Map.geojson"
GHG_XLSX = ROOT / "Community-Scale_GHG_Emissions_07.25.24.xlsx"
PRICES_CSV = ROOT / "NJBySector.csv"
ZONE_CSV = ROOT / "ElectrictyByZone.csv"

ELECTRIC_UTILITY_MAP = {
    "ACE": "ACE",
    "JCPL": "JCP&L",
    "PSEG": "PSE&G",
    "RECO": "Rockland Electric",
    "MEU": "Municipal",
}

ZONE_TO_LABEL = {
    "Atlantic Electric zone Demand (MWh)": "ACE",
    "Jersey Central Power & Light zone Demand (MWh)": "JCP&L",
    "Public Service Electric & Gas zone Demand (MWh)": "PSE&G",
    "Rockland Electric (East) zone Demand (MWh)": "Rockland Electric",
}

SECTOR_COLUMN_MAP = {
    "Residential": "residential_kwh",
    "Commercial & Industrial": "commercial_industrial_kwh",
    "Street Lighting": "street_lighting_kwh",
}


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return normalized


def municipality_key(municipality: str, county: str) -> str:
    mun = re.sub(r"\s+", " ", str(municipality).strip()).lower()
    county = re.sub(r"\s+", " ", str(county).strip()).lower()
    return f"{mun}|{county}"


def normalize_ghg_number(value: object) -> float | np.nan:
    if pd.isna(value):
        return np.nan
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned in {"NDA", "CWC", "CWC + NDA", "NDA + CWC", ""}:
            return np.nan
        return float(cleaned)
    return float(value)


def extract_electric_labels(raw_utility: str) -> list[str]:
    if pd.isna(raw_utility):
        return []

    labels: list[str] = []
    for token in str(raw_utility).split("/"):
        mapped = ELECTRIC_UTILITY_MAP.get(token.strip())
        if mapped and mapped not in labels:
            labels.append(mapped)
    return labels


def weighted_average(values: Iterable[float], weights: Iterable[float]) -> float:
    values = np.asarray(list(values), dtype=float)
    weights = np.asarray(list(weights), dtype=float)
    mask = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    if not mask.any():
        return np.nan
    return float(np.average(values[mask], weights=weights[mask]))


def compute_inverse_score(series: pd.Series) -> pd.Series:
    valid = series.replace([np.inf, -np.inf], np.nan)
    result = pd.Series(np.nan, index=series.index, dtype=float)
    mask = valid.notna()
    if not mask.any():
        return result
    if valid[mask].nunique() == 1:
        result.loc[mask] = 100.0
        return result

    scaler = MinMaxScaler(feature_range=(0, 100))
    scaled = scaler.fit_transform(valid.loc[mask].to_numpy().reshape(-1, 1)).ravel()
    result.loc[mask] = 100 - scaled
    return result


def load_municipal_usage() -> tuple[pd.DataFrame, pd.DataFrame]:
    municipal = pd.read_csv(MUNICIPAL_CSV, encoding="utf-8-sig")
    municipal = municipal[municipal["Energy Type"].eq("Electricity")].copy()
    municipal["municipality_key"] = municipal.apply(
        lambda row: municipality_key(row["Municipality"], row["County"]), axis=1
    )
    municipal["Electricity (kWh)"] = (
        pd.to_numeric(municipal["Electricity (kWh)"], errors="coerce").fillna(0)
    )

    pivot = (
        municipal.pivot_table(
            index=["municipality_key", "Municipality", "County", "Year", "Utility"],
            columns="Sector",
            values="Electricity (kWh)",
            aggfunc="sum",
            fill_value=0,
        )
        .rename(columns=SECTOR_COLUMN_MAP)
        .reset_index()
    )

    for column in SECTOR_COLUMN_MAP.values():
        if column not in pivot.columns:
            pivot[column] = 0.0

    pivot["total_electricity_kwh"] = pivot[
        ["residential_kwh", "commercial_industrial_kwh", "street_lighting_kwh"]
    ].sum(axis=1)
    pivot["total_electricity_mwh"] = pivot["total_electricity_kwh"] / 1000.0
    pivot["electric_utility_labels"] = pivot["Utility"].apply(extract_electric_labels)
    pivot["primary_electric_utility"] = pivot["electric_utility_labels"].apply(
        lambda labels: labels[0] if labels else np.nan
    )
    return municipal, pivot


def load_ghg_data() -> pd.DataFrame:
    ghg = pd.read_excel(GHG_XLSX, sheet_name="GHG Emissions Data", header=4)
    ghg.columns = [
        "municipality",
        "county",
        "municipality_and_county",
        "year",
        "residential_electricity_mtco2e",
        "commercial_electricity_mtco2e",
        "industrial_electricity_mtco2e",
        "street_lighting_electricity_mtco2e",
        "residential_natural_gas_mtco2e",
        "commercial_natural_gas_mtco2e",
        "industrial_natural_gas_mtco2e",
        "street_lighting_natural_gas_mtco2e",
        "other_heating_fuels_mtco2e",
        "on_road_vehicles_mtco2e",
        "total_mtco2e",
    ]
    ghg = ghg.dropna(subset=["municipality", "county"]).copy()
    ghg["year"] = pd.to_numeric(ghg["year"], errors="coerce")

    value_columns = [column for column in ghg.columns if column.endswith("mtco2e")]
    for column in value_columns:
        ghg[column] = ghg[column].map(normalize_ghg_number)

    electricity_columns = [
        "residential_electricity_mtco2e",
        "commercial_electricity_mtco2e",
        "industrial_electricity_mtco2e",
        "street_lighting_electricity_mtco2e",
    ]
    ghg["electricity_emissions_mtco2e"] = ghg[electricity_columns].sum(axis=1, skipna=True)
    ghg["municipality_key"] = ghg.apply(
        lambda row: municipality_key(row["municipality"], row["county"]), axis=1
    )
    return ghg


def load_price_data() -> pd.DataFrame:
    raw = pd.read_csv(PRICES_CSV, header=None)
    series_columns = {
        "all_sector_price_cents_per_kwh": (0, 1),
        "residential_price_cents_per_kwh": (2, 3),
        "commercial_price_cents_per_kwh": (4, 5),
        "industrial_price_cents_per_kwh": (6, 7),
    }
    frames = []
    for column_name, (date_idx, value_idx) in series_columns.items():
        frame = raw.iloc[7:, [date_idx, value_idx]].copy()
        frame.columns = ["period", column_name]
        frame["period"] = pd.to_numeric(frame["period"], errors="coerce")
        frame[column_name] = pd.to_numeric(frame[column_name], errors="coerce")
        frame["year"] = (frame["period"] // 100).astype("Int64")
        frames.append(frame[["year", column_name]])

    merged = frames[0]
    for frame in frames[1:]:
        merged = merged.merge(frame, on="year", how="outer")

    prices = merged.groupby("year", as_index=False).mean(numeric_only=True)
    prices["commercial_industrial_price_cents_per_kwh"] = prices[
        ["commercial_price_cents_per_kwh", "industrial_price_cents_per_kwh"]
    ].mean(axis=1)
    return prices


def load_zone_data() -> pd.DataFrame:
    zones = pd.read_csv(ZONE_CSV, encoding="utf-8-sig")
    zones["date"] = pd.to_datetime(
        zones["Timestamp (Hour Ending)"].str.replace(", Eastern Time", "", regex=False),
        format="%m/%d/%Y",
        errors="coerce",
    )

    records = []
    for source_column, label in ZONE_TO_LABEL.items():
        if source_column not in zones.columns:
            continue
        demand = pd.to_numeric(zones[source_column], errors="coerce")
        records.append(
            {
                "primary_electric_utility": label,
                "zone_latest_date": zones["date"].max(),
                "zone_avg_daily_demand_mwh": float(demand.mean()),
                "zone_peak_daily_demand_mwh": float(demand.max()),
                "zone_min_daily_demand_mwh": float(demand.min()),
            }
        )
    return pd.DataFrame(records)


def build_municipality_metrics() -> pd.DataFrame:
    _, usage = load_municipal_usage()
    ghg = load_ghg_data()
    prices = load_price_data()
    zone = load_zone_data()

    metrics = usage.merge(
        ghg[
            [
                "municipality_key",
                "year",
                "electricity_emissions_mtco2e",
                "total_mtco2e",
                "other_heating_fuels_mtco2e",
                "on_road_vehicles_mtco2e",
            ]
        ],
        left_on=["municipality_key", "Year"],
        right_on=["municipality_key", "year"],
        how="left",
    ).drop(columns=["year"])

    metrics = metrics.merge(
        prices,
        left_on="Year",
        right_on="year",
        how="left",
    ).drop(columns=["year"])

    metrics = metrics.merge(zone, on="primary_electric_utility", how="left")

    metrics["weighted_price_cents_per_kwh"] = metrics.apply(
        lambda row: weighted_average(
            [
                row["residential_price_cents_per_kwh"],
                row["commercial_industrial_price_cents_per_kwh"],
                row["all_sector_price_cents_per_kwh"],
            ],
            [
                row["residential_kwh"],
                row["commercial_industrial_kwh"],
                row["street_lighting_kwh"],
            ],
        ),
        axis=1,
    )

    metrics["carbon_intensity_mtco2e_per_mwh"] = np.where(
        metrics["total_electricity_mwh"] > 0,
        metrics["electricity_emissions_mtco2e"] / metrics["total_electricity_mwh"],
        np.nan,
    )

    metrics["price_score"] = compute_inverse_score(metrics["weighted_price_cents_per_kwh"])
    metrics["carbon_score"] = compute_inverse_score(metrics["carbon_intensity_mtco2e_per_mwh"])
    metrics["grid_demand_score"] = compute_inverse_score(metrics["zone_avg_daily_demand_mwh"])

    score_components = metrics[["price_score", "carbon_score", "grid_demand_score"]]
    weights = np.array([0.4, 0.4, 0.2], dtype=float)
    weighted = score_components.to_numpy(dtype=float)
    valid = np.isfinite(weighted)
    numerator = np.nansum(weighted * weights, axis=1)
    denominator = np.nansum(valid * weights, axis=1)
    composite = np.full(len(metrics), np.nan, dtype=float)
    denom_mask = denominator > 0
    composite[denom_mask] = numerator[denom_mask] / denominator[denom_mask]
    metrics["composite_electricity_score"] = composite

    metrics["record_id"] = metrics.apply(
        lambda row: slugify(f"{row['Municipality']}-{row['County']}-{row['Year']}"), axis=1
    )

    columns = [
        "record_id",
        "municipality_key",
        "Municipality",
        "County",
        "Year",
        "Utility",
        "electric_utility_labels",
        "primary_electric_utility",
        "residential_kwh",
        "commercial_industrial_kwh",
        "street_lighting_kwh",
        "total_electricity_kwh",
        "total_electricity_mwh",
        "electricity_emissions_mtco2e",
        "total_mtco2e",
        "carbon_intensity_mtco2e_per_mwh",
        "weighted_price_cents_per_kwh",
        "all_sector_price_cents_per_kwh",
        "residential_price_cents_per_kwh",
        "commercial_price_cents_per_kwh",
        "industrial_price_cents_per_kwh",
        "zone_latest_date",
        "zone_avg_daily_demand_mwh",
        "zone_peak_daily_demand_mwh",
        "price_score",
        "carbon_score",
        "grid_demand_score",
        "composite_electricity_score",
    ]
    return metrics[columns].sort_values(["Year", "County", "Municipality"]).reset_index(drop=True)


def build_latest_snapshot(metrics: pd.DataFrame) -> pd.DataFrame:
    latest_idx = metrics.groupby("municipality_key")["Year"].idxmax()
    latest = metrics.loc[latest_idx].copy().reset_index(drop=True)
    latest["has_municipal_geometry"] = False
    latest["geometry_status"] = (
        "No municipality boundary geometry was included in the six provided files."
    )
    return latest.sort_values(["County", "Municipality"]).reset_index(drop=True)


def build_utility_geojson(metrics: pd.DataFrame) -> gpd.GeoDataFrame:
    utilities = gpd.read_file(UTILITY_GEOJSON)

    latest = build_latest_snapshot(metrics)
    exploded = latest.explode("electric_utility_labels")
    exploded = exploded.rename(columns={"electric_utility_labels": "utility_label"})
    exploded = exploded[exploded["utility_label"].notna()].copy()
    counts = exploded.groupby("record_id")["utility_label"].transform("count")
    counts = counts.replace(0, np.nan)
    exploded["allocation_weight"] = 1 / counts

    weighted_columns = [
        "total_electricity_kwh",
        "total_electricity_mwh",
        "electricity_emissions_mtco2e",
    ]
    for column in weighted_columns:
        exploded[f"{column}_allocated"] = exploded[column] * exploded["allocation_weight"]

    utility_metrics = (
        exploded.groupby("utility_label", as_index=False)
        .agg(
            municipalities_served=("municipality_key", "nunique"),
            total_electricity_kwh=("total_electricity_kwh_allocated", "sum"),
            total_electricity_mwh=("total_electricity_mwh_allocated", "sum"),
            electricity_emissions_mtco2e=("electricity_emissions_mtco2e_allocated", "sum"),
            average_composite_electricity_score=("composite_electricity_score", "mean"),
            average_weighted_price_cents_per_kwh=("weighted_price_cents_per_kwh", "mean"),
            average_zone_daily_demand_mwh=("zone_avg_daily_demand_mwh", "mean"),
        )
    )

    utility_metrics["carbon_intensity_mtco2e_per_mwh"] = np.where(
        utility_metrics["total_electricity_mwh"] > 0,
        utility_metrics["electricity_emissions_mtco2e"] / utility_metrics["total_electricity_mwh"],
        np.nan,
    )

    enriched = utilities.merge(utility_metrics, left_on="LABEL", right_on="utility_label", how="left")
    return enriched


def build_summary(metrics: pd.DataFrame, latest: pd.DataFrame, utilities: gpd.GeoDataFrame) -> dict:
    return {
        "dataset_summary": {
            "municipality_records": int(len(metrics)),
            "municipalities": int(metrics["municipality_key"].nunique()),
            "years": sorted(int(year) for year in metrics["Year"].dropna().unique()),
            "latest_snapshot_year": int(latest["Year"].max()),
            "utility_geometries": int(len(utilities)),
            "utility_labels": sorted(label for label in utilities["LABEL"].dropna().unique()),
        },
        "limitations": [
            "The provided municipal GeoJSON contains attributes only and no municipality boundary geometry.",
            "Carbon intensity is available where 2020 community-scale GHG data overlaps the municipal electricity usage records.",
            "Utility demand context comes from the provided PJM zone demand file and is mapped to ACE, JCP&L, PSE&G, and Rockland Electric.",
        ],
    }


def write_outputs(metrics: pd.DataFrame, latest: pd.DataFrame, utility_geo: gpd.GeoDataFrame) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    metrics_to_write = metrics.copy()
    metrics_to_write["zone_latest_date"] = metrics_to_write["zone_latest_date"].astype("string")
    latest_to_write = latest.copy()
    latest_to_write["zone_latest_date"] = latest_to_write["zone_latest_date"].astype("string")

    metrics_to_write.to_csv(OUTPUT_DIR / "municipality_metrics.csv", index=False)
    metrics_to_write.to_json(OUTPUT_DIR / "municipality_metrics.json", orient="records", indent=2)
    latest_to_write.to_json(OUTPUT_DIR / "municipality_latest.json", orient="records", indent=2)
    utility_geo.to_file(OUTPUT_DIR / "utility_territories.geojson", driver="GeoJSON")

    summary = build_summary(metrics, latest, utility_geo)
    with (OUTPUT_DIR / "summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)


def build_outputs() -> dict[str, Path]:
    metrics = build_municipality_metrics()
    latest = build_latest_snapshot(metrics)
    utility_geo = build_utility_geojson(metrics)
    write_outputs(metrics, latest, utility_geo)

    return {
        "municipality_metrics_csv": OUTPUT_DIR / "municipality_metrics.csv",
        "municipality_metrics_json": OUTPUT_DIR / "municipality_metrics.json",
        "municipality_latest_json": OUTPUT_DIR / "municipality_latest.json",
        "utility_territories_geojson": OUTPUT_DIR / "utility_territories.geojson",
        "summary_json": OUTPUT_DIR / "summary.json",
        "municipal_attribute_geojson_source": MUNICIPAL_GEOJSON,
    }


if __name__ == "__main__":
    outputs = build_outputs()
    print(json.dumps({key: str(value) for key, value in outputs.items()}, indent=2))
