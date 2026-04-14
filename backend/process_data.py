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
MUNICIPAL_LATEST_CSV = ROOT / "Municipal_Energy_Use_in_New_Jersey_-3748717942349171052.csv"
UTILITY_GEOJSON = ROOT / "Electric_Utilities_Territory_Map.geojson"
GHG_XLSX = ROOT / "Community-Scale_GHG_Emissions_07.25.24.xlsx"
PRICES_CSV = ROOT / "Electricity Price.csv"
ZONE_CSV = ROOT / "ElectrictyByZone.csv"
DATA_CENTER_CSV = ROOT / "data_center_coordinates (1).csv"

ELECTRIC_UTILITY_MAP = {
    "ACE": "ACE",
    "JCPL": "JCP&L",
    "PSEG": "PSE&G",
    "RECO": "Rockland Electric",
    "MEU": "Municipal",
}

PRICE_UTILITY_LABEL_MAP = {
    "ACE": "ACE",
    "JCPL": "JCP&L",
    "PSEG": "PSE&G",
    "RECO": "Rockland Electric",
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

LATEST_SECTOR_COLUMNS = {
    "Residential Electricity": "residential_kwh",
    "Commercial & Industrial Electricity": "commercial_industrial_kwh",
    "Street Lighting Electricity": "street_lighting_kwh",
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


def compute_direct_score(series: pd.Series) -> pd.Series:
    valid = series.replace([np.inf, -np.inf], np.nan)
    result = pd.Series(np.nan, index=series.index, dtype=float)
    mask = valid.notna()
    if not mask.any():
        return result
    if valid[mask].nunique() == 1:
        result.loc[mask] = 0.0
        return result

    scaler = MinMaxScaler(feature_range=(0, 100))
    scaled = scaler.fit_transform(valid.loc[mask].to_numpy().reshape(-1, 1)).ravel()
    result.loc[mask] = scaled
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

    latest = pd.read_csv(MUNICIPAL_LATEST_CSV, encoding="utf-8-sig")
    latest = latest.rename(columns={"Calendar Year": "Year", "Electric Utility": "Utility"})
    latest["municipality_key"] = latest.apply(
        lambda row: municipality_key(row["Municipality"], row["County"]), axis=1
    )

    latest_pivot = latest[
        [
            "municipality_key",
            "Municipality",
            "County",
            "Year",
            "Utility",
            *LATEST_SECTOR_COLUMNS.keys(),
            "Total Electricity (kWh)",
            "ACRES",
            "SQ_MILES",
        ]
    ].copy()

    for source, target in LATEST_SECTOR_COLUMNS.items():
        latest_pivot[target] = pd.to_numeric(latest_pivot[source], errors="coerce").fillna(0)

    latest_pivot["total_electricity_kwh"] = pd.to_numeric(
        latest_pivot["Total Electricity (kWh)"], errors="coerce"
    ).fillna(0)

    latest_pivot["total_electricity_mwh"] = latest_pivot["total_electricity_kwh"] / 1000.0
    latest_pivot["electric_utility_labels"] = latest_pivot["Utility"].apply(extract_electric_labels)
    latest_pivot["primary_electric_utility"] = latest_pivot["electric_utility_labels"].apply(
        lambda labels: labels[0] if labels else np.nan
    )

    latest_pivot["acres"] = pd.to_numeric(latest_pivot["ACRES"], errors="coerce")
    latest_pivot["sq_miles"] = pd.to_numeric(latest_pivot["SQ_MILES"], errors="coerce")

    latest_pivot = latest_pivot.drop(
        columns=[
            *LATEST_SECTOR_COLUMNS.keys(),
            "Total Electricity (kWh)",
            "ACRES",
            "SQ_MILES",
        ]
    )

    pivot = pivot[pivot["Year"].ne(latest_pivot["Year"].max())].copy()
    combined = pd.concat([pivot, latest_pivot], ignore_index=True, sort=False)

    for column in ["acres", "sq_miles"]:
        if column not in combined.columns:
            combined[column] = np.nan

    return municipal, combined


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
    prices = pd.read_csv(PRICES_CSV, encoding="utf-8-sig")
    prices = prices.rename(columns={"Year": "year"}).copy()
    price_columns = [column for column in prices.columns if column != "year"]
    prices_long = prices.melt(
        id_vars=["year"],
        value_vars=price_columns,
        var_name="utility_label",
        value_name="utility_price_dollars_per_kwh",
    )
    prices_long["year"] = pd.to_numeric(prices_long["year"], errors="coerce")
    prices_long["utility_price_dollars_per_kwh"] = pd.to_numeric(
        prices_long["utility_price_dollars_per_kwh"], errors="coerce"
    )
    prices_long["utility_price_cents_per_kwh"] = prices_long["utility_price_dollars_per_kwh"] * 100.0
    prices_long["utility_label"] = prices_long["utility_label"].map(PRICE_UTILITY_LABEL_MAP).fillna(
        prices_long["utility_label"]
    )
    return prices_long.drop(columns=["utility_price_dollars_per_kwh"])


def load_data_centers() -> gpd.GeoDataFrame:
    df = pd.read_csv(DATA_CENTER_CSV, encoding="utf-8-sig")
    df = df.rename(
        columns={
            "Location name": "name",
            "Latitude": "latitude",
            "Longitude": "longitude",
        }
    )
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"]).copy()
    geo = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df["longitude"], df["latitude"]),
        crs="EPSG:4326",
    )
    return geo


