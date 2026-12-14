import json
import logging
import os
import re
import time
from typing import Any, Callable

import httpx

from models import Item
from score import (
    COAHUILA_MUNICIPALITIES,
    VALID_SCOPES,
    _detect_external_context,
    apply_calibration_guards,
    build_calibrated_breakdown,
    compute_hybrid_score,
    detect_all_explicit_municipalities,
    detect_explicit_municipality,
    is_noise_or_routine,
    score_item,
)

LOG = logging.getLogger("sipac.ai")

PROVIDER_DEFAULTS = {
    "gemini": {
        "env_key": "GEMINI_API_KEY",
        "model": "gemini-3.5-flash-lite",
        "label": "Gemini",
    },
    "openai": {
        "env_key": "OPENAI_API_KEY",
        "model": "gpt-4o-mini",
        "label": "OpenAI",
    },
    "groq": {
        "env_key": "GROQ_API_KEY",
        "model": "llama-3.3-70b-versatile",
        "label": "Groq",
    },
}

_VALID_AXES = {"Estatal", "Federal", "Ciberseguridad"}
_VALID_PLACES = set(COAHUILA_MUNICIPALITIES) | {"COAHUILA"}

_AI_RUNTIME: dict[str, Any] = {
    "ok": None,
    "active_provider": "",
    "active_model": "",
    "last_error": "",
}
_PROVIDER_STATUS: dict[str, dict[str, Any]] = {}


def _redact_secrets(text: str) -> str:
    """Strip API keys, Bearer tokens, and query-string credentials from logs/errors."""
    s = str(text or "")
    s = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1***", s, flags=re.I)
    s = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]+", r"\1***", s, flags=re.I)
    s = re.sub(r"\bAIza[0-9A-Za-z_\-]{10,}", "AIza***", s)
    s = re.sub(r"\bsk-[0-9A-Za-z_\-]{10,}", "sk-***", s)
    s = re.sub(r"\bgsk_[0-9A-Za-z_\-]{10,}", "gsk_***", s)
    return s

