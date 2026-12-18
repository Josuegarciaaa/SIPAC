export default function SecurityModal({
  open,
  onClose,
  secLoading,
  secStatus,
  formatDate,
  onRefresh,
}) {
  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <strong>Escudo de Ciberseguridad · SIPAC Coahuila</strong>
            <div className="ficha-sub">
              Controles de defensa en profundidad y registro de eventos bloqueados
            </div>
          </div>
          <button type="button" className="btn btn-outline" onClick={onClose}>
            Cerrar
          </button>
        </div>
        <div className="modal-body">
          {secLoading && !secStatus ? (
            <p style={{ margin: 0, color: "var(--color-texto-tenue)" }}>
              Consultando estado de protecciones...
            </p>
          ) : (
            <>
              <div className="sec-stats-row">
                <div className="sec-stat-card">
                  <span className="sec-stat-card__label">Bloqueos (24 h)</span>
                  <strong>{secStatus?.summary?.blocked_24h ?? 0}</strong>
                </div>
                <div className="sec-stat-card">
                  <span className="sec-stat-card__label">IPs bloqueadas activas</span>
                  <strong>{secStatus?.banned_ips_count ?? 0}</strong>
                </div>
                <div className="sec-stat-card">
                  <span className="sec-stat-card__label">Sesión actual</span>
                  <strong>{secStatus?.is_local_host ? "Equipo Principal" : "Red Local"}</strong>
                </div>
                <div className="sec-stat-card">
                  <span className="sec-stat-card__label">Clave de panel</span>
                  <strong>
                    {secStatus?.controls?.access_key_enabled ? "Activa (.env)" : "Opcional"}
                  </strong>
                </div>
              </div>

              <div className="sec-controls-grid">
                {[
                  ["Anti-Spoofing XFF", secStatus?.controls?.anti_spoof_xff],
                  ["CORS Estricto LAN/VPN", secStatus?.controls?.cors_strict],
                  ["Guardia DNS Rebinding", secStatus?.controls?.dns_rebinding_guard],
                  ["Admin Host-Only", secStatus?.controls?.host_only_admin],
                  ["Rate Limit + Auto-Ban", secStatus?.controls?.rate_limit_active && secStatus?.controls?.auto_ban_active],
                  ["Anti-SSRF Imágenes", secStatus?.controls?.ssrf_guard],
                  ["Anti-Fórmulas CSV", secStatus?.controls?.csv_formula_guard],
                  ["Bloqueo FS Vite + Sin Banner", secStatus?.controls?.vite_fs_lock && secStatus?.controls?.no_server_banner],
                  ["Cabeceras CSP + No-Store", secStatus?.controls?.csp_headers],
                ].map(([label, active]) => (
                  <div key={label} className={`sec-ctrl-pill ${active ? "ok" : ""}`}>
                    <span className={`scan-dot ${active ? "" : "err"}`} />
                    <span>{label}</span>
                  </div>
                ))}
              </div>

              <div style={{ marginTop: 14 }}>
                <div className="detail-label" style={{ marginBottom: 6 }}>
                  Bitácora de eventos bloqueados ({secStatus?.events?.length || 0})
                </div>
                {!secStatus?.events?.length ? (
                  <div className="sec-empty">
                    Sin intentos maliciosos o bloqueos registrados recientemente.
                  </div>
                ) : (
                  <div className="sec-events-wrap">
                    <table className="sec-events-table">
                      <thead>
                        <tr>
                          <th>Hora</th>
                          <th>IP</th>
                          <th>Método</th>
                          <th>Ruta</th>
                          <th>Cód.</th>
                          <th>Motivo</th>
                        </tr>
                      </thead>
                      <tbody>
                        {secStatus.events.map((ev) => (
                          <tr key={ev.id}>
                            <td className="mono">{formatDate(ev.ts)}</td>
                            <td className="mono">{ev.ip}</td>
                            <td className="mono">{ev.method}</td>
                            <td className="mono">{ev.path}</td>
                            <td className="mono">{ev.code}</td>
                            <td>{ev.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
        <div className="modal-foot">
          <button type="button" className="btn btn-outline" onClick={onRefresh}>
            Actualizar bitácora
          </button>
          <button type="button" className="btn btn-primary" onClick={onClose}>
            Entendido
          </button>
        </div>
      </div>
    </div>
  );
}
