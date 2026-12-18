import csv
import html
import io
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel


class OperatorPinUpdatePayload(BaseModel):
    enabled: bool = False
    pin: str = ""


class OperatorPinVerifyPayload(BaseModel):
    pin: str = ""


class AiBackfillPayload(BaseModel):
    limit: int = 60


def build_operations_router(
    *,
    load_cfg: Callable,
    get_store: Callable,
    get_read_store: Callable,
    get_real_client_ip: Callable,
    is_loopback_ip: Callable,
    run_ai_backfill: Callable,
    invalidate_stats_cache: Callable,
    get_ai_pending_count: Callable,
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/audit-log")
    def get_audit_log(limit: int = Query(120, ge=1, le=500)):
        cfg = load_cfg()
        store = get_read_store(cfg)
        return {"items": store.list_audit_log(limit)}

    @router.get("/api/shift-handover")
    def shift_handover(
        format: str = Query("json"),
        hours: int = Query(12, ge=2, le=72),
    ):
        cfg = load_cfg()
        store = get_read_store(cfg)
        data = store.get_shift_handover_data(hours=hours)
        fmt = (format or "json").strip().lower()
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")

        if fmt == "csv":
            buf = io.StringIO()
            # UTF-8 BOM so Microsoft Excel opens Spanish accents cleanly
            buf.write("\ufeff")
            writer = csv.writer(buf)
            writer.writerow(["Seccion", "Fecha/Hora", "Score", "Municipio", "Eje", "Estado", "Atendido por", "Fuente", "Titulo", "Nota interna", "Enlace"])
            for sec, rows in (
                ("FIJADA", data["pinned"]),
                ("ENVIADA WA", data["dispatched"]),
                ("CRITICA 85+", data["critical"]),
            ):
                for it in rows:
                    writer.writerow([
                        sec,
                        it.get("published_at") or it.get("created_at") or "",
                        it.get("score", 0),
                        it.get("place") or "COAHUILA",
                        it.get("axis") or "",
                        it.get("status") or "",
                        it.get("handled_by") or "",
                        it.get("source") or "",
                        it.get("title") or "",
                        it.get("operator_note") or "",
                        it.get("url") or "",
                    ])
            writer.writerow([])
            writer.writerow(["AUDITORIA", "Hora", "Operador", "Accion", "Detalle"])
            for ev in data["audit_log"]:
                writer.writerow([
                    "AUDITORIA",
                    ev.get("ts") or "",
                    ev.get("operator") or "",
                    ev.get("action") or "",
                    ev.get("detail") or "",
                ])
            return Response(
                content=buf.getvalue().encode("utf-8"),
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="acta_relevo_sipac_{stamp}.csv"',
                },
            )

        if fmt == "html":
            def _esc(val: object) -> str:
                return html.escape(str(val or ""))

            def _item_rows(rows: list[dict]) -> str:
                if not rows:
                    return '<tr><td colspan="6" style="color:#64748b;text-align:center;padding:12px;">Sin registros en esta ventana</td></tr>'
                parts = []
                for it in rows:
                    url = str(it.get("url") or "")
                    safe_href = _esc(url) if url.startswith(("http://", "https://")) else "#"
                    note_html = (
                        f'<div style="color:#0369a1;font-size:11px;margin-top:2px;">Nota: {_esc(it.get("operator_note"))}</div>'
                        if it.get("operator_note")
                        else ""
                    )
                    parts.append(
                        "<tr>"
                        f'<td style="font-weight:700;text-align:center;">{int(it.get("score") or 0)}</td>'
                        f'<td>{_esc(it.get("place") or "COAHUILA")}</td>'
                        f'<td>{_esc(it.get("axis") or "")}</td>'
                        f'<td><a href="{safe_href}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;text-decoration:none;font-weight:600;">{_esc(it.get("title"))}</a>'
                        f'<div style="color:#64748b;font-size:11px;">{_esc(it.get("source"))}</div>{note_html}</td>'
                        f'<td>{_esc(it.get("status"))}</td>'
                        f'<td>{_esc(it.get("handled_by") or "—")}</td>'
                        "</tr>"
                    )
                return "".join(parts)

            spikes_html = ""
            if data["spikes"]:
                items_sp = "".join(
                    f'<li><strong>{_esc(sp["label"])}</strong> ({_esc(sp["kind"])}): {sp["count_2h"]} notas en 2 h (promedio {sp["baseline_2h"]} · ×{sp["ratio"]})</li>'
                    for sp in data["spikes"]
                )
                spikes_html = (
                    '<section style="border:1px solid #f59e0b;background:#fffbeb;padding:10px 14px;border-radius:6px;margin-bottom:16px;">'
                    '<h2 style="margin:0 0 6px;font-size:14px;color:#92400e;">Picos / Anomalías Activas (últimas 2 h)</h2>'
                    f'<ul style="margin:0;padding-left:18px;font-size:13px;color:#78350f;">{items_sp}</ul></section>'
                )

            audit_rows = "".join(
                "<tr>"
                f'<td style="font-family:monospace;font-size:11px;white-space:nowrap;">{_esc((ev.get("ts") or "")[:19].replace("T", " "))}</td>'
                f'<td><strong>{_esc(ev.get("operator"))}</strong></td>'
                f'<td>{_esc(ev.get("action"))}</td>'
                f'<td>{_esc(ev.get("detail"))}</td>'
                "</tr>"
                for ev in data["audit_log"]
            ) or '<tr><td colspan="4" style="color:#64748b;text-align:center;padding:10px;">Sin movimientos registrados</td></tr>'

            doc = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8" />
