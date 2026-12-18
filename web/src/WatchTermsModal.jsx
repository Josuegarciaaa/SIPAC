import { Crosshair, Pause, Play, Trash2 } from "lucide-react";
import { FaTelegram } from "react-icons/fa6";

export default function WatchTermsModal({
  open,
  onClose,
  onOpenAlertsCfg,
  watchFeedback,
  watchInput,
  setWatchInput,
  watchNotesInput,
  setWatchNotesInput,
  watchSubmitting,
  watchLoading,
  watchTerms,
  onSubmit,
  onApplyTopic,
  onToggle,
  onDelete,
  formatDate,
}) {
  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div className="modal-head__brand">
            <img
              src="/img/logo-cibernetica.png"
              alt="SIPAC Vigilancia"
              className="modal-head__logo"
            />
            <div>
              <h2>Vigilancia Especial de Turno</h2>
              <div className="ficha-sub">
                Cualquier coincidencia nueva sube automáticamente a nivel Crítico (86+) y dispara alerta
              </div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={onOpenAlertsCfg}
              title="Configurar Bot de Telegram o Webhook para alertas externas"
            >
              <FaTelegram size={13} aria-hidden="true" />
              <span>Telegram / Webhook</span>
            </button>
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={onClose}
            >
              Cerrar
            </button>
          </div>
        </div>

        <div className="modal-body">
          {watchFeedback && (
            <div className={`sug-feedback sug-feedback--${watchFeedback.type}`} role="status">
              {watchFeedback.text}
            </div>
          )}

          <form className="watch-form" onSubmit={onSubmit}>
            <input
              type="text"
              className="sug-input"
              style={{ flex: "1 1 220px" }}
              placeholder="Palabra clave, nombre, placa, financiera, colonia..."
              value={watchInput}
              onChange={(e) => setWatchInput(e.target.value)}
              required
            />
            <input
              type="text"
              className="sug-input"
              style={{ flex: "1 1 180px" }}
              placeholder="Motivo / nota de turno (opcional)"
              value={watchNotesInput}
              onChange={(e) => setWatchNotesInput(e.target.value)}
            />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={watchSubmitting}
            >
              <Crosshair size={14} aria-hidden="true" />
              <span>{watchSubmitting ? "Agregando..." : "Vigilar objetivo"}</span>
            </button>
          </form>

          {watchLoading ? (
            <div className="sug-empty">Cargando objetivos de vigilancia...</div>
          ) : watchTerms.length === 0 ? (
            <div className="sug-empty">
              Sin objetivos especiales configurados. Agrega una palabra clave para monitorearla en tiempo real.
            </div>
          ) : (
            <div className="watch-list">
              {watchTerms.map((wt) => (
                <div key={wt.id} className={`watch-row ${wt.active ? "active" : "paused"}`}>
                  <div className="watch-row__copy">
                    <div className="watch-row__title">
                      <span className={`watch-badge ${wt.active ? "" : "paused"}`}>
                        {wt.active ? "ACTIVO" : "PAUSADO"}
                      </span>
                      <strong>{wt.term}</strong>
                    </div>
                    <div className="watch-row__meta">
                      {wt.notes ? `${wt.notes} · ` : ""}
                      Alta: {wt.created_by || "Guardia"} · {formatDate(wt.created_at)}
                    </div>
                  </div>
                  <div className="watch-row__actions">
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      onClick={() => {
                        onApplyTopic(wt.term);
                        onClose();
                      }}
                      title="Buscar coincidencias actuales en el tablero"
                    >
                      Filtrar
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      onClick={() => onToggle(wt.id)}
                      title={wt.active ? "Pausar objetivo" : "Reactivar objetivo"}
                    >
                      {wt.active ? <Pause size={12} aria-hidden="true" /> : <Play size={12} aria-hidden="true" />}
                    </button>
                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      onClick={() => onDelete(wt.id)}
                      title="Eliminar objetivo"
                    >
                      <Trash2 size={12} aria-hidden="true" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
