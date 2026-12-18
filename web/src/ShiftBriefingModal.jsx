import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, ClipboardList, Copy, RefreshCw, X } from "lucide-react";
import { FaWhatsapp } from "react-icons/fa6";
import { toast } from "sonner";

const SHIFT_LABEL_KEY = "sipac_shift_label_v1";

function loadShiftLabel() {
  try {
    return localStorage.getItem(SHIFT_LABEL_KEY) || "";
  } catch {
    return "";
  }
}

export default function ShiftBriefingModal({
  open,
  onClose,
  apiFetch,
  stats,
  waConfig,
  writeTextUniversal,
  triggerWhatsAppUrl,
  buildWhatsAppSendUrl,
  stripEmojis,
  cleanSourceName,
  formatDate,
}) {
  const [windowMode, setWindowMode] = useState("8"); // "4" | "8" | "12" | "24" | "pinned"
  const [minThreshold, setMinThreshold] = useState(68); // 85 | 68 | 45
  const [includeUrls, setIncludeUrls] = useState(true);
  const [includeNotes, setIncludeNotes] = useState(true);
  const [shiftLabel, setShiftLabel] = useState(loadShiftLabel);
  const [rawItems, setRawItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [draftText, setDraftText] = useState("");
  const [copied, setCopied] = useState(false);
  const [sendingWa, setSendingWa] = useState(false);

  const loadBriefingItems = useCallback(async () => {
    if (!open) return;
    setLoading(true);
    setError("");
    try {
      const p = new URLSearchParams({
        limit: "240",
        has_image: "true",
        sort: "impact",
      });
      if (windowMode === "pinned") {
        p.set("only_pinned", "true");
        p.set("min_score", "0");
      } else {
        p.set("hours", windowMode);
        p.set("min_score", String(minThreshold));
      }
      const res = await apiFetch(`/api/items?${p.toString()}`);
      if (!res.ok) {
        throw new Error("No se pudieron cargar las novedades del turno");
      }
      const data = await res.json();
      setRawItems(data.items || []);
    } catch (err) {
      setError(err.message || "Error consultando novedades");
      setRawItems([]);
    } finally {
      setLoading(false);
    }
  }, [apiFetch, minThreshold, open, windowMode]);

  useEffect(() => {
    if (open) {
      loadBriefingItems();
    }
  }, [loadBriefingItems, open]);

  const handleShiftLabelChange = (val) => {
    setShiftLabel(val);
    try {
      localStorage.setItem(SHIFT_LABEL_KEY, val);
    } catch {
      // ignore storage error
    }
  };

  const filteredItems = useMemo(() => {
    if (!Array.isArray(rawItems) || rawItems.length === 0) return [];
    const seenClusters = new Set();
    const out = [];
    for (const it of rawItems) {
      if (it.status === "dismissed") continue;
      if (windowMode !== "pinned" && Number(it.score || 0) < minThreshold) continue;
      const cid = it.cluster_id || it.uid;
      if (seenClusters.has(cid)) continue;
      seenClusters.add(cid);
      out.push(it);
    }
    return out;
  }, [minThreshold, rawItems, windowMode]);

  const generatedText = useMemo(() => {
    const nowStr = formatDate ? formatDate(new Date().toISOString()) : new Date().toLocaleString("es-MX");
    const winLabel =
      windowMode === "pinned"
        ? "Notas Fijadas en Seguimiento"
        : `Ultimas ${windowMode} horas (Score ${minThreshold}+)`;

    const critList = filteredItems.filter((it) => (it.score || 0) >= 85).slice(0, 12);
    const relCoahList = filteredItems
      .filter(
        (it) =>
          (it.score || 0) >= 68 &&
          (it.score || 0) < 85 &&
          it.axis !== "Ciberseguridad" &&
          it.axis !== "Cibernéticas MX"
      )
      .slice(0, 12);
    const cyberList = filteredItems
      .filter(
        (it) =>
          (it.score || 0) >= 68 &&
          (it.score || 0) < 85 &&
          (it.axis === "Ciberseguridad" || it.axis === "Cibernéticas MX")
      )
      .slice(0, 10);
    const midList =
      windowMode === "pinned" || minThreshold <= 45
        ? filteredItems.filter((it) => (it.score || 0) < 68).slice(0, 10)
        : [];

    const regCounts = {};
    for (const it of filteredItems) {
      const p = it.place || "COAHUILA";
      if (p !== "CIBERSEGURIDAD" && p !== "NACIONAL") {
        regCounts[p] = (regCounts[p] || 0) + 1;
      }
    }
    const topPlaces = Object.entries(regCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6)
      .map(([k, v]) => `${k} (${v})`)
      .join(", ");

    const lines = [
      "*PARTE DE PATRULLAJE CIBERNETICO — SSP COAHUILA*",
      shiftLabel.trim() ? `Turno: ${stripEmojis(shiftLabel.trim())}` : null,
      `Corte: ${nowStr}`,
      `Ventana: ${winLabel}`,
      `Resumen: ${filteredItems.length} sucesos unicos | ${critList.length} criticos (85+) | ${
        stats?.dispatched_count || 0
      } enviados en sistema`,
      topPlaces ? `Incidencia municipal: ${topPlaces}` : null,
      "",
    ].filter((x) => x !== null);

    const formatBullet = (it, idxNum) => {
      const loc = it.place || "COAHUILA";
      const src = cleanSourceName(it.source || "");
      const bodyRaw = it.wa_brief || it.title || it.summary || "";
      const cleanBody = stripEmojis(bodyRaw).slice(0, 210);
      const stTag = it.status === "dispatched" ? " [ENVIADA WA]" : it.pinned ? " [FIJADA]" : "";
      const row = [`${idxNum}. [${it.score}] ${loc}: ${cleanBody} (${src})${stTag}`];
      if (includeNotes && it.operator_note && it.operator_note.trim()) {
        row.push(`   Bitacora: ${stripEmojis(it.operator_note.trim())}`);
      }
      if (includeUrls && it.url) {
        row.push(`   ${it.url}`);
      }
      return row.join("\n");
    };

    if (critList.length > 0) {
      lines.push("*1. ALERTAS CRITICAS (85-100)*");
      critList.forEach((it, idx) => lines.push(formatBullet(it, idx + 1)));
      lines.push("");
    }

    if (relCoahList.length > 0) {
      lines.push("*2. NOVEDADES RELEVANTES COAHUILA (68-84)*");
      relCoahList.forEach((it, idx) => lines.push(formatBullet(it, idx + 1)));
      lines.push("");
    }

    if (cyberList.length > 0) {
      lines.push("*3. CIBERSEGURIDAD Y CIBERNETICAS MX*");
      cyberList.forEach((it, idx) => lines.push(formatBullet(it, idx + 1)));
      lines.push("");
    }

    if (midList.length > 0) {
      lines.push("*4. SEGUIMIENTO GENERAL*");
      midList.forEach((it, idx) => lines.push(formatBullet(it, idx + 1)));
      lines.push("");
    }

    if (filteredItems.length === 0) {
      lines.push("Sin novedades relevantes registradas para los criterios de este corte.");
    }

    return lines.join("\n").trim();
  }, [
    cleanSourceName,
    filteredItems,
    formatDate,
    includeNotes,
    includeUrls,
    minThreshold,
    shiftLabel,
    stats?.dispatched_count,
    stripEmojis,
    windowMode,
  ]);

  useEffect(() => {
    setDraftText(generatedText);
  }, [generatedText]);

  if (!open) return null;

  const waLabel = waConfig?.chatName || waConfig?.label || "CIBERNETICA SSP 2025";

  const handleCopy = async () => {
    const ok = await writeTextUniversal(draftText);
    if (ok) {
      setCopied(true);
      toast.success("Parte de turno copiado para WhatsApp (Ctrl+V).");
      window.setTimeout(() => setCopied(false), 2000);
    } else {
      toast.error("No se pudo copiar al portapapeles.");
    }
  };

  const handleSendWhatsApp = async () => {
    setSendingWa(true);
    try {
      if (waConfig?.mode !== "web") {
        let hostDone = false;
        try {
          const r = await apiFetch("/api/host-whatsapp/open-text", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: draftText,
              chat_name: waLabel,
              phone: waConfig?.phone || "",
              group_url: waConfig?.groupUrl || "",
            }),
          });
          if (r.ok) {
            const j = await r.json();
            if (j.host && j.ok) {
              hostDone = true;
              toast.success(`Parte copiado en portapapeles y WhatsApp Desktop abierto hacia "${waLabel}".`);
            }
          }
        } catch {
          // fallback below for LAN client
        }
        if (!hostDone) {
          await writeTextUniversal(draftText);
          const url = buildWhatsAppSendUrl(draftText.slice(0, 1500), waConfig);
          triggerWhatsAppUrl(url, waConfig?.mode || "app");
          toast.success(`Parte copiado. Pega con Ctrl+V en "${waLabel}".`);
        }
      } else {
        await writeTextUniversal(draftText);
        const url = buildWhatsAppSendUrl(draftText.slice(0, 1500), { ...waConfig, mode: "web" });
        triggerWhatsAppUrl(url, "web");
        toast.success(`WhatsApp Web abierto hacia "${waLabel}".`);
      }
    } finally {
      setSendingWa(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-head__brand">
            <img src="/img/logo-cibernetica.png" alt="SIPAC Coahuila" className="modal-head__logo" />
            <div>
              <h2>Parte / Corte de Turno para WhatsApp</h2>
              <div className="ficha-sub">
                Resumen estructurado editable para entrega de guardia ({filteredItems.length} sucesos incluidos)
              </div>
            </div>
          </div>
          <button type="button" className="btn btn-outline btn-compact" onClick={onClose}>
            <X size={13} aria-hidden="true" />
            <span>Cerrar</span>
          </button>
        </div>

        <div className="modal-body">
          <div className="briefing-controls">
            <div className="briefing-controls__row">
              <div className="ribbon-seg" role="group" aria-label="Ventana del parte">
                {[
                  { id: "4", label: "4h" },
                  { id: "8", label: "8h" },
                  { id: "12", label: "12h" },
                  { id: "24", label: "24h" },
                  { id: "pinned", label: `Fijadas (${stats?.pinned_count || 0})` },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    className={`ribbon-seg__btn ${windowMode === opt.id ? "active" : ""}`}
                    onClick={() => setWindowMode(opt.id)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              {windowMode !== "pinned" && (
                <select
                  className="filter-select"
                  value={String(minThreshold)}
                  onChange={(e) => setMinThreshold(Number(e.target.value))}
                  aria-label="Nivel mínimo a incluir"
                >
                  <option value="85">Solo Críticas (85+)</option>
                  <option value="68">Críticas y Altas (68+)</option>
                  <option value="45">Desde Medio (45+)</option>
                </select>
              )}

              <input
                type="text"
                className="sug-input"
                style={{ flex: "1 1 180px", minHeight: 30 }}
                placeholder="Etiqueta opcional (ej. TURNO NOCTURNO)"
                value={shiftLabel}
                onChange={(e) => handleShiftLabelChange(e.target.value)}
              />
            </div>

            <div className="briefing-controls__checks">
              <label className="briefing-check">
                <input
                  type="checkbox"
                  checked={includeUrls}
                  onChange={(e) => setIncludeUrls(e.target.checked)}
                />
                <span>Incluir enlaces de notas</span>
              </label>
              <label className="briefing-check">
                <input
                  type="checkbox"
                  checked={includeNotes}
                  onChange={(e) => setIncludeNotes(e.target.checked)}
                />
                <span>Incluir bitácora interna</span>
              </label>
              <button
                type="button"
                className="btn btn-outline btn-compact"
                onClick={loadBriefingItems}
                disabled={loading}
              >
                <RefreshCw size={12} className={loading ? "spin" : ""} aria-hidden="true" />
                <span>Recargar</span>
              </button>
            </div>
          </div>

          {error && (
            <div className="sug-feedback sug-feedback--err" role="alert">
              {error}
            </div>
          )}

          <div className="ficha-block" style={{ marginBottom: 0 }}>
            <div className="ficha-label">
              <span>Texto listo para {waLabel} (editable antes de enviar)</span>
              <span className="mono">{draftText.length} caracteres</span>
            </div>
            <textarea
              className="briefing-textarea mono"
              rows={15}
              value={draftText}
              onChange={(e) => setDraftText(e.target.value)}
            />
          </div>
        </div>

        <div className="modal-foot" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-outline"
              onClick={() => setDraftText(generatedText)}
            >
              <ClipboardList size={13} aria-hidden="true" />
              <span>Regenerar texto</span>
            </button>
            <a
              className="btn btn-outline"
              href={`/api/shift-handover?format=csv&hours=${windowMode === "pinned" ? 12 : Number(windowMode)}`}
              download
              title="Descargar acta de relevo compatible con Microsoft Excel (CSV UTF-8)"
            >
              <span>CSV (Excel)</span>
            </a>
            <a
              className="btn btn-outline"
              href={`/api/shift-handover?format=html&hours=${windowMode === "pinned" ? 12 : Number(windowMode)}`}
              target="_blank"
              rel="noopener noreferrer"
              title="Abrir acta de relevo imprimible en HTML (sin PDF)"
            >
              <span>Acta HTML</span>
            </a>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-outline" onClick={handleCopy}>
              {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
              <span>{copied ? "Copiado" : "Copiar Parte (WhatsApp)"}</span>
            </button>
            <button
              type="button"
              className="btn btn-wa"
              disabled={sendingWa || !draftText.trim()}
              onClick={handleSendWhatsApp}
            >
              <FaWhatsapp size={14} aria-hidden="true" />
              <span>{sendingWa ? "Abriendo..." : `Enviar a ${waLabel} ↗`}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
