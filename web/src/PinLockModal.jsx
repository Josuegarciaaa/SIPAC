import { useEffect, useState } from "react";
import { Lock, ShieldCheck, Unlock, X } from "lucide-react";
import { toast } from "sonner";

export default function PinLockModal({
  open,
  onClose,
  apiFetch,
  pinStatus,
  onRefreshPinStatus,
}) {
  const [pinInput, setPinInput] = useState("");
  const [newPin, setNewPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setPinInput("");
      setNewPin("");
      setError("");
    }
  }, [open]);

  if (!open) return null;

  const isLoopback = Boolean(pinStatus?.is_loopback);
  const enabled = Boolean(pinStatus?.enabled);
  const unlocked = Boolean(pinStatus?.unlocked);

  const handleVerifyUnlock = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch("/api/security/verify-pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: pinInput.trim() }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(d.detail || "PIN incorrecto");
      }
      sessionStorage.setItem("sipac_operator_pin", pinInput.trim());
      toast.success("Sesión desbloqueada para operar");
      await onRefreshPinStatus?.();
      onClose();
    } catch (err) {
      setError(err.message || "Error verificando PIN");
    } finally {
      setBusy(false);
    }
  };

  const handleLockSession = async () => {
    sessionStorage.removeItem("sipac_operator_pin");
    toast.info("Equipo en modo solo lectura");
    await onRefreshPinStatus?.();
    onClose();
  };

  const handleSaveServerPin = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch("/api/security/operator-pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: true, pin: newPin.trim() }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.detail || "No se pudo guardar el PIN");
      toast.success("PIN de operador LAN activado");
      await onRefreshPinStatus?.();
      setNewPin("");
      onClose();
    } catch (err) {
      setError(err.message || "Error configurando PIN");
    } finally {
      setBusy(false);
    }
  };

  const handleDisableServerPin = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch("/api/security/operator-pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: false, pin: "" }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.detail || "No se pudo desactivar el PIN");
      sessionStorage.removeItem("sipac_operator_pin");
      toast.success("PIN LAN desactivado (red local abierta)");
      await onRefreshPinStatus?.();
      onClose();
    } catch (err) {
      setError(err.message || "Error desactivando PIN");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label="Modo solo lectura y PIN LAN"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-head">
          <div className="modal-head__brand">
            {unlocked ? <Unlock size={16} aria-hidden="true" /> : <Lock size={16} aria-hidden="true" />}
            <div>
              <h3>Modo Solo Lectura / PIN LAN</h3>
              <div className="ficha-sub">
                {enabled
                  ? unlocked
                    ? "Protección activa · Esta sesión puede editar"
                    : "Protección activa · Solo lectura (TV / Monitor C4)"
                  : "PIN LAN desactivado actualmente"}
              </div>
            </div>
          </div>
          <button type="button" className="btn btn-outline btn-compact" onClick={onClose}>
            <X size={13} aria-hidden="true" />
            <span>Cerrar</span>
          </button>
        </div>

        <div className="modal-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {error && (
            <div className="sug-feedback sug-feedback--err" role="alert">
              {error}
            </div>
          )}

          {enabled && !isLoopback && !unlocked && (
            <form onSubmit={handleVerifyUnlock} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <label className="ficha-label">
                <span>Ingresa el PIN de operador para habilitar ediciones en este equipo</span>
              </label>
              <input
                type="password"
                className="sug-input mono"
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value)}
                placeholder="PIN de turno (4-24 caracteres)"
                autoFocus
                required
              />
              <button type="submit" className="btn btn-primary" disabled={busy}>
                <Unlock size={13} aria-hidden="true" />
                <span>{busy ? "Verificando..." : "Desbloquear edición"}</span>
              </button>
            </form>
          )}

          {enabled && !isLoopback && unlocked && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <p style={{ margin: 0, fontSize: "0.83rem", color: "var(--color-texto-suave)" }}>
                Este equipo tiene permiso temporal para marcar notas, fijar alertas y ajustar prioridades. Puedes volverlo a modo solo lectura cuando termines.
              </p>
              <button type="button" className="btn btn-outline" onClick={handleLockSession}>
                <Lock size={13} aria-hidden="true" />
                <span>Bloquear en solo lectura</span>
              </button>
            </div>
          )}

          {isLoopback && (
            <form onSubmit={handleSaveServerPin} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--color-texto-suave)", lineHeight: 1.45 }}>
                Configura un PIN opcional para equipos en la red local (LAN). Las televisiones y monitores C4 seguirán viendo notas y alertas en vivo, pero necesitarán el PIN para editar estados, notas o scores. El equipo principal (localhost) siempre conserva acceso completo.
              </p>
              <input
                type="password"
                className="sug-input mono"
                value={newPin}
                onChange={(e) => setNewPin(e.target.value)}
                placeholder={enabled ? "Nuevo PIN para reemplazar (4-24 chars)" : "Definir PIN de operador LAN (4-24 chars)"}
                minLength={4}
                maxLength={24}
                required
              />
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  <ShieldCheck size={13} aria-hidden="true" />
                  <span>{enabled ? "Actualizar PIN LAN" : "Activar PIN LAN"}</span>
                </button>
                {enabled && (
                  <button
                    type="button"
                    className="btn btn-outline"
                    disabled={busy}
                    onClick={handleDisableServerPin}
                  >
                    Desactivar PIN
                  </button>
                )}
              </div>
            </form>
          )}

          {!enabled && !isLoopback && (
            <p style={{ margin: 0, fontSize: "0.83rem", color: "var(--color-texto-suave)" }}>
              El PIN LAN está desactivado. Solo el equipo principal (servidor localhost) puede activarlo o cambiarlo.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