_SYSTEM_PROMPT = (
    "Eres analista senior de inteligencia de la Guardia de Patrullaje y Policía Cibernética "
    "del Estado de Coahuila, México. Evalúa cada nota usando 5 CRITERIOS ponderados y prioriza "
    "SIEMPRE lo que involucre o ponga en riesgo a MÁS PERSONAS (alcance colectivo/masivo) sobre hechos "
    "aislados de una sola persona, accidentes viales comunes, columnas de opinión o notas fuera de Coahuila.\n\n"
    "Ejes oficiales:\n"
    "- Estatal: seguridad pública y delitos dentro de Coahuila (amenazas en escuelas, menores/personas "
    "desaparecidas/Protocolo Alba, balaceras/enfrentamientos, homicidios/restos/osamentas, cobro de piso, "
    "huachicol, venta de armas/droga/clandestina, Policía Estatal/SSP, Comandante Jaguar/Capitán Hugo/"
    "Comandante Varela, CERESO/penales, Fiscalía, violencia familiar/sexual, accidentes viales, Tropa del "
    "Infierno/35/Pizza, Ricardo Mejía/Antonio Flores/Tania Flores).\n"
    "- Federal: crimen organizado/agencias federales (reclutamiento crimen organizado, terrorismo, "
    "CDN/Zetas/Cárteles, Los Chukis, El del Sombrero, Harfuch, Víctor Ruiz, Ignacio Gómez Villaseñor, "
    "Guardia Nacional, Ejército, deportaciones federales).\n"
    "- Ciberseguridad: hackeos, 'mi cuenta fue hackeada', fraudes, financieras fraudulentas en Coahuila "
    "(ej. Torre Saltillo), fraudes piramidales, extorsiones, phishing, links/correos/premios falsos, "
    "robos por plataformas, riesgos en videojuegos/grooming, filtración o venta de bases de datos personales, "
    "patrones delictivos o pornografía infantil/'Caldo de Pollo'.\n\n"
    "CRITERIOS DE EVALUACIÓN (score entero 0-100, EVITA redondear todo a múltiplos de 5 como 75, 80, 85, 90; "
    "usa números granulares reales como 87, 79, 73, 58, 41, 14):\n"
    "1) Alcance poblacional / gente involucrada (PESO MÁXIMO):\n"
    "   * 'Masivo': escuelas/alumnos, balaceras en vía pública, terrorismo, financieras fraudulentas/piramidales/"
    "filtraciones de datos masivas, campañas activas de phishing/links falsos.\n"
    "   * 'Colectivo': 3+ detenidos/víctimas/afectados, fosas/osamentas con múltiples restos, cobro de piso a "
    "comercios, pornografía infantil/redes de abuso, motines, células armadas, pipas de huachicol.\n"
    "   * 'Múltiple': 2 víctimas/detenidos/lesionados.\n"
    "   * 'Individual': 1 sola persona afectada sin riesgo expansivo.\n"
    "   * 'Informativo': opiniones, política partidista, notas sin víctimas o clima/promociones.\n"
    "2) Severidad respecto a la tabla oficial TEMAS GUARDIA PATRULLAJE.\n"
    "3) Urgencia operativa (riesgo activo / búsqueda inmediata > cateo/detención > hecho ya resuelto > opinión).\n"
    "4) Impacto territorial directo en Coahuila (Saltillo, Torreón, Piedras Negras, Monclova y sus 38 municipios; "
    "si el hecho ocurrió en otro estado como Sinaloa o Jalisco sin delito local en Coahuila, DEBE bajar fuerte).\n"
    "5) Confirmación institucional y evidencia.\n\n"
    "ESCALA ESTRICTA:\n"
    "- 85-100 (CRÍTICO): amenazas en escuelas, balaceras/enfrentamientos/bloqueos en Coahuila, accidentes o derrames "
    "con material explosivo/químico/HAZMAT en carreteras de Coahuila, siniestros viales masivos con 3+ fallecidos, "
    "cateos o operativos con 3+ detenidos y armas/droga dura, hallazgos forenses con múltiples víctimas (2+), abuso "
    "contra múltiples menores/pornografía infantil, financieras fraudulentas/filtración masiva de datos en Coahuila, "
    "o búsqueda urgente activa de menor/joven desaparecida (Alerta Amber/Protocolo Alba).\n"
    "- 68-84 (ALTO): asaltos armados a comercios con fuga de responsables, robos o fraudes recurrentes por plataformas "
    "contra comercios locales (77-83), homicidio o hallazgo sin vida de 1 persona bajo investigación (máx. 82), "
    "detención o deportación individual de alto impacto, pipa de huachicol asegurada sin enfrentamiento (máx. 79), "
    "narcomantas en otros estados que mencionen al gobernador de Coahuila (máx. 76), siniestros viales fatales con 2 "
    "víctimas o menor víctima/atropello con fuga (73-78), mandos estatales/SSP/CERESO, o extorsión/hackeo individual.\n"
    "- 45-67 (MEDIO): accidentes viales individuales de 1 adulto (58-64) o sin fallecidos (46-54), avisos preventivos "
    "o consejos generales contra estafas sin víctima ni denuncia concreta (máx. 58), denuncias vecinales, columnas de "
    "opinión/pronunciamientos sin delito activo (máx. 54), o contingencias de servicios públicos (apagones/drenaje, máx. 46).\n"
    "- 22-44 (BAJO): comunicados institucionales/convenios/operativos antialcohol/caravanas paisano sin delito (34-42), "
    "encuestas o iniciativas políticas (máx. 39), notas o cifras nacionales sin municipio ni autoridad de Coahuila (máx. 46), "
    "y notas policiacas ocurridas en otro estado como Ciudad Juárez CHIH, Guerrero, Morelos o Hidalgo (máx. 26).\n"
    "- 0-21 (MÍNIMO): invitaciones a conferencias DIF, saludos festivos, partos, libros, nutrición, clima/frente frío, "
    "conciertos, deportes, caricaturas, o noticias globales sin hecho local en Coahuila.\n\n"
    "Devuelve ÚNICAMENTE un JSON válido (arreglo de objetos) con estos campos por nota:\n"
    "- uid: el mismo uid recibido\n"
    "- score: entero granular 0-100\n"
    "- scope: exactamente 'Masivo', 'Colectivo', 'Múltiple', 'Individual' o 'Informativo'\n"
    "- criteria: arreglo de 2 a 4 etiquetas cortas en español (máx. 32 caracteres cada una), p.ej. "
    "['Alcance: Colectivo (3+)', 'Riesgo activo', 'Foco: Saltillo', 'Confirmación oficial']\n"
    "- axis: exactamente 'Estatal', 'Federal' o 'Ciberseguridad'\n"
    "- place: municipio de Coahuila en MAYÚSCULAS si el hecho ocurrió explícitamente ahí (ej. SALTILLO, "
    "TORREÓN, PIEDRAS NEGRAS, MONCLOVA, PARRAS, ARTEAGA, SAN BUENAVENTURA). Si ocurrió en otro estado o no "
    "especifica municipio de Coahuila, devuelve exactamente 'COAHUILA'.\n"
    "- reason: justificación multicriterio breve (máx. 115 caracteres en español)\n"
    "- wa_brief: 1 oración clara, factual y SIN emojis ni hashtags lista para WhatsApp, SIN prefijo de lugar"
)

