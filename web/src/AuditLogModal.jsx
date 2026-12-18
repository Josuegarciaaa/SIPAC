import { useCallback, useEffect, useState } from "react";
import { History, RefreshCw, UserCheck, X } from "lucide-react";

const ACTION_LABELS = {
  estado: { label: "Estado", tone: "audit-tag--status" },
  nota: { label: "Nota", tone: "audit-tag--note" },
  fijada: { label: "Fijada", tone: "audit-tag--pin" },
  desfijada: { label: "Desfijada", tone: "audit-tag--muted" },
  prioridad: { label: "Score", tone: "audit-tag--score" },
  reevaluar: { label: "Re-eval", tone: "audit-tag--note" },
};

export default function AuditLogModal({
  open,
  onClose,
  apiFetch,
  items = [],
  operatorName = "",
  onEditOperator,
  onOpenItemByUid,
  formatDate,
}) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadLog = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiFetch("/api/audit-log?limit=120");
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      setRows(Array.isArray(data?.items) ? data.items : []);
    } catch {
      setError("No se pudo cargar el historial del turno.");
    } finally {
      setLoading(false);
    }
  }, [apiFetch]);

  useEffect(() => {
    if (open) {
      loadLog();
    }
  }, [open, loadLog]);

  if (!open) return null;

  const itemUidSet = new Set(items.map((x) => x.uid));

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="modal-panel audit-modal"
        role="dialog"
        aria-modal="true"
        aria-label="Auditoría del turno"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <div className="modal-head__brand">
            <History size={16} aria-hidden="true" />
            <div>
              <h3>Auditoría del Turno</h3>
              <div className="ficha-sub">
                Registro de acciones operativas realizadas en red local ({rows.length} movimientos)
              </div>
            </div>
          </div>
          <div className="audit-head-actions">
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={onEditOperator}
              title="Definir tu nombre de operador para las acciones de guardia"
            >
              <UserCheck size={13} aria-hidden="true" />
              <span>{operatorName || "Definir operador"}</span>
            </button>
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={loadLog}
              disabled={loading}
              title="Actualizar historial"
            >
              <RefreshCw size={13} className={loading ? "spin" : ""} aria-hidden="true" />
              <span>Actualizar</span>
            </button>
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={onClose}
              aria-label="Cerrar auditoría"
            >
              <X size={13} aria-hidden="true" />
              <span>Cerrar</span>
            </button>
          </div>
        </div>

        <div className="modal-body audit-body">
          {error && <div className="audit-empty">{error}</div>}
          {!error && loading && rows.length === 0 && (
            <div className="audit-empty">Cargando movimientos del turno...</div>
          )}
          {!error && !loading && rows.length === 0 && (
            <div className="audit-empty">
              Aún no hay movimientos registrados. Marca notas como revisadas, fijadas, cambia score o añade una nota interna para ver el historial.
            </div>
          )}
          {rows.length > 0 && (
            <div className="audit-table-wrap">
              <table className="audit-table">
                <thead>
                  <tr>
                    <th>Hora</th>
                    <th>Operador</th>
                    <th>Acción</th>
                    <th>Detalle</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const meta = ACTION_LABELS[r.action] || { label: r.action, tone: "audit-tag--muted" };
                    const canOpen = r.uid && itemUidSet.has(r.uid);
                    return (
                      <tr key={r.id}>
                        <td className="mono audit-ts">{formatDate ? formatDate(r.ts) : r.ts}</td>
                        <td className="audit-op">{r.operator || "Guardia LAN"}</td>
                        <td>
                          <span className={`audit-tag ${meta.tone}`}>{meta.label}</span>
                        </td>
                        <td className="audit-det">{r.detail}</td>
                        <td className="audit-act">
                          {canOpen && (
                            <button
                              type="button"
                              className="btn btn-outline btn-compact"
                              onClick={() => {
                                onClose();
                                onOpenItemByUid?.(r.uid);
                              }}
                            >
                              Ver
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
