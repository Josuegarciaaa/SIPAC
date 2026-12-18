import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  Radio,
  Tv,
  X,
} from "lucide-react";

const COAHUILA_REGIONS_ORDER = ["Sureste", "Laguna", "Centro", "Carbonífera", "Norte"];

function formatVwClock(ms) {
  const d = new Date(ms);
  return {
    time: d.toLocaleTimeString("es-MX", { hour12: false }),
    date: d.toLocaleDateString("es-MX", {
      weekday: "short",
      day: "2-digit",
      month: "short",
      year: "numeric",
    }),
  };
}

export default function VideowallMode({
  open,
  items,
  stats,
  onClose,
  onOpenExpediente,
  itemMediaUrl,
  proxyFallbackUrl,
  cleanSourceName,
  stripEmojis,
  formatRelative,
  priorityInfo,
  inferItemMedia,
  MediaIcon,
}) {
  const [idx, setIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [intervalSec, setIntervalSec] = useState(15);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const queue = useMemo(() => {
    const list = Array.isArray(items) ? items : [];
    const prioritized = list.filter(
      (it) => (it.watch_hits || []).length > 0 || (it.score || 0) >= 68
    );
    const chosen = prioritized.length >= 3 ? prioritized : list;
    return chosen.slice(0, 15);
  }, [items]);

  useEffect(() => {
    if (idx >= queue.length && queue.length > 0) {
      setIdx(0);
    }
  }, [idx, queue.length]);

  useEffect(() => {
    if (!open) return;
    const t = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [open]);

  useEffect(() => {
    if (!open || paused || queue.length <= 1) return;
    const id = window.setInterval(() => {
      setIdx((prev) => (prev + 1) % queue.length);
    }, intervalSec * 1000);
    return () => window.clearInterval(id);
  }, [intervalSec, open, paused, queue.length]);

  useEffect(() => {
    const onFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const toggleFullscreen = useCallback(async () => {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen();
      } else {
        await document.exitFullscreen();
      }
    } catch {
      // ignore browser fullscreen denial
    }
  }, []);

  const handleClose = useCallback(async () => {
    if (document.fullscreenElement) {
      try {
        await document.exitFullscreen();
      } catch {
        // ignore
      }
    }
    onClose?.();
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        handleClose();
      } else if (e.key === "ArrowRight" && queue.length > 1) {
        e.preventDefault();
        setIdx((p) => (p + 1) % queue.length);
      } else if (e.key === "ArrowLeft" && queue.length > 1) {
        e.preventDefault();
        setIdx((p) => (p - 1 + queue.length) % queue.length);
      } else if (e.key === " ") {
        e.preventDefault();
        setPaused((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleClose, open, queue.length]);

  if (!open) return null;

  const active = queue[idx] || null;
  const clock = formatVwClock(nowMs);
  const regionMap = Object.fromEntries(
    (stats?.by_region || []).map((r) => [r.region, r.count])
  );
  const activePrio = active ? priorityInfo(active.score) : null;
  const activeMedia = active ? inferItemMedia(active) : "web";
  const activeTs = active ? active.published_at || active.published || active.created_at : "";

  return (
    <div className="vw-root" role="dialog" aria-modal="true" aria-label="Modo Monitor Videowall C4">
      <header className="vw-header">
        <div className="vw-brand">
          <img src="/img/logo-cibernetica.png" alt="Policía Cibernética" className="vw-logo" />
          <img src="/img/logo-policia.png" alt="SSP Coahuila" className="vw-logo" />
          <div>
            <div className="vw-title">
              <Tv size={15} aria-hidden="true" />
              <span>SIPAC COAHUILA · MONITOR VIDEOWALL C4</span>
            </div>
            <div className="vw-sub">
              Policía Cibernética y Estatal · Coahuila de Zaragoza
            </div>
          </div>
        </div>

        <div className="vw-clock-box">
          <span className="vw-clock-time mono">{clock.time}</span>
          <span className="vw-clock-date">{clock.date}</span>
        </div>

        <div className="vw-controls">
          <span className="vw-live-pill">
            <Radio size={12} className={stats?.auto_scan?.running ? "spin" : ""} aria-hidden="true" />
            <span>{stats?.auto_scan?.running ? "ESCANEANDO" : "EN VIVO"}</span>
          </span>

          <select
            className="vw-select"
            value={intervalSec}
            onChange={(e) => setIntervalSec(Number(e.target.value))}
            aria-label="Velocidad de rotación"
          >
            <option value={10}>Rotar 10s</option>
            <option value={15}>Rotar 15s</option>
            <option value={25}>Rotar 25s</option>
          </select>

          <button
            type="button"
            className="btn btn-outline btn-compact"
            onClick={() => setPaused((p) => !p)}
            title={paused ? "Reanudar rotación (Espacio)" : "Pausar rotación (Espacio)"}
          >
            {paused ? <Play size={13} aria-hidden="true" /> : <Pause size={13} aria-hidden="true" />}
            <span>{paused ? "Reanudar" : "Pausar"}</span>
          </button>

          <button
            type="button"
            className="btn btn-outline btn-compact"
            onClick={toggleFullscreen}
            title="Pantalla completa en monitor / TV"
          >
            {isFullscreen ? <Minimize2 size={13} aria-hidden="true" /> : <Maximize2 size={13} aria-hidden="true" />}
            <span>{isFullscreen ? "Ventana" : "Pantalla completa"}</span>
          </button>

          <button
            type="button"
            className="btn btn-primary btn-compact"
            onClick={handleClose}
            title="Salir del Modo Monitor (Esc)"
          >
            <X size={13} aria-hidden="true" />
            <span>Salir</span>
          </button>
        </div>
      </header>

      <div className="vw-stage">
        <section className="vw-hero">
          {!active ? (
            <div className="vw-empty">
              No hay alertas disponibles en la vista actual para proyectar.
            </div>
          ) : (
            <>
              <div
                className="vw-hero__media"
                onClick={() => onOpenExpediente?.(active)}
                title="Clic para abrir expediente"
              >
                <img
                  src={itemMediaUrl(active.uid)}
                  alt={stripEmojis(active.title)}
                  onError={(e) => {
                    if (!e.currentTarget.dataset.fb && active.image) {
                      e.currentTarget.dataset.fb = "1";
                      e.currentTarget.src = proxyFallbackUrl(active.image);
                    }
                  }}
                />
                <div className="vw-hero__scrim" />
                <div className="vw-hero__badges-top">
                  <span className="vw-place-badge">{active.place || "COAHUILA"}</span>
                  {(active.watch_hits || []).length > 0 && (
                    <span className="watch-badge">
                      <Crosshair size={11} aria-hidden="true" />
                      <span>VIGILANCIA: {active.watch_hits.join(", ")}</span>
                    </span>
                  )}
                  <span className={`vw-score-stamp ${activePrio.tone} mono`}>
                    {activePrio.label} · {active.score}
                  </span>
                </div>
                <div className="vw-hero__overlay-meta">
                  <span className="vw-source-chip">
                    <MediaIcon media={activeMedia} size={12} />
                    <span>{cleanSourceName(active.source)}</span>
                  </span>
                  <span className="vw-time-chip mono">{formatRelative(activeTs)}</span>
                </div>
              </div>

              {!paused && queue.length > 1 && (
                <div
                  key={`${active.uid}-${intervalSec}`}
                  className="vw-countdown"
                  style={{ animationDuration: `${intervalSec}s` }}
                />
              )}

              <div className="vw-hero__body">
                <div className="vw-hero__kicker">
                  <span>{active.axis || "Estatal"}</span>
                  {active.scope && <span>· Alcance: {active.scope}</span>}
                  {(active.corroborated_count || 1) >= 2 && (
                    <span className="kicker-corro">×{active.corroborated_count} medios</span>
                  )}
                  <span className="mono" style={{ marginLeft: "auto" }}>
                    Alerta {idx + 1} de {queue.length}
                  </span>
                </div>

                <h2
                  className="vw-hero__title"
                  onClick={() => onOpenExpediente?.(active)}
                >
                  {stripEmojis(active.title)}
                </h2>

                {(active.ai_reason || stripEmojis(active.summary)) && (
                  <p className="vw-hero__desc">
                    {active.ai_reason || stripEmojis(active.summary)}
                  </p>
                )}

                <div className="vw-hero__foot">
                  <div className="vw-hero__arrows">
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      disabled={queue.length <= 1}
                      onClick={() => setIdx((p) => (p - 1 + queue.length) % queue.length)}
                    >
                      <ChevronLeft size={14} aria-hidden="true" />
                      <span>Anterior</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      disabled={queue.length <= 1}
                      onClick={() => setIdx((p) => (p + 1) % queue.length)}
                    >
                      <span>Siguiente</span>
                      <ChevronRight size={14} aria-hidden="true" />
                    </button>
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary btn-compact"
                    onClick={() => onOpenExpediente?.(active)}
                  >
                    Abrir Expediente Completo
                  </button>
                </div>
              </div>
            </>
          )}
        </section>

        <aside className="vw-sidebar">
          <div className="vw-panel">
            <div className="vw-panel__head">Regiones de Coahuila</div>
            <div className="vw-regions">
              {COAHUILA_REGIONS_ORDER.map((reg) => (
                <div key={reg} className="vw-region-card">
                  <span>{reg}</span>
                  <strong className="mono">{regionMap[reg] || 0}</strong>
                </div>
              ))}
            </div>
          </div>

          <div className="vw-panel vw-panel--grow">
            <div className="vw-panel__head">
              <span>Cola de Alertas Prioritarias</span>
              <span className="mono">{queue.length}</span>
            </div>
            <div className="vw-queue">
              {queue.slice(0, 8).map((qItem, qIdx) => {
                const qPrio = priorityInfo(qItem.score);
                return (
                  <button
                    key={qItem.uid}
                    type="button"
                    className={`vw-queue-item ${qIdx === idx ? "active" : ""}`}
                    onClick={() => setIdx(qIdx)}
                  >
                    <span className={`exp-related-score ${qPrio.tone} mono`}>
                      {qItem.score}
                    </span>
                    <div className="vw-queue-item__copy">
                      <div className="vw-queue-item__meta">
                        <span>{qItem.place || "COAHUILA"}</span>
                        {(qItem.watch_hits || []).length > 0 && (
                          <span className="vw-mini-watch">VIGILANCIA</span>
                        )}
                      </div>
                      <div className="vw-queue-item__title">{stripEmojis(qItem.title)}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </aside>
      </div>

      <footer className="vw-ticker">
        <div className="vw-ticker__stat">
          <span>Notas totales:</span>
          <strong className="mono">{stats?.total || 0}</strong>
        </div>
        <div className="vw-ticker__stat vw-ticker__stat--crit">
          <span>Críticas 85+:</span>
          <strong className="mono">{stats?.critical_count || 0}</strong>
        </div>
        <div className="vw-ticker__stat">
          <span>Enviadas WA:</span>
          <strong className="mono">{stats?.dispatched_count || 0}</strong>
        </div>
        <div className="vw-ticker__stat">
          <span>Vigilancia activa:</span>
          <strong className="mono">{stats?.watch_terms_count || 0}</strong>
        </div>
        <div className="vw-ticker__stat">
          <span>Motor RSSHub:</span>
          <strong className="mono">{stats?.rsshub?.ok ? "ACTIVO :18120" : "DESCONECTADO"}</strong>
        </div>
      </footer>
    </div>
  );
}
