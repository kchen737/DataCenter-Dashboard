import { GeoJSON, MapContainer, Pane, TileLayer } from "react-leaflet";

function getScoreColor(score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return "#475569";
  if (score >= 60) return "#14b8a6";
  if (score >= 40) return "#f59e0b";
  return "#f97316";
}

function styleFeature(feature, selectedUtility) {
  const label = feature.properties?.LABEL;
  const selected = selectedUtility === "All" || label === selectedUtility;

  return {
    color: selected ? "#d9f99d" : "#334155",
    weight: selected ? 2.2 : 1,
    fillColor: getScoreColor(feature.properties?.average_composite_electricity_score),
    fillOpacity: selected ? 0.72 : 0.3,
  };
}

export function DashboardMap({ utilities, selectedUtility }) {
  if (!utilities) {
    return <div className="map-fallback">Map data unavailable.</div>;
  }

  return (
    <MapContainer center={[40.15, -74.5]} zoom={8} scrollWheelZoom className="map-frame">
      <Pane name="base" style={{ zIndex: 200 }} />
      <Pane name="overlay" style={{ zIndex: 400 }} />
      <TileLayer
        pane="base"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <GeoJSON
        key={selectedUtility}
        pane="overlay"
        data={utilities}
        style={(feature) => styleFeature(feature, selectedUtility)}
        onEachFeature={(feature, layer) => {
          const properties = feature.properties ?? {};
          layer.bindTooltip(`
            <div style="min-width: 180px">
              <strong>${properties.NAME || properties.LABEL || "Utility"}</strong><br/>
              Score: ${properties.average_composite_electricity_score?.toFixed?.(1) ?? "N/A"}<br/>
              Municipalities: ${properties.municipalities_served ?? "N/A"}<br/>
              Carbon intensity: ${properties.carbon_intensity_mtco2e_per_mwh?.toFixed?.(3) ?? "N/A"}
            </div>
          `);
        }}
      />
    </MapContainer>
  );
}
