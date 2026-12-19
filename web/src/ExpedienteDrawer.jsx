import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  Pin,
  RefreshCw,
  Save,
  SlidersHorizontal,
  Trash2,
  X,
  ZoomIn,
} from "lucide-react";
import { FaWhatsapp } from "react-icons/fa6";

export default function ExpedienteDrawer({
  item,
  items,
  onClose,
  onSelectItem,
  onMarkStatus,
  onTogglePin,
  onAdjustScore,
  onReevaluate,
  onSaveNote,
  onCopyImage,
  onCopyText,
  onSendWa,
  onFilterPlace,
  onFilterSource,
  onFilterTopic,
  buildWhatsAppLine,
  itemMediaUrl,
  itemPngUrl,
  proxyFallbackUrl,
  safeExternalUrl,
  cleanSourceName,
  stripEmojis,
  formatDate,
  formatRelative,
  priorityInfo,
  axisTagClass,
  scopeTagClass,
  inferItemMedia,
  MediaIcon,
  BREAKDOWN_META,
  writeTextUniversal,
  waLabel,
}) {
  const [wideMode, setWideMode] = useState(false);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [waDraft, setWaDraft] = useState("");
  const [noteDraft, setNoteDraft] = useState("");
  const [noteSaving, setNoteSaving] = useState(false);
  const [noteFeedback, setNoteFeedback] = useState("");
  const [copiedKey, setCopiedKey] = useState("");
  const [scoreDraft, setScoreDraft] = useState(0);
  const [scoreBusy, setScoreBusy] = useState(false);
  const [reevalBusy, setReevalBusy] = useState(false);

  useEffect(() => {
    if (!item) return;
    setWaDraft(buildWhatsAppLine(item));
    setNoteDraft(item.operator_note || "");
    setScoreDraft(Number(item.score || 0));
    setNoteFeedback("");
    setLightboxOpen(false);
    setCopiedKey("");
  }, [buildWhatsAppLine, item?.uid]);

  useEffect(() => {
    if (item) {
      setScoreDraft(Number(item.score || 0));
    }
  }, [item?.score, item?.uid]);

  useEffect(() => {
    if (item) {
      setNoteDraft(item.operator_note || "");
    }
  }, [item?.operator_note, item?.uid]);

  const { currentIdx, prevItem, nextItem } = useMemo(() => {
    if (!item || !Array.isArray(items) || items.length === 0) {
      return { currentIdx: -1, prevItem: null, nextItem: null };
    }
    const idx = items.findIndex((it) => it.uid === item.uid);
    return {
      currentIdx: idx,
      prevItem: idx > 0 ? items[idx - 1] : null,
      nextItem: idx >= 0 && idx < items.length - 1 ? items[idx + 1] : null,
    };
  }, [item, items]);

  const relatedPlaceItems = useMemo(() => {
    if (!item || !item.place || !Array.isArray(items)) return [];
    const targetPlace = String(item.place).toUpperCase();
    return items
      .filter((it) => it.uid !== item.uid && String(it.place || "").toUpperCase() === targetPlace)
      .slice(0, 4);
  }, [item, items]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e) => {
      if (e.key === "Escape" && lightboxOpen) {
        e.preventDefault();
        e.stopPropagation();
        setLightboxOpen(false);
        return;
      }
      if (lightboxOpen) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "ArrowLeft" && prevItem) {
        e.preventDefault();
        onSelectItem?.(prevItem);
      } else if (e.key === "ArrowRight" && nextItem) {
        e.preventDefault();
        onSelectItem?.(nextItem);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [item, lightboxOpen, nextItem, onSelectItem, prevItem]);

  const flashCopied = useCallback((key) => {
    setCopiedKey(key);
    window.setTimeout(() => {
      setCopiedKey((prev) => (prev === key ? "" : prev));
    }, 1800);
  }, []);

  const handleSaveOperatorNote = useCallback(async () => {
    if (!item || !onSaveNote) return;
    setNoteSaving(true);
    setNoteFeedback("");
    const res = await onSaveNote(item.uid, noteDraft);
    setNoteSaving(false);
    setNoteFeedback(res?.ok ? "Nota guardada en bitácora" : "No se pudo guardar");
    if (res?.ok) {
      window.setTimeout(() => setNoteFeedback(""), 2200);
    }
  }, [item, noteDraft, onSaveNote]);

  const handleCopyFullDossier = useCallback(async () => {
    if (!item) return;
    const prio = priorityInfo(item.score);
    const ts = item.published_at || item.published || item.created_at;
    const lines = [
      `EXPEDIENTE SIPAC · #${item.uid.slice(0, 6).toUpperCase()}`,
      `Nivel: ${prio.label} (${item.score}/100) | Eje: ${item.axis || "Estatal"} | Lugar: ${item.place || "COAHUILA"}`,
      `Fuente: ${cleanSourceName(item.source)} | Fecha: ${formatDate(ts)}`,
      `Título: ${stripEmojis(item.title)}`,
    ];
    if (item.ai_reason) lines.push(`Síntesis: ${item.ai_reason}`);
    if (stripEmojis(item.summary)) lines.push(`Texto: ${stripEmojis(item.summary)}`);
    if (noteDraft.trim()) lines.push(`Bitácora guardia: ${noteDraft.trim()}`);
    if (item.url) lines.push(`Enlace: ${item.url}`);
    await writeTextUniversal(lines.join("\n"));
    flashCopied("dossier");
  }, [cleanSourceName, flashCopied, formatDate, item, noteDraft, priorityInfo, stripEmojis, writeTextUniversal]);

  if (!item) return null;

  const prio = priorityInfo(item.score);
  const ts = item.published_at || item.published || item.created_at;
  const itemMedia = inferItemMedia(item);
  const folio = `SIPAC-${item.uid.slice(0, 6).toUpperCase()}`;
  const isReviewed = item.status === "reviewed";
  const isDispatched = item.status === "dispatched";
  const isDismissed = item.status === "dismissed";
  const isPinned = Boolean(item.pinned);
  const cleanTitle = stripEmojis(item.title);
  const cleanSummary = stripEmojis(item.summary);
  const cleanSrc = cleanSourceName(item.source);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside
        className={`drawer-panel ${wideMode ? "drawer-panel--wide" : ""}`}
        role="dialog"
        aria-label="Expediente multicriterio"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-head exp-head">
          <div className="modal-head__brand">
            <img
              src="/img/logo-cibernetica.png"
              alt="Policía Cibernética"
              className="modal-head__logo"
            />
            <div>
              <div className="exp-head__row">
                <span className={`exp-prio-pill ${prio.tone}`}>
                  {prio.label} · {item.score}/100
                  {typeof item.effective_score === "number" && item.effective_score !== item.score
                    ? ` (Hoy: ${item.effective_score})`
                    : ""}
                </span>
                <span className="exp-folio mono">#{folio}</span>
                {isPinned && <span className="exp-st-pill exp-st-pill--pin">Fijada</span>}
                {isDispatched && <span className="exp-st-pill exp-st-pill--wa">Enviada WA</span>}
                {isReviewed && <span className="exp-st-pill exp-st-pill--rev">Revisada</span>}
                {isDismissed && <span className="exp-st-pill exp-st-pill--dis">Descartada</span>}
                {item.handled_by && (
                  <span className="exp-st-pill exp-st-pill--op" title="Último operador en atender esta nota">
                    Atendido por: {item.handled_by}
                  </span>
                )}
              </div>
              <div className="ficha-sub">
                {item.place || "COAHUILA"} · {cleanSrc} · {formatRelative(ts)}
              </div>
            </div>
          </div>

          <div className="exp-nav-group">
            <div className="exp-pager" role="group" aria-label="Navegar entre expedientes">
              <button
                type="button"
                className="btn btn-outline btn-compact"
                disabled={!prevItem}
                onClick={() => prevItem && onSelectItem?.(prevItem)}
                title="Expediente anterior (Flecha izquierda)"
                aria-label="Anterior"
              >
                <ChevronLeft size={14} aria-hidden="true" />
              </button>
              <span className="exp-pager__idx mono">
                {currentIdx >= 0 ? `${currentIdx + 1}/${items.length}` : "—"}
              </span>
              <button
                type="button"
                className="btn btn-outline btn-compact"
                disabled={!nextItem}
                onClick={() => nextItem && onSelectItem?.(nextItem)}
                title="Siguiente expediente (Flecha derecha)"
                aria-label="Siguiente"
              >
                <ChevronRight size={14} aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={() => setWideMode((p) => !p)}
              title={wideMode ? "Ancho estándar" : "Ampliar expediente"}
              aria-label={wideMode ? "Ancho estándar" : "Ampliar expediente"}
            >
              {wideMode ? <Minimize2 size={13} aria-hidden="true" /> : <Maximize2 size={13} aria-hidden="true" />}
            </button>

            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={onClose}
              title="Cerrar expediente (Esc)"
            >
              <X size={13} aria-hidden="true" />
              <span>Cerrar</span>
            </button>
          </div>
        </div>

        <div className="drawer-body exp-body">
          <div className="exp-hero">
            <div className="exp-hero__media-wrap" onClick={() => setLightboxOpen(true)}>
              <img
                className="exp-hero__img"
                src={itemMediaUrl(item.uid)}
                alt={cleanTitle}
                onError={(e) => {
                  if (!e.currentTarget.dataset.fb && item.image) {
                    e.currentTarget.dataset.fb = "1";
                    e.currentTarget.src = proxyFallbackUrl(item.image);
                  }
                }}
              />
              <button
                type="button"
                className="exp-zoom-chip"
                onClick={(e) => {
                  e.stopPropagation();
                  setLightboxOpen(true);
                }}
              >
                <ZoomIn size={12} aria-hidden="true" />
                <span>Ampliar evidencia</span>
              </button>
            </div>

            <div className="exp-hero__bar">
              <div className="exp-meta-strip">
                <button
                  type="button"
                  className="tag tag-place tag--clickable"
                  onClick={() => onFilterPlace?.(item.place || "COAHUILA")}
                  title="Filtrar tablero por este municipio"
                >
                  {item.place || "COAHUILA"}
                </button>
                {(item.watch_hits || []).length > 0 && (
                  <span
                    className="watch-badge"
                    title={`Coincide con Vigilancia Especial: ${item.watch_hits.join(", ")}`}
                  >
                    VIGILANCIA: {item.watch_hits[0]}
                  </span>
                )}
                <span className={axisTagClass(item.axis)}>{item.axis || "Estatal"}</span>
                {item.scope && (
                  <span className={scopeTagClass(item.scope)}>Alcance: {item.scope}</span>
                )}
                <button
                  type="button"
                  className="tag tag-fb tag--clickable"
                  onClick={() => onFilterSource?.(item.source)}
                  title="Filtrar tablero por esta fuente"
                  style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
                >
                  <MediaIcon media={itemMedia} size={10} />
                  <span>{cleanSrc}</span>
                </button>
                {(item.corroborated_count || 1) >= 2 && (
                  <span className="kicker-corro">×{item.corroborated_count} medios</span>
                )}
                {item.corroborated_states?.length >= 2 && (
                  <span className="kicker-states">×{item.corroborated_states.length} estados</span>
                )}
                {(item.cluster_lifecycle_label || (item.lifecycle_stage === "resolved_closed" ? item.lifecycle_label : "")) && (
                  <span
                    className="exp-st-pill exp-st-pill--rev"
                    title="Estado de evolución del suceso en cobertura"
                  >
                    {item.cluster_lifecycle_label || item.lifecycle_label}
                  </span>
                )}
                {item.pattern_72h?.label && (
                  <span
                    className="exp-st-pill exp-st-pill--pin"
                    title={`Patrón reincidente detectado en ${item.pattern_72h.clusters} sucesos distintos / ${item.pattern_72h.sources} fuentes en 72h`}
                  >
                    {item.pattern_72h.label}
                  </span>
                )}
              </div>

              <div className="exp-hero__tools">
                <button
                  type="button"
                  className={`btn btn-outline btn-compact ${isPinned ? "is-pinned" : ""}`}
                  onClick={() => onTogglePin?.(item.uid, isPinned)}
                  title={isPinned ? "Quitar de seguimiento fijado (P)" : "Fijar nota en seguimiento (P)"}
                >
                  <Pin size={12} aria-hidden="true" />
                  <span>{isPinned ? "Fijada" : "Fijar"}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-compact"
                  onClick={() => {
                    onCopyImage?.(item);
                    flashCopied("foto");
                  }}
                >
                  {copiedKey === "foto" ? <Check size={12} aria-hidden="true" /> : <ImageIcon size={12} aria-hidden="true" />}
                  <span>{copiedKey === "foto" ? "Foto copiada" : "Copiar foto"}</span>
                </button>
                <a
                  className="btn btn-outline btn-compact"
                  href={itemPngUrl(item.uid)}
                  download={`${folio}.png`}
                >
                  <Download size={12} aria-hidden="true" />
                  <span>PNG</span>
                </a>
                <a
                  className="btn btn-outline btn-compact"
                  href={safeExternalUrl(item.url)}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <ExternalLink size={12} aria-hidden="true" />
                  <span>Original</span>
                </a>
              </div>
            </div>
          </div>

          <div className="exp-grid">
            <div className="exp-col">
              <div className="ficha-block" style={{ margin: 0 }}>
                <div className="ficha-label">
                  <span>Contenido completo del suceso</span>
                  <span className="mono">{formatDate(ts)}</span>
                </div>
                <h3 className="exp-article-title">{cleanTitle}</h3>
                {cleanSummary ? (
                  <p className="exp-article-summary">{cleanSummary}</p>
                ) : (
                  item.cluster_summary && (
                    <div className="reason-line" style={{ marginTop: 6 }}>
                      <span className="reason-pill">Contexto clúster</span>
                      <span>{stripEmojis(item.cluster_summary)}</span>
                    </div>
                  )
                )}
                {item.ai_reason && (
                  <div className="reason-line">
                    <span className="reason-pill">Dictamen</span>
                    <span>{item.ai_reason}</span>
                  </div>
                )}
                {(item.matched || []).length > 0 && (
                  <div className="meta-foot-tags" style={{ marginTop: 8 }}>
                    {item.matched.map((topic) => (
                      <button
                        key={topic}
                        type="button"
                        className="topic-inline"
                        onClick={() => onFilterTopic?.(topic)}
                        title={`Filtrar tablero por #${topic}`}
                      >
                        #{topic}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {(item.corroborated_sources || []).length > 0 && (
                <div className="ficha-block" style={{ margin: 0 }}>
                  <div className="ficha-label">
                    <span>Confirmado en otros medios ({item.corroborated_sources.length})</span>
                  </div>
                  <div className="sibling-list">
                    {item.corroborated_sources.map((sib) => (
                      <a
                        key={sib.uid}
                        className="sibling-link"
                        href={safeExternalUrl(sib.url)}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        <span>{cleanSourceName(sib.source)}</span>
                        <span className="mono">
                          Score {sib.score} · {formatRelative(sib.published_at)} ↗
                        </span>
                      </a>
                    ))}
                  </div>
                </div>
              )}

              {relatedPlaceItems.length > 0 && (
                <div className="ficha-block" style={{ margin: 0 }}>
                  <div className="ficha-label">
                    <span>Otros sucesos en {item.place}</span>
                    <span className="mono">{relatedPlaceItems.length} recientes</span>
                  </div>
                  <div className="exp-related-list">
                    {relatedPlaceItems.map((rel) => (
                      <button
                        key={rel.uid}
                        type="button"
                        className="exp-related-btn"
                        onClick={() => onSelectItem?.(rel)}
                      >
                        <span className={`exp-related-score ${priorityInfo(rel.score).tone} mono`}>
                          {rel.score}
                        </span>
                        <span className="exp-related-title">{stripEmojis(rel.title)}</span>
                        <span className="exp-related-meta mono">{formatRelative(rel.published_at || rel.created_at)}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="exp-col">
              <div className="ficha-block" style={{ margin: 0 }}>
                <div className="ficha-label">
                  <span>Evaluación multicriterio (5 ejes)</span>
                  <span className="mono">{item.score} / 100 pts</span>
                </div>
                <div className="breakdown-grid">
                  {BREAKDOWN_META.map((dim) => {
                    const val = Number(item.breakdown?.[dim.key] ?? 0);
                    const pct = Math.max(0, Math.min(100, Math.round((val / dim.max) * 100)));
                    return (
                      <div key={dim.key} className="breakdown-row">
                        <div className="breakdown-row__head">
                          <span>{dim.label}</span>
                          <span className="mono">
                            {val} / {dim.max}
                          </span>
                        </div>
                        <div className="breakdown-track">
                          <div className={`breakdown-fill ${dim.cls}`} style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
                {item.criteria?.length > 0 && (
                  <div className="criteria-row" style={{ marginTop: "10px" }}>
                    {item.criteria.map((c) => (
                      <span key={c} className="criteria-pill">
                        {c}
                      </span>
                    ))}
                  </div>
                )}

                <div className="exp-tactical-bar">
                  <div className="exp-tactical-bar__head">
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                      <SlidersHorizontal size={12} aria-hidden="true" />
                      <span>Ajuste táctico de guardia</span>
                    </span>
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      disabled={reevalBusy || !onReevaluate}
                      onClick={async () => {
                        if (!onReevaluate) return;
                        setReevalBusy(true);
                        try {
                          await onReevaluate(item.uid);
                        } finally {
                          setReevalBusy(false);
                        }
                      }}
                      title="Recalcular score y dictamen con Gemini / Motor v6"
                    >
                      <RefreshCw size={11} className={reevalBusy ? "spin" : ""} aria-hidden="true" />
                      <span>{reevalBusy ? "Evaluando..." : "Re-evaluar IA"}</span>
                    </button>
                  </div>
                  <div className="exp-tactical-presets">
                    {[
                      { label: "Crítico 92", score: 92 },
                      { label: "Alto 75", score: 75 },
                      { label: "Medio 55", score: 55 },
                      { label: "Bajo 28", score: 28 },
                    ].map((preset) => (
                      <button
                        key={preset.score}
                        type="button"
                        className={`btn btn-outline btn-compact ${Number(item.score) === preset.score ? "active" : ""}`}
                        disabled={scoreBusy || !onAdjustScore}
                        onClick={async () => {
                          if (!onAdjustScore) return;
                          setScoreDraft(preset.score);
                          setScoreBusy(true);
                          try {
                            await onAdjustScore(item.uid, preset.score);
                          } finally {
                            setScoreBusy(false);
                          }
                        }}
                      >
                        {preset.label}
                      </button>
                    ))}
                    <form
                      className="exp-tactical-custom"
                      onSubmit={async (e) => {
                        e.preventDefault();
                        if (!onAdjustScore) return;
                        const clamped = Math.max(0, Math.min(100, Number(scoreDraft) || 0));
                        setScoreBusy(true);
                        try {
                          await onAdjustScore(item.uid, clamped);
                        } finally {
                          setScoreBusy(false);
                        }
                      }}
                    >
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={scoreDraft}
                        onChange={(e) => setScoreDraft(e.target.value)}
                        aria-label="Score manual"
                        className="exp-tactical-input mono"
                      />
                      <button
                        type="submit"
                        className="btn btn-primary btn-compact"
                        disabled={scoreBusy || !onAdjustScore}
                      >
                        Aplicar
                      </button>
                    </form>
                  </div>
                </div>
              </div>

              <div className="ficha-block exp-wa-box" style={{ margin: 0 }}>
                <div className="ficha-label">
                  <span>Despacho rápido WhatsApp ({waLabel})</span>
                  <span className="mono">Editable</span>
                </div>
                <textarea
                  className="exp-textarea"
                  rows={3}
                  value={waDraft}
                  onChange={(e) => setWaDraft(e.target.value)}
                />
                {item.url && (
                  <div className="exp-wa-url mono" title={item.url}>
                    {item.url}
                  </div>
                )}
                <div className="exp-wa-actions">
                  <button
                    type="button"
                    className="btn btn-outline btn-compact"
                    onClick={async () => {
                      await onCopyText?.(item, waDraft);
                      flashCopied("watext");
                    }}
                  >
                    {copiedKey === "watext" ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                    <span>{copiedKey === "watext" ? "Texto copiado" : "Copiar texto + link"}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-wa btn-compact"
                    onClick={() => onSendWa?.(item, waDraft)}
                  >
                    <FaWhatsapp size={13} aria-hidden="true" />
                    <span>Enviar a {waLabel} ↗</span>
                  </button>
                </div>
              </div>

              <div className="ficha-block exp-note-box" style={{ margin: 0 }}>
                <div className="ficha-label">
                  <span>Bitácora interna de guardia</span>
                  <span className="mono">Se guarda en SIPAC</span>
                </div>
                <textarea
                  className="exp-textarea"
                  rows={3}
                  placeholder="Anota folio C4, seguimiento, unidad asignada o verificación..."
                  value={noteDraft}
                  onChange={(e) => setNoteDraft(e.target.value)}
                />
                <div className="exp-note-foot">
                  <span className="exp-note-status">{noteFeedback}</span>
                  <button
                    type="button"
                    className="btn btn-primary btn-compact"
                    disabled={noteSaving}
                    onClick={handleSaveOperatorNote}
                  >
                    <Save size={12} aria-hidden="true" />
                    <span>{noteSaving ? "Guardando..." : "Guardar nota"}</span>
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="drawer-foot">
          <button
            type="button"
            className={`btn btn-outline btn-compact ${isReviewed ? "is-reviewed" : ""}`}
            onClick={() => onMarkStatus?.(item.uid, isReviewed ? "detected" : "reviewed")}
          >
            <CheckCircle2 size={13} aria-hidden="true" />
            <span>{isReviewed ? "Quitar revisada" : "Revisada (R)"}</span>
          </button>
          <button
            type="button"
            className="btn btn-outline btn-compact"
            onClick={() => onMarkStatus?.(item.uid, isDispatched ? "detected" : "dispatched")}
          >
            <span>{isDispatched ? "Quitar Enviada WA" : "Marcar Enviada WA"}</span>
          </button>
          <button
            type="button"
            className="btn btn-outline btn-compact"
            onClick={() => onMarkStatus?.(item.uid, isDismissed ? "detected" : "dismissed")}
            title="Marcar como ruido o restaurar"
          >
            <Trash2 size={12} aria-hidden="true" />
            <span>{isDismissed ? "Restaurar" : "Descartar"}</span>
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-compact"
            onClick={handleCopyFullDossier}
          >
            {copiedKey === "dossier" ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
            <span>{copiedKey === "dossier" ? "Expediente copiado" : "Copiar expediente"}</span>
          </button>
          <button
            type="button"
            className="btn btn-wa btn-compact"
            onClick={() => onSendWa?.(item, waDraft)}
          >
            <FaWhatsapp size={13} aria-hidden="true" />
            <span>Enviar WA ↗</span>
          </button>
        </div>
      </aside>

      {lightboxOpen && (
        <div
          className="exp-lightbox"
          role="dialog"
          aria-label="Evidencia ampliada"
          onClick={(e) => {
            e.stopPropagation();
            setLightboxOpen(false);
          }}
        >
          <button
            type="button"
            className="exp-lightbox__close"
            onClick={() => setLightboxOpen(false)}
            aria-label="Cerrar zoom"
          >
            <X size={18} aria-hidden="true" />
          </button>
          <img
            src={itemMediaUrl(item.uid)}
            alt={cleanTitle}
            onClick={(e) => e.stopPropagation()}
            onError={(e) => {
              if (!e.currentTarget.dataset.fb && item.image) {
                e.currentTarget.dataset.fb = "1";
                e.currentTarget.src = proxyFallbackUrl(item.image);
              }
            }}
          />
          <div className="exp-lightbox__caption">{cleanTitle}</div>
        </div>
      )}
    </div>
  );
}
