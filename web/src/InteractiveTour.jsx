import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Compass,
  Play,
  X,
  Check,
} from "lucide-react";

export const TOUR_STEPS = [
  {
    id: "welcome",
    selector: null,
    side: "center",
    pad: 0,
    badge: "Recorrido Interactivo · 9 Pasos",
    title: "Bienvenido a SIPAC Coahuila",
    desc: "Esta guía interactiva te llevará por cada zona real de la pantalla para que domines el monitoreo, filtros, calificación de riesgo y despacho a WhatsApp en menos de un minuto.",
    bullets: [
      { key: "← / →", label: "Avanza o retrocede con las flechas del teclado o los botones." },
      { key: "Probar aquí", label: "En varios pasos podrás probar filtros y pestañas en vivo." },
      { key: "Guía ?", label: "Puedes volver a iniciar este recorrido cuando quieras arriba a la derecha." },
    ],
  },
  {
    id: "macro-tabs",
    selector: '[data-tour="macro-tabs"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 1 · Bandejas de Guardia",
    title: "Separación por Ejes: Poblacional, Ciber y MX",
    desc: "Cambia entre las grandes áreas de patrullaje sin perder tus filtros rápidos. Cada pestaña tiene un atajo numérico en el teclado.",
    bullets: [
      { key: "Tecla 1", label: "Poblacional (por defecto): municipios de Coahuila y seguridad." },
      { key: "Tecla 2", label: "Ciberseguridad: fraudes, phishing, estafas y filtraciones." },
      { key: "Tecla 3", label: "Cibernéticas MX: alertas de los otros 31 estados + CERT-MX." },
      { key: "Tecla 4", label: "Todas: vista unificada del centro de monitoreo." },
    ],
    demoAction: "toggle-cibermx",
    demoLabel: "Probar: Cibernéticas MX ↔ Poblacional",
  },
  {
    id: "cmd-search",
    selector: '[data-tour="cmd-search"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 2 · Búsqueda Táctica",
    title: "Buscador Instantáneo en Todo el Flujo",
    desc: "Localiza de inmediato municipios, colonias, nombres de personas, mandos, placas o #hashtags sin recargar la página.",
    bullets: [
      { key: "/ o Ctrl+K", label: "Enfoca este buscador desde cualquier parte de la pantalla." },
      { key: "Esc", label: "Limpia o cierra cualquier panel abierto al instante." },
    ],
    demoAction: "demo-search",
    demoLabel: "Probar búsqueda: Saltillo",
  },
  {
    id: "rail-panel",
    selector: '[data-tour="rail-panel"]',
    side: "right",
    pad: 4,
    ensureRailOpen: true,
    badge: "Paso 3 · Panel Lateral de Control",
    title: "Patrulla, Fuentes Activas y 38 Municipios",
    desc: "El panel izquierdo concentra accesos de guardia en tres pestañas: objetivos prioritarios, páginas/cuentas RSS activas y el mapa de los 38 municipios de Coahuila.",
    bullets: [
      { key: "Patrulla", label: "Objetivos Top Guardia, hashtags y temas prioritarios." },
      { key: "Fuentes", label: "Filtra por una página, cuenta o medio específico." },
      { key: "Municipios", label: "Aísla eventos en los 38 municipios y 5 regiones del estado." },
    ],
    demoAction: "cycle-rail-tab",
    demoLabel: "Alternar pestaña lateral",
  },
  {
    id: "media-deck",
    selector: '[data-tour="media-deck"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 4 · Canales y Redes",
    title: "Filtra por Red Social, Mensajería o Portal Web",
    desc: "Separa en un clic el origen de la información: Facebook, Instagram, X, TikTok, Telegram, YouTube, Reddit/OSINT o Portales Web.",
    bullets: [
      { key: "Redes", label: "Agrupa todas las redes sociales y foros en un solo clic." },
      { key: "TikTok / YT", label: "Monitorea cuentas locales de Coahuila (incluyendo @la20mx) con vista previa." },
    ],
    demoAction: "toggle-tiktok",
    demoLabel: "Probar filtro: TikTok ↔ Todos",
  },
  {
    id: "ops-filters",
    selector: '[data-tour="ops-filters"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 5 · Contadores y Cinta Táctica",
    title: "Contadores de Turno, Ventanas de Tiempo y Filtros",
    desc: "Usa esta barra para aislar alertas Críticas (85+), pendientes de envío a WhatsApp, sucesos confirmados por varios medios o ventanas de últimas horas.",
    bullets: [
      { key: "2h · 6h · 24h", label: "Delimita lo más reciente del turno actual o hasta 3 días." },
      { key: "×2+ medios", label: "Muestra solo sucesos corroborados por dos o más fuentes." },
      { key: "Agrupar", label: "Reúne notas repetidas del mismo hecho en una sola tarjeta." },
    ],
  },
  {
    id: "first-card",
    selector: '[data-card-idx="0"]',
    fallbackSelector: '[data-tour="feed-canvas"]',
    side: "right",
    pad: 8,
    ensureCardsLayout: true,
    badge: "Paso 6 · Tarjeta de Suceso y Despacho WA",
    title: "Lectura de Score, Evidencia y Envío a WhatsApp",
    desc: "Cada tarjeta resume el municipio, nivel de riesgo (0–100), barras de criterio y botones listos para copiar imagen o enviar al grupo CIBERNETICA SSP 2025.",
    bullets: [
      { key: "Clic Score", label: "Abre el expediente completo con las 5 dimensiones de análisis." },
      { key: "Foto / Texto", label: "Copia solo la fotografía o solo la síntesis + enlace limpio." },
      { key: "Ficha / Enviar", label: "Prepara el reporte y abre WhatsApp Windows directo." },
      { key: "J / K / E / R", label: "Navega tarjetas (J/K), abre detalle (E) y marca revisada (R)." },
    ],
  },
  {
    id: "add-source",
    selector: '[data-tour="add-source"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 7 · Colaboración en Red Local",
    title: "Aportar Nuevas Páginas, Grupos o Cuentas (+ Fuente)",
    desc: "Si un compañero encuentra una página de Facebook, grupo público, TikTok, Instagram, X o canal de Telegram útil, puede guardarlo aquí desde cualquier equipo de la oficina.",
    bullets: [
      { key: "Sin duplicados", label: "Detecta automáticamente la plataforma y avisa si ya se monitorea." },
      { key: "Buzón 1 clic", label: "En el equipo principal puedes aprobar e integrar la fuente directo al sistema." },
    ],
    demoAction: "open-add-source",
    demoLabel: "Abrir + Fuente ahora",
  },
  {
    id: "cmd-tools",
    selector: '[data-tour="cmd-tools"]',
    side: "bottom",
    pad: 6,
    badge: "Paso 8 · Herramientas de Guardia",
    title: "Vigilancia, Alertas 85+, Monitor C4, Escaneo y Guía",
    desc: "Desde esta barra derecha configuras Vigilancia Especial, añades nuevas fuentes, activas alertas sonoras 85+, abres el Modo Monitor C4, lanzas escaneo en vivo o repites esta guía.",
    bullets: [
      { key: "85+ / C4", label: "Activa alertas de escritorio para Críticas 85+ o proyecta el Videowall C4." },
      { key: "Vigilancia", label: "Define palabras clave de turno para subir su prioridad automáticamente." },
      { key: "Guía (?)", label: "Pulsa este botón en cualquier momento para repetir el recorrido." },
    ],
  },
];

