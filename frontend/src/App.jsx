import { useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DashboardMap } from "./components/DashboardMap";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

function formatNumber(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "N/A";
  }
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  }).format(Number(value));
}

function scoreBand(score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return "No score";
  }
  // Lower is better.
  if (score <= 30) return "High";
  if (score <= 55) return "Moderate";
  return "Needs attention";
}

function matchesUtility(record, utility) {
  if (utility === "All") return true;
  const labels = Array.isArray(record.electric_utility_labels)
    ? record.electric_utility_labels
    : [];
  return labels.includes(utility) || record.primary_electric_utility === utility;
}

export default function App() {
  const [municipalities, setMunicipalities] = useState([]);
  const [allYears, setAllYears] = useState([]);
  const [utilities, setUtilities] = useState(null);
  const [dataCenters, setDataCenters] = useState([]);
  const [summary, setSummary] = useState(null);
  const [selectedYear, setSelectedYear] = useState("latest");
  const [selectedUtility, setSelectedUtility] = useState("All");
  const [selectedMunicipality, setSelectedMunicipality] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        setLoading(true);
        const [municipalityRes, allYearsRes, utilityRes, dataCenterRes, summaryRes] = await Promise.all([
          fetch(`${API_BASE}/api/municipalities`),
          fetch(`${API_BASE}/api/municipalities/all-years`),
          fetch(`${API_BASE}/api/utilities`),
          fetch(`${API_BASE}/api/data-centers`),
          fetch(`${API_BASE}/api/summary`),
        ]);

        if (
          !municipalityRes.ok ||
          !allYearsRes.ok ||
          !utilityRes.ok ||
          !dataCenterRes.ok ||
          !summaryRes.ok
        ) {
          throw new Error("Failed to load dashboard data.");
        }

        const [municipalityJson, allYearsJson, utilityJson, dataCentersJson, summaryJson] = await Promise.all([
          municipalityRes.json(),
          allYearsRes.json(),
          utilityRes.json(),
          dataCenterRes.json(),
          summaryRes.json(),
        ]);

        if (!active) return;
        setMunicipalities(municipalityJson);
        setAllYears(allYearsJson);
        setUtilities(utilityJson);
        setDataCenters(dataCentersJson);
        setSummary(summaryJson);
        setSelectedMunicipality(municipalityJson[0] ?? null);
      } catch (loadError) {
        if (active) {
          setError(loadError.message);
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    load();
    return () => {
      active = false;
    };
  }, []);

  const yearOptions = useMemo(() => {
    const years = Array.from(new Set(allYears.map((record) => record.Year))).sort((a, b) => a - b);
    return ["latest", ...years];
  }, [allYears]);

  const utilityOptions = useMemo(() => {
    const labels = summary?.dataset_summary?.utility_labels ?? [];
    return ["All", ...labels];
  }, [summary]);

  const filteredMunicipalities = useMemo(() => {
    const source =
      selectedYear === "latest"
        ? municipalities
        : allYears.filter((record) => record.Year === Number(selectedYear));

    return source
      .filter((record) => Number(record.total_electricity_mwh || 0) > 0)
      .filter((record) => matchesUtility(record, selectedUtility))
      .sort(
        (left, right) =>
          (left.sustainability_score ?? Infinity) - (right.sustainability_score ?? Infinity),
      );
  }, [allYears, municipalities, selectedUtility, selectedYear]);

  const trendData = useMemo(() => {
    if (!selectedMunicipality) return [];
    return allYears
      .filter((record) => record.municipality_key === selectedMunicipality.municipality_key)
      .filter((record) => record.Year >= 2021 && record.Year <= 2023)
      .sort((a, b) => a.Year - b.Year)
      .map((record) => ({
        year: record.Year,
        demand:
          record.total_electricity_mwh === null || record.total_electricity_mwh === undefined
            ? null
            : Number(record.total_electricity_mwh?.toFixed?.(0) ?? record.total_electricity_mwh),
        price:
          (record.weighted_price_cents_per_kwh ?? record.utility_price_cents_per_kwh) === null ||
          (record.weighted_price_cents_per_kwh ?? record.utility_price_cents_per_kwh) === undefined
            ? null
            : Number(
                (record.weighted_price_cents_per_kwh ?? record.utility_price_cents_per_kwh)?.toFixed?.(2) ??
                  (record.weighted_price_cents_per_kwh ?? record.utility_price_cents_per_kwh),
              ),
      }));
  }, [allYears, selectedMunicipality]);

  const summaryCards = useMemo(() => {
    const scores = filteredMunicipalities
      .map((record) => record.sustainability_score)
      .filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value)));

    const avgScore = scores.length
      ? scores.reduce((total, value) => total + Number(value), 0) / scores.length
      : null;

    const totalLoad = filteredMunicipalities.reduce(
      (total, record) => total + Number(record.total_electricity_mwh || 0),
      0,
    );

    const avgPriceCandidates = filteredMunicipalities
      .map((record) => record.weighted_price_cents_per_kwh)
      .filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value)));

    const avgPrice = avgPriceCandidates.length
      ? avgPriceCandidates.reduce((total, value) => total + Number(value), 0) / avgPriceCandidates.length
      : null;

    return [
      {
        label: "Visible municipalities",
        value: formatNumber(filteredMunicipalities.length),
        note: selectedYear === "latest" ? "Latest snapshot" : `Year ${selectedYear}`,
      },
      {
        label: "Average sustainability score",
        value: formatNumber(avgScore, 1),
        note: scoreBand(avgScore),
      },
      {
        label: "Total electricity usage",
        value: `${formatNumber(totalLoad, 0)} MWh`,
        note: "Across current filter",
      },
      {
        label: "Average weighted price",
        value: `${formatNumber(avgPrice, 2)} cents/kWh`,
        note: selectedUtility === "All" ? "All utilities" : selectedUtility,
      },
    ];
  }, [filteredMunicipalities, selectedUtility, selectedYear]);

  const visibleMunicipalities = filteredMunicipalities;

  if (loading) {
    return <div className="app-shell loading-state">Loading dashboard data...</div>;
  }

  if (error) {
    return <div className="app-shell loading-state">{error}</div>;
  }

  return (
    <div className="app-shell">
      <header className="hero">
        <div className="hero-copy">
          <p className="eyebrow">New Jersey Energy Intelligence</p>
          <h1>Electricity scorecards, utility territories, and municipal trends in one React dashboard.</h1>
          <p className="hero-text">
            This UI is driven by the Python pipeline outputs and focuses on the geometry that actually exists in
            your six files: utility territory polygons, municipality metrics, and cross-year score trends.
          </p>
        </div>

        <div className="hero-controls panel">
          <label>
            Year
            <select value={selectedYear} onChange={(event) => setSelectedYear(event.target.value)}>
              {yearOptions.map((year) => (
                <option key={year} value={year}>
                  {year === "latest" ? "Latest snapshot" : year}
                </option>
              ))}
            </select>
          </label>

          <label>
            Utility
            <select value={selectedUtility} onChange={(event) => setSelectedUtility(event.target.value)}>
              {utilityOptions.map((utility) => (
                <option key={utility} value={utility}>
                  {utility}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>

      <section className="stats-grid">
        {summaryCards.map((card) => (
          <article key={card.label} className="stat-card panel">
            <span>{card.label}</span>
            <strong>{card.value}</strong>
            <small>{card.note}</small>
          </article>
        ))}
      </section>

      <main className="dashboard-grid">
        <section className="panel map-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Spatial view</p>
              <h2>Utility territory performance map</h2>
            </div>
            <p className="section-note">Colored by average sustainability score, with data center locations overlaid.</p>
          </div>
          <DashboardMap utilities={utilities} selectedUtility={selectedUtility} dataCenters={dataCenters} />
        </section>

        <section className="panel detail-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Selected municipality</p>
              <h2>{selectedMunicipality ? selectedMunicipality.Municipality : "Choose a municipality"}</h2>
            </div>
            <p className="section-note">
              {selectedMunicipality
                ? `${selectedMunicipality.County} County • ${selectedMunicipality.primary_electric_utility || "No utility label"}`
                : "Pick a row from the ranking table."}
            </p>
          </div>

          {selectedMunicipality ? (
            <>
              <div className="detail-metrics">
                <div>
                  <span>Sustainability score</span>
                  <strong>{formatNumber(selectedMunicipality.sustainability_score, 1)}</strong>
                </div>
                <div>
                  <span>Demand growth (2021–2023)</span>
                  <strong>
                    {selectedMunicipality.demand_growth_rate_2021_2023 === null ||
                    selectedMunicipality.demand_growth_rate_2021_2023 === undefined
                      ? "N/A"
                      : `${formatNumber(Number(selectedMunicipality.demand_growth_rate_2021_2023) * 100, 1)}%`}
                  </strong>
                </div>
                <div>
                  <span>Price growth (2021–2023)</span>
                  <strong>
                    {selectedMunicipality.price_growth_rate_2021_2023 === null ||
                    selectedMunicipality.price_growth_rate_2021_2023 === undefined
                      ? "N/A"
                      : `${formatNumber(Number(selectedMunicipality.price_growth_rate_2021_2023) * 100, 1)}%`}
                  </strong>
                </div>
                <div>
                  <span>Data center density</span>
                  <strong>
                    {formatNumber(selectedMunicipality.data_center_density_per_sq_mile, 2)} / sq mi
                  </strong>
                </div>
              </div>

              <div className="chart-card">
                <div className="chart-header">
                  <h3>Demand + price trend</h3>
                  <p>Electricity demand (MWh) and price (cents/kWh), 2021–2023</p>
                </div>
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={trendData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                    <XAxis dataKey="year" stroke="#b7c5d8" />
                    <YAxis yAxisId="left" stroke="#b7c5d8" />
                    <YAxis yAxisId="right" orientation="right" stroke="#f3c677" />
                    <Tooltip />
                    <Line yAxisId="left" type="monotone" dataKey="demand" stroke="#5eead4" strokeWidth={3} dot={false} />
                    <Line yAxisId="right" type="monotone" dataKey="price" stroke="#f59e0b" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </>
          ) : null}
        </section>

        <section className="panel table-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Ranking table</p>
              <h2>Municipal leaderboard</h2>
            </div>
            <p className="section-note">Click a row to inspect its trend.</p>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Municipality</th>
                  <th>County</th>
                  <th>Utility</th>
                  <th>Score</th>
                  <th>Usage (MWh)</th>
                  <th>Price</th>
                </tr>
              </thead>
              <tbody>
                {visibleMunicipalities.map((record) => (
                  <tr
                    key={record.record_id}
                    className={selectedMunicipality?.record_id === record.record_id ? "selected-row" : ""}
                    onClick={() => setSelectedMunicipality(record)}
                  >
                    <td>{record.Municipality}</td>
                    <td>{record.County}</td>
                    <td>{record.primary_electric_utility || "N/A"}</td>
                    <td>{formatNumber(record.sustainability_score, 1)}</td>
                    <td>{formatNumber(record.total_electricity_mwh, 0)}</td>
                    <td>
                      {formatNumber(
                        record.weighted_price_cents_per_kwh ?? record.utility_price_cents_per_kwh,
                        2,
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      <footer className="footer-note panel">
        <strong>Data note:</strong> municipality boundary geometry is not present in the six provided files, so the map
        uses utility territory polygons while municipality-level detail is shown in cards, charts, and the ranking
        table.
      </footer>
    </div>
  );
}
