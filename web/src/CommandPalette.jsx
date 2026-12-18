import { useEffect, useMemo, useState } from "react";
import { Command } from "cmdk";
import Fuse from "fuse.js";
import {
  Activity,
  ClipboardList,
  Crosshair,
  History,
  MapPin,
  Moon,
  Pin,
  Radio,
  Search,
  ShieldAlert,
  Tv,
  UserCheck,
  Users,
} from "lucide-react";
import { FaTelegram } from "react-icons/fa6";

export default function CommandPalette({
  open,
  onClose,
  municipalities = [],
  placeCountMap = {},
  activeSources = [],
  onSelectPlace,
  onSelectSource,
  onSelectCategory,
  onAction,
}) {
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!open) {
      setQuery("");
    }
  }, [open]);

  const placeFuse = useMemo(
    () =>
      new Fuse(
        ["COAHUILA", "CIBERSEGURIDAD", "NACIONAL", ...municipalities].map((name) => ({
          name,
          count: placeCountMap[name] || 0,
        })),
        { keys: ["name"], threshold: 0.35, ignoreLocation: true }
      ),
    [municipalities, placeCountMap]
  );

  const sourceFuse = useMemo(
    () =>
      new Fuse(activeSources, {
        keys: ["name", "tags"],
        threshold: 0.38,
        ignoreLocation: true,
      }),
    [activeSources]
  );

  const matchedPlaces = useMemo(() => {
    const q = query.trim();
    if (!q) {
      return ["SALTILLO", "TORREÓN", "MONCLOVA", "PIEDRAS NEGRAS", "ACUÑA", "SABINAS", "RAMOS ARIZPE", "COAHUILA"].map(
        (name) => ({ name, count: placeCountMap[name] || 0 })
      );
    }
    return placeFuse.search(q).slice(0, 10).map((r) => r.item);
  }, [placeCountMap, placeFuse, query]);

  const matchedSources = useMemo(() => {
    const q = query.trim();
    if (!q) return activeSources.slice(0, 8);
    return sourceFuse.search(q).slice(0, 12).map((r) => r.item);
  }, [activeSources, query, sourceFuse]);

  const quickActions = useMemo(
    () => [
      { id: "briefing", label: "Generar Parte / Corte de Turno (WhatsApp)", icon: ClipboardList, keywords: "parte corte turno whatsapp resumen guardia" },
      { id: "pinned", label: "Ver solo notas Fijadas en seguimiento", icon: Pin, keywords: "fijadas guardadas seguimiento pin" },
      { id: "scan", label: "Escanear fuentes ahora", icon: Radio, keywords: "analizar refrescar rss facebook" },
      { id: "map", label: "Mapa de Coahuila y Gráficas Operativas", icon: MapPin, keywords: "mapa calor municipios recharts" },
      { id: "videowall", label: "Abrir Modo Monitor / Videowall C4", icon: Tv, keywords: "c4 pantalla completa tv" },
      { id: "watch", label: "Vigilancia Especial por palabra clave", icon: Crosshair, keywords: "alerta palabra clave" },
      { id: "alerts_cfg", label: "Configurar Bot Telegram / Webhook", icon: FaTelegram, keywords: "bot telegram discord teams webhook" },
      { id: "health", label: "Abrir Monitor de Salud de Fuentes", icon: Activity, keywords: "errores depurar fuentes" },
      { id: "audit", label: "Abrir Auditoría del Turno (Historial)", icon: History, keywords: "auditoria historial cambios movimientos operador" },
      { id: "handover_csv", label: "Descargar Acta de Relevo (CSV / Excel)", icon: ClipboardList, keywords: "acta relevo excel csv entrega turno" },
      { id: "handover_html", label: "Abrir Acta de Relevo (HTML imprimible)", icon: ClipboardList, keywords: "acta relevo html imprimir turno" },
      { id: "ai_backfill", label: "Evaluar lote pendiente con IA (Backfill 60)", icon: Activity, keywords: "ia cola pendientes backfill" },
      { id: "pin_lock", label: "Modo Solo Lectura / PIN LAN", icon: ShieldAlert, keywords: "pin bloqueo solo lectura tv monitor lan" },
      { id: "operator", label: "Cambiar nombre de operador de guardia", icon: UserCheck, keywords: "operador guardia usuario nombre lan" },
      { id: "theme", label: "Alternar Tema Oscuro / Claro", icon: Moon, keywords: "oscuro claro" },
    ],
    []
  );

  const actionFuse = useMemo(
    () =>
      new Fuse(quickActions, {
        keys: ["label", "keywords"],
        threshold: 0.4,
        ignoreLocation: true,
      }),
    [quickActions]
  );

  const matchedActions = useMemo(() => {
    const q = query.trim();
    if (!q) return quickActions;
    return actionFuse.search(q).map((r) => r.item);
  }, [actionFuse, query, quickActions]);

  if (!open) return null;

  const runAndClose = (fn) => {
    onClose();
    fn();
  };

  return (
    <div className="cmdk-overlay" onClick={onClose} role="presentation">
      <div className="cmdk-dialog" onClick={(e) => e.stopPropagation()}>
        <Command label="Paleta rápida de comandos SIPAC" shouldFilter={false}>
          <div className="cmdk-input-wrap">
            <Search size={14} aria-hidden="true" />
            <Command.Input
              autoFocus
              value={query}
              onValueChange={setQuery}
              placeholder="Ir a municipio, fuente, categoría o acción (Esc para cerrar)..."
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  onClose();
                }
              }}
            />
            <kbd className="cmdk-kbd mono">ESC</kbd>
          </div>

          <Command.List>
            <Command.Empty>Sin coincidencias para "{query}".</Command.Empty>

            {matchedActions.length > 0 && (
              <Command.Group heading="Acciones rápidas de guardia">
                {matchedActions.map((act) => {
                  const Icon = act.icon;
                  return (
                    <Command.Item
                      key={act.id}
                      value={act.id}
                      onSelect={() => runAndClose(() => onAction(act.id))}
                    >
                      <Icon size={13} aria-hidden="true" />
                      <span>{act.label}</span>
                    </Command.Item>
                  );
                })}
              </Command.Group>
            )}

            {!query.trim() && (
              <Command.Group heading="Categorías">
                <Command.Item value="cat-pob" onSelect={() => runAndClose(() => onSelectCategory("poblacional"))}>
                  <Users size={13} aria-hidden="true" />
                  <span>Poblacional (Seguridad Coahuila)</span>
                </Command.Item>
                <Command.Item value="cat-ciber" onSelect={() => runAndClose(() => onSelectCategory("ciberseguridad"))}>
                  <ShieldAlert size={13} aria-hidden="true" />
                  <span>Ciberseguridad</span>
                </Command.Item>
                <Command.Item value="cat-cibermx" onSelect={() => runAndClose(() => onSelectCategory("ciberneticas_mx"))}>
                  <Radio size={13} aria-hidden="true" />
                  <span>Cibernéticas MX (Estados)</span>
                </Command.Item>
              </Command.Group>
            )}

            {matchedPlaces.length > 0 && (
              <Command.Group heading="Municipios de Coahuila">
                {matchedPlaces.map((pl) => (
                  <Command.Item
                    key={pl.name}
                    value={`place-${pl.name}`}
                    onSelect={() => runAndClose(() => onSelectPlace(pl.name))}
                  >
                    <MapPin size={13} aria-hidden="true" />
                    <span>{pl.name}</span>
                    <span className="cmdk-meta mono">{pl.count} notas</span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            {matchedSources.length > 0 && (
              <Command.Group heading="Fuentes monitoreadas">
                {matchedSources.map((src) => (
                  <Command.Item
                    key={src.name}
                    value={`src-${src.name}`}
                    onSelect={() => runAndClose(() => onSelectSource(src.name))}
                  >
                    <Radio size={13} aria-hidden="true" />
                    <span className="cmdk-src-name">{src.name}</span>
                    <span className="cmdk-meta mono">{src.count || 0}</span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}
          </Command.List>
        </Command>
      </div>
    </div>
  );
}