function computeFloatingPosition(rect, side, popW, popH) {
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const gap = 14;
  const margin = 12;

  const fits = {
    bottom: rect.bottom + gap + popH <= vh - margin,
    top: rect.top - gap - popH >= margin,
    right: rect.right + gap + popW <= vw - margin,
    left: rect.left - gap - popW >= margin,
  };

  let chosen = side;
  if (chosen === "right" && !fits.right) {
    chosen = fits.left ? "left" : fits.bottom ? "bottom" : "top";
  } else if (chosen === "left" && !fits.left) {
    chosen = fits.right ? "right" : fits.bottom ? "bottom" : "top";
  } else if (chosen === "bottom" && !fits.bottom) {
    chosen = fits.top ? "top" : fits.right ? "right" : "bottom";
  } else if (chosen === "top" && !fits.top) {
    chosen = fits.bottom ? "bottom" : fits.right ? "right" : "top";
  }

  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  let top = 0;
  let left = 0;

  if (chosen === "bottom") {
    top = rect.bottom + gap;
    left = cx - popW / 2;
  } else if (chosen === "top") {
    top = rect.top - gap - popH;
    left = cx - popW / 2;
  } else if (chosen === "right") {
    left = rect.right + gap;
    top = Math.min(rect.top + 12, cy - popH / 2);
  } else {
    left = rect.left - gap - popW;
    top = Math.min(rect.top + 12, cy - popH / 2);
  }

  left = Math.max(margin, Math.min(vw - popW - margin, left));
  top = Math.max(margin, Math.min(vh - popH - margin, top));

  let arrowOffset = 28;
  if (chosen === "bottom" || chosen === "top") {
    arrowOffset = Math.max(22, Math.min(popW - 22, cx - left));
  } else {
    arrowOffset = Math.max(22, Math.min(popH - 22, cy - top));
  }

  return { top, left, placement: chosen, arrowOffset };
}