<title>Acta de Relevo de Turno — SIPAC Coahuila ({_esc(stamp)})</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #0f172a; margin: 24px; line-height: 1.4; }}
  h1 {{ margin: 0 0 4px; font-size: 20px; }}
  h2 {{ margin: 18px 0 8px; font-size: 14px; text-transform: uppercase; letter-spacing: .04em; color: #1e3a5f; border-bottom: 2px solid #cbd5e1; padding-bottom: 4px; }}
  .meta {{ color: #475569; font-size: 12px; margin-bottom: 16px; }}
  .kpi {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }}
  .kpi div {{ border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 12px; min-width: 120px; background: #f8fafc; }}
  .kpi strong {{ display: block; font-size: 18px; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 12px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #e2e8f0; font-size: 11px; text-transform: uppercase; }}
  .sign {{ display: flex; gap: 40px; margin-top: 32px; }}
  .sign div {{ flex: 1; border-top: 1px solid #0f172a; padding-top: 6px; font-size: 12px; color: #334155; }}
</style>
</head>
<body>
  <h1>Acta de Relevo de Turno — SIPAC Coahuila</h1>
  <div class="meta">Generada: {_esc(datetime.now().strftime('%d/%m/%Y %H:%M'))} · Ventana analizada: últimas {hours} horas · Policía Cibernética y Estatal</div>
  <div class="kpi">
    <div><span>Notas fijadas</span><strong>{len(data["pinned"])}</strong></div>
    <div><span>Enviadas WhatsApp</span><strong>{len(data["dispatched"])}</strong></div>
    <div><span>Críticas (85+)</span><strong>{len(data["critical"])}</strong></div>
    <div><span>Movimientos auditoría</span><strong>{len(data["audit_log"])}</strong></div>
  </div>
  {spikes_html}
  <h2>1. Notas Fijadas en Seguimiento</h2>
  <table><thead><tr><th>Score</th><th>Municipio</th><th>Eje</th><th>Titular / Fuente</th><th>Estado</th><th>Atendido por</th></tr></thead><tbody>{_item_rows(data["pinned"])}</tbody></table>
  <h2>2. Notas Enviadas al Grupo WhatsApp ({hours} h)</h2>
  <table><thead><tr><th>Score</th><th>Municipio</th><th>Eje</th><th>Titular / Fuente</th><th>Estado</th><th>Atendido por</th></tr></thead><tbody>{_item_rows(data["dispatched"])}</tbody></table>
  <h2>3. Alertas Críticas 85+ ({hours} h)</h2>
  <table><thead><tr><th>Score</th><th>Municipio</th><th>Eje</th><th>Titular / Fuente</th><th>Estado</th><th>Atendido por</th></tr></thead><tbody>{_item_rows(data["critical"])}</tbody></table>
  <h2>4. Bitácora de Auditoría Reciente</h2>
  <table><thead><tr><th>Fecha/Hora UTC</th><th>Operador</th><th>Acción</th><th>Detalle</th></tr></thead><tbody>{audit_rows}</tbody></table>
  <div class="sign">
    <div>Entrega turno (Nombre y firma)</div>
    <div>Recibe turno (Nombre y firma)</div>
  </div>
</body>
</html>"""
            return HTMLResponse(
                content=doc,
                headers={
                    "Content-Disposition": f'attachment; filename="acta_relevo_sipac_{stamp}.html"',
                },
            )

        return data

    @router.get("/api/security/pin-status")
    def get_pin_status(request: Request):
        cfg = load_cfg()
        store = get_read_store(cfg)
        ip = get_real_client_ip(request)
        loopback = bool(is_loopback_ip(ip))
        pin_cfg = store.get_operator_pin_config()
        hdr_pin = (request.headers.get("x-operator-pin") or "").strip()
        unlocked = True if (not pin_cfg["enabled"] or loopback) else store.verify_operator_pin(hdr_pin)
        return {
            "enabled": pin_cfg["enabled"],
            "is_loopback": loopback,
            "requires_pin": bool(pin_cfg["enabled"] and not loopback),
            "unlocked": unlocked,
        }

    @router.post("/api/security/operator-pin")
    def update_operator_pin(payload: OperatorPinUpdatePayload, request: Request):
        ip = get_real_client_ip(request)
        if not is_loopback_ip(ip):
            raise HTTPException(
                status_code=403,
                detail="Solo el equipo servidor (localhost) puede activar o cambiar el PIN LAN.",
            )
        cfg = load_cfg()
        store = get_store(cfg)
        try:
            if not payload.enabled:
                store.set_operator_pin("")
                store.log_audit_event("", "Servidor Local", "pin_lan", "PIN LAN desactivado")
                return {"ok": True, "enabled": False}
            clean_pin = (payload.pin or "").strip()
            if len(clean_pin) < 4 or len(clean_pin) > 24:
                raise HTTPException(
                    status_code=400,
                    detail="El PIN debe tener entre 4 y 24 caracteres.",
                )
            store.set_operator_pin(clean_pin)
            store.log_audit_event("", "Servidor Local", "pin_lan", "PIN LAN activado/actualizado")
            return {"ok": True, "enabled": True}
        finally:
            store.close()

    @router.post("/api/security/verify-pin")
    def verify_pin(payload: OperatorPinVerifyPayload):
        cfg = load_cfg()
        store = get_read_store(cfg)
        ok = store.verify_operator_pin(payload.pin or "")
        if not ok:
            raise HTTPException(status_code=403, detail="PIN incorrecto")
        return {"ok": True}

    @router.post("/api/ai/backfill")
    def ai_backfill_endpoint(payload: AiBackfillPayload):
        cfg = load_cfg()
        res = run_ai_backfill(cfg, max(10, min(120, int(payload.limit))))
        invalidate_stats_cache()
        res["pending_after"] = get_ai_pending_count(cfg)
        return res

    return router
