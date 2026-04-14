import { CircleMarker, GeoJSON, MapContainer, Pane, TileLayer, Tooltip } from "react-leaflet";

function getScoreColor(score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return "#475569";
  // Lower is better.
  if (score <= 40) return "#14b8a6";
  if (score <= 60) return "#f59e0b";
  return "#f97316";
}

function styleFeature(feature, selectedUtility) {
  const label = feature.properties?.LABEL;
  const selected = selectedUtility === "All" || label === selectedUtility;

  return {
    color: selected ? "#d9f99d" : "#334155",
    weight: selected ? 2.2 : 1,
    fillColor: getScoreColor(feature.properties?.average_sustainability_score),
    fillOpacity: selected ? 0.72 : 0.3,
  };
}

export function DashboardMap({ utilities, selectedUtility, dataCenters }) {
  if (!utilities) {
    return <div className="map-fallback">Map data unavailable.</div>;
  }

  return (
    <MapContainer center={[40.15, -74.5]} zoom={8} scrollWheelZoom className="map-frame">
      <Pane name="base" style={{ zIndex: 200 }} />
      <Pane name="overlay" style={{ zIndex: 400 }} />
      <Pane name="markers" style={{ zIndex: 650 }} />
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
              Avg score: ${properties.average_sustainability_score?.toFixed?.(1) ?? "N/A"}<br/>
              Municipalities: ${properties.municipalities_served ?? "N/A"}<br/>
              Data centers: ${properties.data_center_count ?? "N/A"}
            </div>
          `);
        }}
      />

      {(dataCenters || []).map((center) => (
        <CircleMarker
          key={`${center.name}-${center.latitude}-${center.longitude}`}
          pane="markers"
          center={[center.latitude, center.longitude]}
          radius={5}
          pathOptions={{
            color: "#0ea5e9",
            weight: 1,
            fillColor: "#38bdf8",
            fillOpacity: 0.9,
          }}
        >
          <Tooltip direction="top" offset={[0, -6]} opacity={0.95}>
            {center.name}
          </Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