export default function InteractiveTour({
  open,
  stepIndex,
  setStepIndex,
  skipNext,
  setSkipNext,
  onClose,
  onBeforeStep,
  onDemoAction,
}) {
  const step = TOUR_STEPS[stepIndex] || TOUR_STEPS[0];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  const popoverRef = useRef(null);
  const [spotRect, setSpotRect] = useState(null);
  const [popPos, setPopPos] = useState(null);

  const measureAndPosition = useCallback(() => {
    if (!open) return;
    if (!step.selector) {
      setSpotRect(null);
      setPopPos(null);
      return;
    }
    let el = document.querySelector(step.selector);
    if (!el && step.fallbackSelector) {
      el = document.querySelector(step.fallbackSelector);
    }
    if (!el) {
      setSpotRect(null);
      setPopPos(null);
      return;
    }

    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) {
      setSpotRect(null);
      setPopPos(null);
      return;
    }

    const pad = step.pad ?? 6;
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;

    const top = Math.max(4, r.top - pad);
    const left = Math.max(4, r.left - pad);
    const right = Math.min(vw - 4, r.right + pad);
    const bottom = Math.min(vh - 4, r.bottom + pad);
    const clampedRect = {
      top,
      left,
      right,
      bottom,
      width: Math.max(24, right - left),
      height: Math.max(24, bottom - top),
    };
    setSpotRect(clampedRect);

    const popBox = popoverRef.current?.getBoundingClientRect();
    const popW = popBox?.width || Math.min(392, vw - 24);
    const popH = popBox?.height || 290;
    setPopPos(computeFloatingPosition(clampedRect, step.side || "bottom", popW, popH));
  }, [open, step]);

  // Trigger parent prep + smooth scroll when step changes
  useEffect(() => {
    if (!open) return;
    onBeforeStep?.(step);

    const scrollTimer = window.setTimeout(() => {
      if (step.selector) {
        let el = document.querySelector(step.selector);
        if (!el && step.fallbackSelector) {
          el = document.querySelector(step.fallbackSelector);
        }
        if (el) {
          const r = el.getBoundingClientRect();
          const vh = window.innerHeight || 800;
          if (r.top < 54 || r.bottom > vh - 36) {
            el.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
          }
        }
      }
      measureAndPosition();
    }, 30);

    const t1 = window.setTimeout(measureAndPosition, 160);
    const t2 = window.setTimeout(measureAndPosition, 380);
    return () => {
      window.clearTimeout(scrollTimer);
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [measureAndPosition, onBeforeStep, open, step]);

  // Keep spotlight pinned on resize, scroll, or popover size change
  useLayoutEffect(() => {
    if (!open) return;
    let raf = 0;
    const scheduleUpdate = () => {
      if (raf) window.cancelAnimationFrame(raf);
      raf = window.requestAnimationFrame(measureAndPosition);
    };
    scheduleUpdate();
    window.addEventListener("resize", scheduleUpdate);
    window.addEventListener("scroll", scheduleUpdate, true);

    let ro = null;
    if (typeof ResizeObserver !== "undefined" && popoverRef.current) {
      ro = new ResizeObserver(scheduleUpdate);
      ro.observe(popoverRef.current);
    }
    return () => {
      if (raf) window.cancelAnimationFrame(raf);
      window.removeEventListener("resize", scheduleUpdate);
      window.removeEventListener("scroll", scheduleUpdate, true);
      ro?.disconnect();
    };
  }, [measureAndPosition, open, stepIndex]);

  // Keyboard navigation inside the live tour
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        if (isLast) onClose?.(true);
        else setStepIndex((s) => Math.min(TOUR_STEPS.length - 1, s + 1));
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIndex((s) => Math.max(0, s - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isLast, onClose, open, setStepIndex]);

  if (!open) return null;

  const isCentered = !spotRect || !popPos;
  const arrowStyle =
    !isCentered && popPos
      ? popPos.placement === "bottom" || popPos.placement === "top"
        ? { left: `${popPos.arrowOffset}px` }
        : { top: `${popPos.arrowOffset}px` }
      : undefined;

  return (
    <div className="tour-layer" role="dialog" aria-modal="true" aria-label="Guía interactiva SIPAC">
      {isCentered ? (
        <div className="tour-backdrop-center" onClick={() => onClose?.(false)} />
      ) : (
        <>
          <div className="tour-click-shield" onClick={() => onClose?.(false)} />
          <div
            className="tour-spotlight"
            style={{
              top: `${spotRect.top}px`,
              left: `${spotRect.left}px`,
              width: `${spotRect.width}px`,
              height: `${spotRect.height}px`,
            }}
            aria-hidden="true"
          />
        </>
      )}

      <div
        ref={popoverRef}
        className={`tour-popover ${isCentered ? "tour-popover--center" : ""}`}
        style={
          isCentered
            ? undefined
            : {
                top: `${popPos.top}px`,
                left: `${popPos.left}px`,
              }
        }
        onClick={(e) => e.stopPropagation()}
      >
        {!isCentered && popPos && (
          <span
            className={`tour-arrow tour-arrow--${popPos.placement}`}
            style={arrowStyle}
            aria-hidden="true"
          />
        )}

        <div className="tour-head">
          <div className="tour-head__meta">
            <span className="tour-step-pill">
              <Compass size={12} aria-hidden="true" />
              <span>{step.badge}</span>
            </span>
            <span className="tour-counter mono">
              {stepIndex + 1}/{TOUR_STEPS.length}
            </span>
          </div>
          <button
            type="button"
            className="tour-close"
            onClick={() => onClose?.(skipNext)}
            title="Cerrar guía (Esc)"
            aria-label="Cerrar guía"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="tour-progress-bar" role="tablist" aria-label="Avance de la guía">
          {TOUR_STEPS.map((st, idx) => (
            <button
              key={st.id}
              type="button"
              className={`tour-progress-seg ${
                idx === stepIndex ? "active" : idx < stepIndex ? "done" : ""
              }`}
              onClick={() => setStepIndex(idx)}
              title={`${idx + 1}. ${st.title}`}
              aria-label={`Ir al paso ${idx + 1}: ${st.title}`}
            />
          ))}
        </div>

        <div className="tour-body">
          <h3 className="tour-title">{step.title}</h3>
          <p className="tour-desc">{step.desc}</p>

          <ul className="tour-hints">
            {step.bullets.map((b) => (
              <li key={b.key} className="tour-hint">
                <kbd className="tour-kbd">{b.key}</kbd>
                <span>{b.label}</span>
              </li>
            ))}
          </ul>

          {step.demoAction && (
            <button
              type="button"
              className="tour-demo-btn"
              onClick={() => {
                onDemoAction?.(step.demoAction);
                window.setTimeout(measureAndPosition, 120);
              }}
            >
              <Play size={12} aria-hidden="true" />
              <span>{step.demoLabel}</span>
            </button>
          )}
        </div>

        <div className="tour-foot">
          <label className="tour-check">
            <input
              type="checkbox"
              checked={skipNext}
              onChange={(e) => setSkipNext(e.target.checked)}
            />
            <span>No volver a mostrar al inicio</span>
          </label>

          <div className="tour-nav">
            {!isFirst ? (
              <button
                type="button"
                className="btn btn-outline btn-compact"
                onClick={() => setStepIndex((s) => Math.max(0, s - 1))}
              >
                <ChevronLeft size={13} aria-hidden="true" />
                <span>Anterior</span>
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-outline btn-compact"
                onClick={() => onClose?.(skipNext)}
              >
                Saltar
              </button>
            )}

            {!isLast ? (
              <button
                type="button"
                className="btn btn-primary btn-compact"
                onClick={() =>
                  setStepIndex((s) => Math.min(TOUR_STEPS.length - 1, s + 1))
                }
              >
                <span>{isFirst ? "Iniciar recorrido" : "Siguiente"}</span>
                <ChevronRight size={13} aria-hidden="true" />
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-wa btn-compact"
                onClick={() => onClose?.(true)}
              >
                <Check size={13} aria-hidden="true" />
                <span>Finalizar</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
