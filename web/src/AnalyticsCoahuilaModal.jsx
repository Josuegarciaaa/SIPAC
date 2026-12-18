import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, BarChart3, Hash, MapPin, Search } from "lucide-react";
import {
  COAHUILA_MUNICIPALITIES_GEO,
  COAHUILA_NEIGHBORS,
  COAHUILA_REGION_META,
  COAHUILA_VIEWBOX,
} from "./coahuilaMapData.js";

const MEDIA_LABELS = [
  { key: "facebook", label: "Facebook" },
  { key: "web", label: "Web RSS" },
  { key: "x", label: "X" },
  { key: "tiktok", label: "TikTok" },
  { key: "telegram", label: "Telegram" },
  { key: "youtube", label: "YouTube" },
  { key: "reddit", label: "Reddit" },
  { key: "instagram", label: "Instagram" },
];

function heatColor(count, maxCount) {
  if (!count) return "";
  const ratio = count / Math.max(1, maxCount);
  if (ratio >= 0.7) return "#c92a39";
  if (ratio >= 0.35) return "#d97706";
  if (ratio >= 0.12) return "#2563eb";
  return "#1f6f50";
}

export default function AnalyticsCoahuilaModal({
  open,
  onClose,
  stats,
  municipalities = [],
  placeCountMap = {},
  onSelectPlace,
  onSelectRegion,
  onSelectTopic,
}) {
  const [tab, setTab] = useState("map");
  const [mapMode, setMapMode] = useState("heat"); // "heat" | "regions"
  const [hoveredMuni, setHoveredMuni] = useState(null);
  const [hoveredRegion, setHoveredRegion] = useState(null);
  const [muniSearch, setMuniSearch] = useState("");

  const regionMap = useMemo(() => {
    const m = {};
    (stats?.by_region || []).forEach((r) => {
      m[r.region] = Number(r.count || 0);
    });
    return m;
  }, [stats?.by_region]);

  const muniRegionMap = useMemo(() => {
    const m = {};
    COAHUILA_MUNICIPALITIES_GEO.forEach((g) => {
      m[g.name] = g.region;
    });
    return m;
  }, []);

  const maxHubCount = useMemo(() => {
    return Math.max(1, ...COAHUILA_MUNICIPALITIES_GEO.map((h) => placeCountMap[h.name] || 0));
  }, [placeCountMap]);

  const totalStateCount = useMemo(() => {
    return COAHUILA_MUNICIPALITIES_GEO.reduce((acc, g) => acc + (placeCountMap[g.name] || 0), 0);
  }, [placeCountMap]);

  const maxRegCount = useMemo(() => {
    return Math.max(1, ...Object.values(regionMap));
  }, [regionMap]);

  const sortedMunicipalities = useMemo(() => {
    const qNorm = muniSearch.trim().toUpperCase();
    return [...municipalities]
      .map((name) => ({
        name,
        count: placeCountMap[name] || 0,
        region: muniRegionMap[name] || "",
      }))
      .filter((m) => !qNorm || m.name.includes(qNorm) || m.region.toUpperCase().includes(qNorm))
      .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  }, [muniRegionMap, muniSearch, municipalities, placeCountMap]);

  const activeMuniInfo = useMemo(() => {
    if (!hoveredMuni) return null;
    const cnt = placeCountMap[hoveredMuni.name] || 0;
    const pct = totalStateCount > 0 ? ((cnt / totalStateCount) * 100).toFixed(1) : "0.0";
    return { ...hoveredMuni, count: cnt, pct };
  }, [hoveredMuni, placeCountMap, totalStateCount]);

  const regionChartData = useMemo(
    () =>
      (stats?.by_region || []).map((r) => ({
        name: r.region,
        total: Number(r.count || 0),
      })),
    [stats?.by_region]
  );

  const mediaChartData = useMemo(() => {
    const bm = stats?.by_media || {};
    return MEDIA_LABELS.map((m) => ({
      name: m.label,
      notas: Number(bm[m.key] || 0),
    })).filter((x) => x.notas > 0);
  }, [stats?.by_media]);

  const tierChartData = useMemo(() => {
    const t = stats?.tier_counts || {};
    return [
      { name: "Crítico 85+", value: Number(t.critico || 0), color: "#c92a39" },
      { name: "Alto 68-84", value: Number(t.alto || 0), color: "#d97706" },
      { name: "Medio 45-67", value: Number(t.medio || 0), color: "#2563eb" },
      { name: "Bajo/Mín <45", value: Number(t.bajo || 0) + Number(t.minimo || 0), color: "#475569" },
    ].filter((x) => x.value > 0);
  }, [stats?.tier_counts]);

  const hourly24Data = useMemo(() => stats?.hourly_24h || [], [stats?.hourly_24h]);
  const topTopics24h = useMemo(
    () => (stats?.top_topics_24h?.length ? stats.top_topics_24h : stats?.top_topics || []),
    [stats?.top_topics, stats?.top_topics_24h]
  );

  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-head__brand">
            <img src="/img/logo-cibernetica.png" alt="SIPAC Coahuila" className="modal-head__logo" />
            <div>
              <h2>Mapa Territorial y Analítica Operativa · Coahuila</h2>
              <div className="ficha-sub">
                Haz clic en cualquier región o municipio para filtrar el tablero al instante
              </div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <button type="button" className="btn btn-outline btn-compact" onClick={onClose}>
              Cerrar
            </button>
          </div>
        </div>

        <div className="sug-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "map"}
            className={`sug-tab ${tab === "map" ? "active" : ""}`}
            onClick={() => setTab("map")}
          >
            <MapPin size={13} aria-hidden="true" />
            <span>Mapa de Coahuila (38 municipios)</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "charts"}
            className={`sug-tab ${tab === "charts" ? "active" : ""}`}
            onClick={() => setTab("charts")}
          >
            <BarChart3 size={13} aria-hidden="true" />
            <span>Gráficas de Incidencia</span>
          </button>
        </div>

        <div className="modal-body">
          {(stats?.spikes || []).length > 0 && (
            <div className="spike-strip" role="status" style={{ marginBottom: 10 }}>
              <span className="spike-strip__label">Picos 2h:</span>
              {stats.spikes.slice(0, 5).map((sp) => (
                <button
                  key={`${sp.kind}-${sp.label}`}
                  type="button"
                  className="spike-pill"
                  onClick={() => {
                    if (sp.kind === "municipio") onSelectPlace?.(sp.label);
                    else onSelectTopic?.(sp.label);
                    onClose();
                  }}
                  title={`${sp.count_2h} notas en 2h vs promedio ${sp.baseline_2h} (×${sp.ratio})`}
                >
                  <strong>{sp.label}</strong>
                  <span className="mono">{sp.count_2h} · ×{sp.ratio}</span>
                </button>
              ))}
            </div>
          )}
          {tab === "map" ? (
            <div className="coah-map-layout">
              <div className="coah-map-wrap">
                <div className="coah-map-toolbar">
                  <div className="ribbon-seg" role="group" aria-label="Modo de visualización territorial">
                    <button
                      type="button"
                      className={`ribbon-seg__btn ${mapMode === "heat" ? "active" : ""}`}
                      onClick={() => setMapMode("heat")}
                    >
                      Mapa de Calor
                    </button>
                    <button
                      type="button"
                      className={`ribbon-seg__btn ${mapMode === "regions" ? "active" : ""}`}
                      onClick={() => setMapMode("regions")}
                    >
                      Por Regiones
                    </button>
                  </div>

                  <div className="coah-region-pills">
                    {["Sureste", "Laguna", "Centro", "Carbonífera", "Norte"].map((regName) => {
                      const meta = COAHUILA_REGION_META[regName] || { color: "#388bfd", label: regName };
                      const cnt = regionMap[regName] || 0;
                      const isActiveReg = hoveredRegion === regName;
                      return (
                        <button
                          key={regName}
                          type="button"
                          className={`coah-region-pill ${isActiveReg ? "active" : ""}`}
                          onMouseEnter={() => setHoveredRegion(regName)}
                          onMouseLeave={() => setHoveredRegion(null)}
                          onClick={() => {
                            onSelectRegion(regName);
                            onClose();
                          }}
                          title={`Filtrar tablero por Región ${regName} (${cnt} notas)`}
                        >
                          <i style={{ background: meta.color }} aria-hidden="true" />
                          <span>{regName}</span>
                          <span className="mono">{cnt}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <svg
                  viewBox={COAHUILA_VIEWBOX}
                  className="coah-map-svg"
                  role="img"
                  aria-label="Mapa geográfico oficial de Coahuila de Zaragoza (38 municipios INEGI)"
                >
                  {/* Brújula mínima */}
                  <g className="coah-compass" transform="translate(382, 34)">
                    <circle cx="0" cy="0" r="13" />
                    <polygon points="0,-9 3,2 0,0 -3,2" className="coah-compass__needle" />
                    <text x="0" y="-15" textAnchor="middle">N</text>
                  </g>

                  {/* Colindancias geográficas reales */}
                  {COAHUILA_NEIGHBORS.map((nb) => (
                    <text
                      key={nb.label}
                      x={nb.x}
                      y={nb.y}
                      textAnchor="middle"
                      className="coah-neighbor-label mono"
                    >
                      {nb.label}
                    </text>
                  ))}

                  {/* 38 polígonos oficiales INEGI de Coahuila */}
                  <g>
                    {COAHUILA_MUNICIPALITIES_GEO.map((m) => {
                      const cnt = placeCountMap[m.name] || 0;
                      const regColor = COAHUILA_REGION_META[m.region]?.color || "#388bfd";
                      const heat = heatColor(cnt, maxHubCount);
                      const isHovered = hoveredMuni?.name === m.name;
                      const isRegHighlighted = hoveredRegion === m.region;
                      const isDimmed =
                        (hoveredRegion && hoveredRegion !== m.region) ||
                        (hoveredMuni && hoveredMuni.name !== m.name && !hoveredRegion);

                      let fillStyle;
                      let fillOpacity = 1;
                      if (mapMode === "regions") {
                        fillStyle = regColor;
                        fillOpacity = cnt > 0 ? 0.24 + 0.56 * (cnt / maxHubCount) : 0.14;
                        if (isHovered || isRegHighlighted) fillOpacity = Math.min(0.92, fillOpacity + 0.22);
                      } else {
                        fillStyle = heat || undefined;
                        fillOpacity = cnt > 0 ? 0.88 : 1;
                      }

                      return (
                        <path
                          key={m.id}
                          d={m.path}
                          className={`coah-muni-poly ${cnt === 0 && mapMode === "heat" ? "is-empty" : ""} ${
                            isHovered ? "is-hovered" : ""
                          } ${isRegHighlighted ? "is-reg-active" : ""} ${isDimmed ? "is-dimmed" : ""}`}
                          fill={fillStyle}
                          fillOpacity={fillOpacity}
                          onMouseEnter={() => setHoveredMuni(m)}
                          onMouseLeave={() => setHoveredMuni(null)}
                          onClick={() => {
                            onSelectPlace(m.name);
                            onClose();
                          }}
                        >
                          <title>{`${m.name} (${m.region}): ${cnt} notas`}</title>
                        </path>
                      );
                    })}
                  </g>

                  {/* Puntos y etiquetas de cabeceras principales */}
                  <g className="coah-hubs-layer">
                    {COAHUILA_MUNICIPALITIES_GEO.filter((m) => m.showLabel).map((hub) => {
                      const cnt = placeCountMap[hub.name] || 0;
                      const r = cnt > 0 ? 2.8 + Math.min(4.8, (cnt / maxHubCount) * 4.8) : 2.1;
                      const isActive = hoveredMuni?.name === hub.name;
                      return (
                        <g
                          key={`hub-${hub.id}`}
                          className={`coah-hub-node ${isActive ? "active" : ""}`}
                          onMouseEnter={() => setHoveredMuni(hub)}
                          onMouseLeave={() => setHoveredMuni(null)}
                          onClick={() => {
                            onSelectPlace(hub.name);
                            onClose();
                          }}
                        >
                          <circle
                            cx={hub.hubX}
                            cy={hub.hubY}
                            r={isActive ? r + 1.4 : r}
                            className={cnt > 0 ? "coah-hub-dot--active" : "coah-hub-dot--idle"}
                          />
                          <text
                            x={hub.hubX + (hub.labelDx || 0)}
                            y={hub.hubY + (hub.labelDy || -7)}
                            textAnchor="middle"
                            className="coah-hub-text"
                          >
                            {hub.shortLabel}
                          </text>
                        </g>
                      );
                    })}
                  </g>
                </svg>

                <div className="coah-hud-bar mono">
                  {activeMuniInfo ? (
                    <>
                      <span className="coah-hud-bar__title">
                        {activeMuniInfo.name} · {activeMuniInfo.region}
                      </span>
                      <span>
                        <strong>{activeMuniInfo.count}</strong> notas ({activeMuniInfo.pct}%) · Clic para filtrar
                      </span>
                    </>
                  ) : hoveredRegion ? (
                    <>
                      <span className="coah-hud-bar__title">Región {hoveredRegion}</span>
                      <span>
                        <strong>{regionMap[hoveredRegion] || 0}</strong> notas · Clic para filtrar región
                      </span>
                    </>
                  ) : (
                    <>
                      <span className="coah-hud-bar__title">Coahuila de Zaragoza · 38 municipios</span>
                      <span>
                        <strong>{totalStateCount}</strong> notas municipales · Pasa el cursor o haz clic
                      </span>
                    </>
                  )}
                </div>

                {mapMode === "heat" && (
                  <div className="coah-map-legend mono">
                    <span><i style={{ background: "#c92a39" }} /> Muy alta</span>
                    <span><i style={{ background: "#d97706" }} /> Alta</span>
                    <span><i style={{ background: "#2563eb" }} /> Media</span>
                    <span><i style={{ background: "#1f6f50" }} /> Baja</span>
                    <span><i className="legend-empty" /> Sin notas</span>
                  </div>
                )}
              </div>

              <div className="coah-muni-panel">
                <div className="coah-muni-panel__head">
                  <div className="detail-label">Ranking municipal (38)</div>
                  <div className="coah-muni-search">
                    <Search size={12} aria-hidden="true" />
                    <input
                      type="text"
                      value={muniSearch}
                      onChange={(e) => setMuniSearch(e.target.value)}
                      placeholder="Buscar municipio o región..."
                      aria-label="Filtrar lista de municipios"
                    />
                  </div>
                </div>
                <div className="coah-muni-list">
                  {sortedMunicipalities.map((m) => {
                    const barPct = m.count > 0 ? Math.max(4, Math.round((m.count / maxHubCount) * 100)) : 0;
                    const isHov = hoveredMuni?.name === m.name;
                    const geoItem = COAHUILA_MUNICIPALITIES_GEO.find((g) => g.name === m.name);
                    return (
                      <button
                        key={m.name}
                        type="button"
                        className={`coah-muni-row ${isHov ? "is-hovered" : ""}`}
                        onMouseEnter={() => geoItem && setHoveredMuni(geoItem)}
                        onMouseLeave={() => setHoveredMuni(null)}
                        onClick={() => {
                          onSelectPlace(m.name);
                          onClose();
                        }}
                      >
                        <div className="coah-muni-row__top">
                          <span>{m.name}</span>
                          <span className="nav-count mono">{m.count}</span>
                        </div>
                        <div className="coah-muni-bar">
                          <span style={{ width: `${barPct}%` }} />
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <div className="analytics-grid">
              <div className="analytics-card analytics-card--full">
                <div className="analytics-card__head">
                  <div className="detail-label" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Activity size={13} aria-hidden="true" />
                    <span>Pulso del Turno (Últimas 24 horas)</span>
                  </div>
                  <div className="analytics-legend mono">
                    <span><i style={{ background: "#388bfd" }} /> Total capturado</span>
                    <span><i style={{ background: "#c92a39" }} /> Alertas 68+</span>
                  </div>
                </div>
                <div style={{ width: "100%", height: 210 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={hourly24Data} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                      <defs>
                        <linearGradient id="sipacGradTotal" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#388bfd" stopOpacity={0.35} />
                          <stop offset="95%" stopColor="#388bfd" stopOpacity={0.02} />
                        </linearGradient>
                        <linearGradient id="sipacGradHigh" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#c92a39" stopOpacity={0.42} />
                          <stop offset="95%" stopColor="#c92a39" stopOpacity={0.04} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                      <XAxis dataKey="hour" tick={{ fill: "#94a3b8", fontSize: 10 }} interval={2} />
                      <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          background: "#0f172a",
                          border: "1px solid #334155",
                          borderRadius: 4,
                          fontSize: 12,
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="total"
                        name="Notas totales"
                        stroke="#388bfd"
                        strokeWidth={2}
                        fill="url(#sipacGradTotal)"
                      />
                      <Area
                        type="monotone"
                        dataKey="high"
                        name="Alertas 68+"
                        stroke="#c92a39"
                        strokeWidth={2}
                        fill="url(#sipacGradHigh)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="analytics-card">
                <div className="detail-label">Notas por Región de Coahuila</div>
                <div style={{ width: "100%", height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={regionChartData} margin={{ top: 10, right: 10, left: -12, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                      <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          background: "#0f172a",
                          border: "1px solid #334155",
                          borderRadius: 4,
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="total" fill="#388bfd" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="analytics-card">
                <div className="detail-label">Distribución por Nivel de Riesgo</div>
                <div style={{ width: "100%", height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={tierChartData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="50%"
                        innerRadius={44}
                        outerRadius={76}
                        paddingAngle={2}
                      >
                        {tierChartData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          background: "#0f172a",
                          border: "1px solid #334155",
                          borderRadius: 4,
                          fontSize: 12,
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="analytics-card analytics-card--full">
                <div className="detail-label">Cobertura por Plataforma</div>
                <div style={{ width: "100%", height: 210 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={mediaChartData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                      <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          background: "#0f172a",
                          border: "1px solid #334155",
                          borderRadius: 4,
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="notas" fill="#8f1d28" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {topTopics24h.length > 0 && (
                <div className="analytics-card analytics-card--full">
                  <div className="detail-label" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Hash size={13} aria-hidden="true" />
                    <span>Temas y Reglas Más Activos (24h · clic para filtrar)</span>
                  </div>
                  <div className="analytics-topics-cloud">
                    {topTopics24h.map((t) => (
                      <button
                        key={t.topic}
                        type="button"
                        className="analytics-topic-pill"
                        onClick={() => {
                          onSelectTopic?.(t.topic);
                          onClose();
                        }}
                      >
                        <span>#{t.topic}</span>
                        <span className="nav-count mono">{t.count}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