_GEMINI_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-3.5-flash",
)


def _classify_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        body = (exc.response.text or "").lower()
        if code == 429:
            if "insufficient_quota" in body or "credits" in body or "billing" in body:
                return "Sin saldo"
            return "Límite 429"
        if code in (401, 403):
            return "Clave inválida"
        if code == 503:
            return "Saturado"
        return f"Error {code}"
    return "Sin conexión"


def list_configured_providers(cfg: dict[str, Any] | None = None) -> list[tuple[str, str, str]]:
    """Return ordered list of (provider, api_key, model) for all configured AI keys."""
    ai_cfg = (cfg or {}).get("ai") or {}
    env_prov = (os.environ.get("AI_PROVIDER") or "").strip().lower()
    cfg_prov = (ai_cfg.get("provider") or "").strip().lower()
    preferred = env_prov if env_prov in PROVIDER_DEFAULTS else cfg_prov
    custom_model = (os.environ.get("AI_MODEL") or ai_cfg.get("model") or "").strip()

    base_order = ["gemini", "openai", "groq"]
    order = (
        [preferred] + [p for p in base_order if p != preferred]
        if preferred in PROVIDER_DEFAULTS
        else base_order
    )

    configured: list[tuple[str, str, str]] = []
    for prov in order:
        meta = PROVIDER_DEFAULTS[prov]
        key = (os.environ.get(meta["env_key"]) or "").strip()
        if key:
            model = custom_model if (preferred == prov and custom_model) else meta["model"]
            configured.append((prov, key, model))
    return configured


def resolve_ai_config(cfg: dict[str, Any] | None = None) -> tuple[str, str, str]:
    configured = list_configured_providers(cfg)
    if configured:
        return configured[0]
    return "gemini", "", PROVIDER_DEFAULTS["gemini"]["model"]