def assign_data_centers_to_utilities(
    data_centers: gpd.GeoDataFrame, utilities: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    utilities = utilities.to_crs(data_centers.crs)
    joined = gpd.sjoin(
        data_centers,
        utilities[["LABEL", "geometry"]],
        how="left",
        predicate="within",
    )
    joined = joined.rename(columns={"LABEL": "utility_label"}).drop(columns=["index_right"])
    return joined


def compute_data_center_counts_by_utility(data_centers: gpd.GeoDataFrame) -> pd.DataFrame:
    counts = (
        data_centers.groupby("utility_label", dropna=False)
        .size()
        .reset_index(name="data_center_count")
    )
    return counts


def add_sustainability_metrics(
    metrics: pd.DataFrame, data_center_counts: pd.DataFrame
) -> pd.DataFrame:
    metrics = metrics.copy()
    counts_lookup = data_center_counts.set_index("utility_label")["data_center_count"].to_dict()
    metrics["data_center_count_primary_utility"] = metrics["primary_electric_utility"].map(counts_lookup)

    focus_years = metrics[metrics["Year"].isin([2021, 2023])].copy()
    demand = focus_years.pivot_table(
        index="municipality_key", columns="Year", values="total_electricity_mwh", aggfunc="sum"
    )
    price = focus_years.pivot_table(
        index="municipality_key", columns="Year", values="weighted_price_cents_per_kwh", aggfunc="mean"
    )

    demand_2021 = demand.get(2021)
    demand_2023 = demand.get(2023)
    if demand_2021 is None or demand_2023 is None:
        demand_growth = pd.Series(np.nan, index=demand.index, dtype=float)
    else:
        demand_growth = (demand_2023 - demand_2021) / demand_2021
        demand_growth = demand_growth.where(demand_2021 > 0)

    price_2021 = price.get(2021)
    price_2023 = price.get(2023)
    if price_2021 is None or price_2023 is None:
        price_growth = pd.Series(np.nan, index=price.index, dtype=float)
    else:
        price_growth = (price_2023 - price_2021) / price_2021
        price_growth = price_growth.where(price_2021 > 0)

    index = demand.index.union(price.index)
    sustainability = pd.DataFrame({"municipality_key": index})
    sustainability = sustainability.merge(
        demand_growth.rename("demand_growth_rate_2021_2023"), left_on="municipality_key", right_index=True, how="left"
    )
    sustainability = sustainability.merge(
        price_growth.rename("price_growth_rate_2021_2023"), left_on="municipality_key", right_index=True, how="left"
    )

    latest_area = (
        metrics.sort_values("Year")
        .groupby("municipality_key", as_index=False)[["sq_miles", "acres"]]
        .last()
    )
    sustainability = sustainability.merge(latest_area, on="municipality_key", how="left")
    sustainability["data_center_density_per_sq_mile"] = np.where(
        sustainability["sq_miles"] > 0,
        sustainability["municipality_key"].map(
            metrics.groupby("municipality_key")["data_center_count_primary_utility"].first().to_dict()
        )
        / sustainability["sq_miles"],
        np.nan,
    )

    # Lower = better (less pressure).
    sustainability["demand_growth_score"] = compute_direct_score(
        sustainability["demand_growth_rate_2021_2023"]
    )
    sustainability["price_growth_score"] = compute_direct_score(
        sustainability["price_growth_rate_2021_2023"]
    )
    sustainability["density_score"] = compute_direct_score(
        sustainability["data_center_density_per_sq_mile"]
    )

    components = sustainability[["demand_growth_score", "price_growth_score", "density_score"]].to_numpy(
        dtype=float
    )
    sustainability["sustainability_score"] = np.nanmean(components, axis=1)

    merge_columns = [
        "demand_growth_rate_2021_2023",
        "price_growth_rate_2021_2023",
        "data_center_density_per_sq_mile",
        "demand_growth_score",
        "price_growth_score",
        "density_score",
        "sustainability_score",
    ]
    metrics = metrics.drop(columns=[c for c in merge_columns if c in metrics.columns], errors="ignore")
    metrics = metrics.merge(
        sustainability[
            [
                "municipality_key",
                *merge_columns,
            ]
        ],
        on="municipality_key",
        how="left",
    )
    return metrics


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
    statewide_price_by_year = (
        prices.groupby("year", as_index=False)["utility_price_cents_per_kwh"]
        .mean()
        .rename(columns={"utility_price_cents_per_kwh": "statewide_price_cents_per_kwh"})
    )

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

    metrics["record_id"] = metrics.apply(
        lambda row: slugify(f"{row['Municipality']}-{row['County']}-{row['Year']}"), axis=1
    )

    metrics = metrics.merge(zone, on="primary_electric_utility", how="left")

    # Price is utility-based: municipalities in the same utility share the same price series.
    metrics = metrics.merge(
        prices,
        left_on=["Year", "primary_electric_utility"],
        right_on=["year", "utility_label"],
        how="left",
    ).drop(columns=["year", "utility_label"])
    metrics = metrics.merge(statewide_price_by_year, left_on="Year", right_on="year", how="left").drop(
        columns=["year"]
    )
    metrics["utility_price_cents_per_kwh"] = metrics["utility_price_cents_per_kwh"].fillna(
        metrics["statewide_price_cents_per_kwh"]
    )
    metrics["weighted_price_cents_per_kwh"] = metrics["utility_price_cents_per_kwh"]
    metrics = metrics.drop(columns=["statewide_price_cents_per_kwh"])

    metrics["carbon_intensity_mtco2e_per_mwh"] = np.where(
        metrics["total_electricity_mwh"] > 0,
        metrics["electricity_emissions_mtco2e"] / metrics["total_electricity_mwh"],
        np.nan,
    )

    metrics["price_score"] = compute_inverse_score(metrics["weighted_price_cents_per_kwh"])
    metrics["carbon_score"] = compute_inverse_score(metrics["carbon_intensity_mtco2e_per_mwh"])
    metrics["grid_demand_score"] = compute_inverse_score(metrics["zone_avg_daily_demand_mwh"])

    for column in [
        "demand_growth_rate_2021_2023",
        "price_growth_rate_2021_2023",
        "data_center_density_per_sq_mile",
        "demand_growth_score",
        "price_growth_score",
        "density_score",
        "sustainability_score",
    ]:
        metrics[column] = np.nan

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
        "acres",
        "sq_miles",
        "weighted_price_cents_per_kwh",
        "utility_price_cents_per_kwh",
        "zone_latest_date",
        "zone_avg_daily_demand_mwh",
        "zone_peak_daily_demand_mwh",
        "price_score",
        "carbon_score",
        "grid_demand_score",
        "demand_growth_rate_2021_2023",
        "price_growth_rate_2021_2023",
        "data_center_density_per_sq_mile",
        "demand_growth_score",
        "price_growth_score",
        "density_score",
        "sustainability_score",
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


def build_utility_geojson(
    metrics: pd.DataFrame, utilities: gpd.GeoDataFrame, data_center_counts: pd.DataFrame
) -> gpd.GeoDataFrame:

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
            average_sustainability_score=("sustainability_score", "mean"),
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
    enriched = enriched.merge(data_center_counts, on="utility_label", how="left")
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
    utilities = gpd.read_file(UTILITY_GEOJSON)
    data_centers = load_data_centers()
    data_centers = assign_data_centers_to_utilities(data_centers, utilities)
    data_center_counts = compute_data_center_counts_by_utility(data_centers)

    metrics = build_municipality_metrics()
    metrics = add_sustainability_metrics(metrics, data_center_counts)
    latest = build_latest_snapshot(metrics)
    utility_geo = build_utility_geojson(metrics, utilities, data_center_counts)
    write_outputs(metrics, latest, utility_geo)

    data_centers_to_write = data_centers.drop(columns=["geometry"]).copy()
    data_centers_to_write.to_json(OUTPUT_DIR / "data_centers.json", orient="records", indent=2)

    return {
        "municipality_metrics_csv": OUTPUT_DIR / "municipality_metrics.csv",
        "municipality_metrics_json": OUTPUT_DIR / "municipality_metrics.json",
        "municipality_latest_json": OUTPUT_DIR / "municipality_latest.json",
        "utility_territories_geojson": OUTPUT_DIR / "utility_territories.geojson",
        "data_centers_json": OUTPUT_DIR / "data_centers.json",
        "summary_json": OUTPUT_DIR / "summary.json",
        "municipal_attribute_geojson_source": MUNICIPAL_GEOJSON,
    }


if __name__ == "__main__":
    outputs = build_outputs()
    print(json.dumps({key: str(value) for key, value in outputs.items()}, indent=2))