def check_providers_health(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Probe every configured AI provider once to populate live health statuses."""
    configured = list_configured_providers(cfg)
    any_ok = False
    active_prov = ""
    active_model = ""
    last_err = ""

    for prov, api_key, model in configured:
        label = PROVIDER_DEFAULTS[prov]["label"]
        try:
            if prov == "gemini":
                cands = [model] + [m for m in _GEMINI_FALLBACK_MODELS if m != model]
                used_model = model
                ok_hit = False
                last_gem_exc: Exception | None = None
                for m in cands:
                    try:
                        with httpx.Client(timeout=12.0) as client:
                            r = client.post(
                                f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                headers={"x-goog-api-key": api_key},
                                json={
                                    "contents": [{"role": "user", "parts": [{"text": "OK"}]}],
                                    "generationConfig": {"maxOutputTokens": 2},
                                },
                            )
                            r.raise_for_status()
                        used_model = m
                        ok_hit = True
                        break
                    except Exception as gexc:
                        last_gem_exc = gexc
                if not ok_hit and last_gem_exc:
                    raise last_gem_exc
                model = used_model
            elif prov == "groq":
                with httpx.Client(timeout=12.0) as client:
                    r = client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "max_tokens": 1,
                            "messages": [{"role": "user", "content": "OK"}],
                        },
                    )
                    r.raise_for_status()
            else:
                with httpx.Client(timeout=12.0) as client:
                    r = client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "max_tokens": 1,
                            "messages": [{"role": "user", "content": "OK"}],
                        },
                    )
                    r.raise_for_status()

            _PROVIDER_STATUS[prov] = {
                "provider": prov,
                "label": label,
                "ok": True,
                "status": "OK",
                "model": model,
                "detail": "",
            }
            if not any_ok:
                any_ok = True
                active_prov = prov
                active_model = model
        except Exception as exc:
            short = _classify_error(exc)
            last_err = _redact_secrets(str(exc))[:140]
            _PROVIDER_STATUS[prov] = {
                "provider": prov,
                "label": label,
                "ok": False,
                "status": short,
                "model": model,
                "detail": last_err,
            }

    if configured:
        _AI_RUNTIME["ok"] = any_ok
        if any_ok:
            _AI_RUNTIME["active_provider"] = active_prov
            _AI_RUNTIME["active_model"] = active_model
            _AI_RUNTIME["last_error"] = ""
        else:
            _AI_RUNTIME["last_error"] = last_err
    return get_ai_status(cfg)["provider_statuses"]


def get_ai_status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    configured_list = list_configured_providers(cfg)
    is_configured = len(configured_list) > 0
    statuses = []
    for prov, _, model in configured_list:
        if prov in _PROVIDER_STATUS:
            statuses.append(dict(_PROVIDER_STATUS[prov]))
        else:
            statuses.append(
                {
                    "provider": prov,
                    "label": PROVIDER_DEFAULTS[prov]["label"],
                    "ok": True,
                    "status": "Lista",
                    "model": model,
                    "detail": "",
                }
            )

    if _AI_RUNTIME["ok"] is True and _AI_RUNTIME["active_provider"]:
        provider = _AI_RUNTIME["active_provider"]
        model = _AI_RUNTIME["active_model"]
        ok = True
    else:
        provider, _, model = resolve_ai_config(cfg)
        ok = is_configured if _AI_RUNTIME["ok"] is None else bool(_AI_RUNTIME["ok"])

    return {
        "ok": ok,
        "configured": is_configured,
        "provider": provider,
        "model": model,
        "providers": [p for p, _, _ in configured_list],
        "provider_statuses": statuses,
        "last_error": _AI_RUNTIME["last_error"],
    }


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I | re.S).strip()
    data = json.loads(text)
    if isinstance(data, dict):
        for k in ("items", "results", "evaluations", "data"):
            if isinstance(data.get(k), list):
                return data[k]
        return []
    return data if isinstance(data, list) else []


def _is_retryable_exc(exc: Exception) -> bool:
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (500, 502, 503, 504):
            return True
        if code == 429:
            body = (exc.response.text or "").lower()
            if "insufficient_quota" not in body and "credits" not in body and "billing" not in body:
                return True
    return False


def _call_gemini(prompt_json: str, api_key: str, model: str) -> list[dict[str, Any]]:
    candidates = [model] + [m for m in _GEMINI_FALLBACK_MODELS if m != model]
    payload = {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt_json}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    last_exc: Exception | None = None
    for m in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        for attempt in range(2):
            try:
                with httpx.Client(timeout=55.0) as client:
                    r = client.post(
                        url,
                        headers={"x-goog-api-key": api_key},
                        json=payload,
                    )
                    r.raise_for_status()
                    body = r.json()
                parts = body["candidates"][0]["content"]["parts"]
                text = next(
                    (p["text"] for p in parts if "text" in p and not p.get("thought")),
                    parts[0].get("text", ""),
                )
                return _extract_json_array(text)
            except Exception as exc:
                last_exc = exc
                if attempt == 0 and _is_retryable_exc(exc):
                    time.sleep(1.5)
                    continue
                LOG.warning("Gemini modelo %s falló (%s); probando siguiente...", m, _redact_secrets(str(exc)))
                break
    if last_exc:
        raise last_exc
    return []


def _call_openai_compat(
    base_url: str, prompt_json: str, api_key: str, model: str
) -> list[dict[str, Any]]:
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt_json},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            with httpx.Client(timeout=50.0) as client:
                r = client.post(base_url, headers=headers, json=payload)
                r.raise_for_status()
                body = r.json()
            text = body["choices"][0]["message"]["content"]
            return _extract_json_array(text)
        except Exception as exc:
            last_exc = exc
            if attempt == 0 and _is_retryable_exc(exc):
                time.sleep(1.5)
                continue
            raise
    if last_exc:
        raise last_exc
    return []


def _det_baseline(src_item: dict[str, Any], cfg: dict[str, Any]) -> tuple[int, str, list[str], list[str]]:
    temp = Item(
        uid=str(src_item.get("uid") or ""),
        source=str(src_item.get("source") or ""),
        title=str(src_item.get("title") or ""),
        url=str(src_item.get("url") or ""),
        summary=str(src_item.get("summary") or ""),
        published=str(src_item.get("published") or ""),
        tags=list(src_item.get("tags") or []),
        publisher=str(src_item.get("publisher") or ""),
    )
    det_score = score_item(temp, cfg or {})
    return det_score, temp.scope, temp.criteria, temp.matched


def _eval_with_provider(
    prov: str,
    api_key: str,
    model: str,
    items: list[dict[str, Any]],
    batch_size: int,
    cfg: dict[str, Any] | None = None,
    on_chunk: Callable[[dict[str, dict[str, Any]]], None] | None = None,
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    items_by_uid = {it["uid"]: it for it in items}
    cfg_dict = cfg or {}
    for idx, start in enumerate(range(0, len(items), batch_size)):
        if idx > 0 and len(items) > batch_size:
            time.sleep(0.45)
        chunk = items[start : start + batch_size]
        compact = [
            {
                "uid": it["uid"],
                "title": (it.get("title") or "")[:240],
                "summary": (it.get("summary") or "")[:380],
            }
            for it in chunk
        ]
        prompt_json = json.dumps(compact, ensure_ascii=False)
        if prov == "gemini":
            rows = _call_gemini(prompt_json, api_key, model)
        elif prov == "groq":
            rows = _call_openai_compat(
                "https://api.groq.com/openai/v1/chat/completions",
                prompt_json,
                api_key,
                model,
            )
        else:
            rows = _call_openai_compat(
                "https://api.openai.com/v1/chat/completions",
                prompt_json,
                api_key,
                model,
            )

        chunk_results: dict[str, dict[str, Any]] = {}
        for row in rows:
            uid = str(row.get("uid") or "").strip()
            if not uid:
                continue
            try:
                raw_score = max(0, min(100, int(round(float(row.get("score", 0))))))
            except Exception:
                raw_score = 20
            axis = str(row.get("axis") or "").strip()
            if axis not in _VALID_AXES:
                axis = "Estatal"
            place = str(row.get("place") or "").strip().upper()
            src_item = items_by_uid.get(uid, {})
            item_title = src_item.get("title", "") or ""
            item_summary = src_item.get("summary", "") or ""
            item_text = f"{item_title} {item_summary}"
            all_explicit = detect_all_explicit_municipalities(item_text, allow_ambiguous=True)
            if not all_explicit:
                place = "COAHUILA"
            elif place in _VALID_PLACES and place in all_explicit:
                pass
            else:
                place = detect_explicit_municipality(
                    item_text, allow_ambiguous=True, title=item_title
                ) or "COAHUILA"

            det_score, det_scope, det_criteria, det_matched = _det_baseline(src_item, cfg_dict)
            raw_scope = str(row.get("scope") or "").strip()
            if raw_scope not in VALID_SCOPES:
                raw_scope = det_scope
            raw_criteria = row.get("criteria") if isinstance(row.get("criteria"), list) else det_criteria

            score, scope, criteria = compute_hybrid_score(
                ai_score=raw_score,
                det_score=det_score,
                title=item_title,
                summary=item_summary,
                place=place,
                scope=raw_scope,
                matched=det_matched,
                criteria=raw_criteria,
            )
            if is_noise_or_routine(item_title, item_summary) and score > 19:
                score = min(score, 19)

            if _detect_external_context(item_title, item_summary) == (True, False):
                place = "COAHUILA"
            breakdown = build_calibrated_breakdown(
                score, scope, item_title, item_summary, place, det_matched
            )

            reason = str(row.get("reason") or "").strip()[:140]
            wa_brief = str(row.get("wa_brief") or "").strip()[:240]
            wa_brief = re.sub(
                r"^(?:[A-ZÁÉÍÓÚÜÑ\s]{3,25}):\s*",
                "",
                wa_brief,
            ).strip()
            ev_obj = {
                "score": score,
                "raw_ai_score": raw_score,
                "scope": scope,
                "criteria": criteria,
                "breakdown": breakdown,
                "axis": axis,
                "place": place,
                "reason": reason,
                "wa_brief": wa_brief,
            }
            chunk_results[uid] = ev_obj
            results[uid] = ev_obj

        if chunk_results and on_chunk is not None:
            on_chunk(chunk_results)
    return results


def evaluate_batch(
    items: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
    batch_size: int = 15,
    on_chunk: Callable[[dict[str, dict[str, Any]]], None] | None = None,
) -> dict[str, dict[str, Any]]:
    """Evaluate items via configured AI providers with automatic fallback and chunked persistence."""
    providers = list_configured_providers(cfg)
    if not providers or not items:
        return {}

    collected: dict[str, dict[str, Any]] = {}
    last_exc: Exception | None = None
    for prov, api_key, model in providers:
        remaining = [it for it in items if it["uid"] not in collected]
        if not remaining:
            break
        label = PROVIDER_DEFAULTS[prov]["label"]
        try:
            res = _eval_with_provider(
                prov, api_key, model, remaining, batch_size, cfg=cfg, on_chunk=on_chunk
            )
            collected.update(res)
            _PROVIDER_STATUS[prov] = {
                "provider": prov,
                "label": label,
                "ok": True,
                "status": "OK",
                "model": model,
                "detail": "",
            }
            _AI_RUNTIME["ok"] = True
            _AI_RUNTIME["active_provider"] = prov
            _AI_RUNTIME["active_model"] = model
            _AI_RUNTIME["last_error"] = ""
            if len(collected) >= len(items):
                return collected
        except Exception as exc:
            last_exc = exc
            safe_msg = _redact_secrets(str(exc))
            _PROVIDER_STATUS[prov] = {
                "provider": prov,
                "label": label,
                "ok": False,
                "status": _classify_error(exc),
                "model": model,
                "detail": safe_msg[:140],
            }
            LOG.warning("AI provider %s falló (%s); probando respaldo...", prov, safe_msg)

    if collected:
        return collected

    _AI_RUNTIME["ok"] = False
    _AI_RUNTIME["last_error"] = _redact_secrets(str(last_exc))[:180] if last_exc else "Error desconocido"
    if last_exc:
        raise last_exc
    return {}
