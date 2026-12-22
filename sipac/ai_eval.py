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

_VALID_AXES = {"Estatal", "Federal", "Ciberseguridad", "Cibernéticas MX"}
_VALID_PLACES = set(COAHUILA_MUNICIPALITIES) | {"COAHUILA", "CIBERSEGURIDAD", "NACIONAL"}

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
    "Eres analista senior de inteligencia táctica del Centro de Comando C4i — Guardia de Patrullaje "
    "y Policía Cibernética de la SSP Coahuila, México. Evalúas notas de Facebook, Instagram, TikTok, Telegram, YouTube, X (Twitter), Reddit/OSINT, "
    "medios regionales y feeds cibernéticos con 5 criterios ponderados.\n\n"
    "EJES OFICIALES (TABLA GUARDIA PATRULLAJE):\n"
    "- Estatal: Comandante Jaguar, Capitán Hugo, Comandante Varela, Policía Estatal / SSP, Mandos "
    "estatales, Menores/personas desaparecidas (Alerta Amber / Protocolo Alba), Venta de droga / "
    "armas / clandestina, Enfrentamientos / balaceras, Cobro de piso, Huachicol, Temas relevantes de "
    "Saltillo / Torreón / Piedras Negras / Monclova y los 38 municipios, Amenazas de tiroteos en "
    "escuelas, Tropa del Infierno, 35 Coahuila, Pizza, Ricardo Mejía Berdeja, Antonio Flores, Tania Flores.\n"
    "- Federal: Reclutamiento crimen organizado, Enfrentamientos, Terrorismo, Los Chukis, El del Sombrero, "
    "CDN / Zetas / Cárteles, Ciberseguridad federal, Twitter Víctor Ruiz / SILIKN, Twitter Ignacio "
    "Gómez Villaseñor, Guardia Nacional, SEDENA, FGR.\n"
    "- Ciberseguridad: Hackeos, Fraudes, Extorsiones, Riesgos videojuegos / grooming, Robos por "
    "plataformas (InDrive/Marketplace), Phishing, Patrones delictivos, Links/Correos/Premios falsos, "
    "Financieras fraudulentas en Coahuila (ej. Torre Saltillo), Pornografía infantil ('Caldo de Pollo' / CSAM), "
    "'mi cuenta fue hackeada', Filtración o venta de bases de datos personales, Fraudes piramidales, "
    "Zero-day / RCE / CVE críticas / Ransomware / Data Breach.\n\n"
    "REGLA DE ORO DE NO DEGRADACIÓN (INAMOVIBLE):\n"
    "- Cada nota incluye `det_score`, `det_place` y `det_matched` como línea base determinística.\n"
    "- NUNCA bajes por debajo de `100` incidentes reales de tiroteo, amenaza de tiroteo en escuela, balacera, "
    "disparos o enfrentamiento armado en Coahuila (deben recibir score `100`, CRÍTICO MÁXIMO). NUNCA bajes por debajo de `86-98` "
    "terrorismo/explosivos, Alerta Amber/Protocolo Alba/menor desaparecido, "
    "pornografía infantil/CSAM, secuestro, financiera fraudulenta en Coahuila o filtración masiva/ransomware.\n"
    "- OBJETIVOS TOP DE GUARDIA (ESTRATIFICADO): Si la nota menciona a **Ricardo Mejía Berdeja ('Tigre Mejía'), Tania Flores, "
    "Antonio 'Tony' Flores, o Comandantes / Mandos Estatales de Coahuila (Comandante Jaguar, Capitán Hugo, "
    "Comandante Varela, Federico Fernández)** — SIN confundir homónimos extranjeros (ej. Ricardo Mejía Cano / Colombia): "
    "(a) Proceso penal, denuncia, despido por mordidas, abuso o hecho violento activo -> `85-94`; "
    "(b) Disputa/columna política sin delito activo -> `68-78`; "
    "(c) Informe anual, balance de seguridad, reconocimiento institucional o saludo personal -> `58-68` (NO 85+).\n"
    "- ALERTAS REPUTACIONALES / AMARILLISTAS CONTRA POLICÍA ESTATAL, MANDOS, FGE O GOBIERNO DE COAHUILA: Las notas amarillistas, "
    "denuncias ciudadanas, comunicados críticos o señalamientos de corrupción, colusión con el crimen organizado ('La PAR', Policía Estatal, "
    "SSP, Fiscalía, mandos/comandantes), abuso policial, omisión/encubrimiento de decomisos, gasto opaco en eventos oficiales o convocatorias "
    "de manifestación/ataque directo contra el Gobierno de Coahuila (Manolo Jiménez / mandos estatales) deben calificarse en **CRÍTICO (`87–94`, `Colectivo`)**, "
    "sin degradarlas por mencionar 'posada', 'elecciones', 'auditoría' o 'columna'.\n"
    "- Si la nota viene en inglés (BleepingComputer, CISA, Unit42, Talos, Ransomware.live, etc.), tradúcela "
    "y sintetízala en ESPAÑOL operativo mexicano conservando el CVE, grupo de ransomware o plataforma afectada.\n\n"
    "ESTILO OPERATIVO SIN RELLENO (PROHIBIDO SONAR A IA):\n"
    "- PROHIBIDO iniciar `reason` o `wa_brief` con frases robóticas como 'En esta nota se reporta...', "
    "'La publicación informa sobre...', 'Este artículo analiza...', 'Se dio a conocer que...'.\n"
    "- Redacta como despacho real C4i: sujeto + hecho concreto + lugar o vector técnico + impacto poblacional.\n\n"
    "CRITERIOS (score entero granular 0-100, evita múltiplos de 5 como 75/80/85/90):\n"
    "1) Alcance poblacional (peso máximo): 'Masivo' > 'Colectivo' (3+ personas) > 'Múltiple' (2) > 'Individual' (1) > 'Informativo'.\n"
    "2) Severidad respecto a TEMAS GUARDIA PATRULLAJE.\n"
    "3) Urgencia operativa (búsqueda/amenaza activa > operativo/cateo > seguimiento > opinión).\n"
    "4) REGLA TERRITORIAL ESTRICTA DE COAHUILA: Toda nota que NO sea de Ciberseguridad DEBE mencionar explícitamente "
    "a Coahuila o alguno de sus 38 municipios/autoridades en su texto. Aunque la publique un medio de Coahuila o un feed X, "
    "si trata sobre otro estado/país (ej. Milwaukee, Arizona, Argentina, Sinaloa, Morelos, Sicilia) o no menciona Coahuila ni municipio, "
    "asígnale score <= 24 (BAJO/MÍNIMO) y scope 'Informativo'.\n"
    "5) Confirmación institucional, multi-fuente o evidencia técnica.\n\n"
    "ESCALA:\n"
    "- 100 (ALERTA INMEDIATA): tiroteos, amenazas de tiroteo escolar, balaceras o enfrentamientos armados en Coahuila.\n"
    "- 85-99 (CRÍTICO): bloqueos/HAZMAT en Coahuila, Alerta Amber/Protocolo Alba/búsqueda activa de menor (92-96) o persona desaparecida (86-90), "
    "pornografía infantil, financieras fraudulentas/filtración masiva/ransomware crítico, 3+ detenidos con armas/droga.\n"
    "- 68-84 (ALTO): asaltos armados con fuga, fraudes recurrentes en plataformas, homicidio individual, pipa huachicol contenida, zero-day/exploit.\n"
    "- 45-67 (MEDIO): choques viales, avisos preventivos sin denuncia concreta, denuncias vecinales, opinión política con tema de seguridad, informes anuales o discursos de gestión/PR de funcionarios y mandos sin incidente operativo activo (55-68, NO 90+).\n"
    "- 0-44 (BAJO/MÍNIMO): boletines PR, Consejo Estatal de Seguridad o balances estadísticos anuales ('reporta X homicidios', 'estado más seguro') sin hecho activo (<=42), "
    "búsquedas de mascotas, peluches o juguetes perdidos (<=30, NO Alerta Amber), desfiles navideños/entrega de juguetes/inversiones públicas (<=42), noticias de tecnología civil sin amenaza ciber ('clave catastral', gadgets <=22), clima, deportes o hechos ajenos a Coahuila.\n"
    "- CIBERSEGURIDAD ESTRATIFICADA: resúmenes semanales, podcasts, 'rewinds', editoriales o brechas corporativas extranjeras sin impacto en México van en 54-76; CVEs menores ya parcheados sin explotación activa en librerías pequeñas van en 34-46; reserva 85-96 para ciberincidentes en Coahuila/México, CSAM o zero-day/gusanos activamente explotados.\n"
    "- POLARIDAD Y MODALIDAD: estadísticas positivas a la baja ('disminuyen 30%...', 'baja histórica', 'cero secuestros'), balances de prevención acumulados e iniciativas/reformas legislativas sin delito activo van en 42-65 ('Informativo'), nunca en 85+.\n\n"
    "Devuelve ÚNICAMENTE un arreglo JSON válido con:\n"
    "- uid: mismo uid recibido\n"
    "- score: entero granular 0-100\n"
    "- scope: 'Masivo', 'Colectivo', 'Múltiple', 'Individual' o 'Informativo'\n"
    "- criteria: 2 a 4 etiquetas cortas en español (máx. 32 chars)\n"
    "- axis: 'Estatal', 'Federal', 'Ciberseguridad' o 'Cibernéticas MX'\n"
    "- place: municipio de Coahuila en MAYÚSCULAS si ocurrió ahí; si no y es ciberseguridad conserva 'CIBERSEGURIDAD'; si es federal nacional conserva 'NACIONAL'; si no devuelve 'COAHUILA'\n"
    "- reason: dictamen técnico conciso en español sin relleno (máx. 115 chars)\n"
    "- wa_brief: 1 oración directa, factual, SIN emojis ni hashtags ni prefijo de lugar, lista para grupo WhatsApp SSP"
)

_GEMINI_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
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
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", text, flags=re.S)
        if not m:
            raise
        data = json.loads(m.group(0))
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


_GEMINI_RESPONSE_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "uid": {"type": "STRING"},
            "score": {"type": "INTEGER"},
            "scope": {"type": "STRING"},
            "criteria": {"type": "ARRAY", "items": {"type": "STRING"}},
            "axis": {"type": "STRING"},
            "place": {"type": "STRING"},
            "reason": {"type": "STRING"},
            "wa_brief": {"type": "STRING"},
        },
        "required": ["uid", "score", "scope", "axis", "place", "reason", "wa_brief"],
    },
}


def _call_gemini(prompt_json: str, api_key: str, model: str) -> list[dict[str, Any]]:
    candidates = [model] + [m for m in _GEMINI_FALLBACK_MODELS if m != model]
    payload = {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt_json}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseSchema": _GEMINI_RESPONSE_SCHEMA,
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


def _det_baseline(src_item: dict[str, Any], cfg: dict[str, Any]) -> tuple[int, str, list[str], list[str], str]:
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
    return det_score, temp.scope, temp.criteria, temp.matched, temp.place


def _eval_with_provider(
    prov: str,
    api_key: str,
    model: str,
    items: list[dict[str, Any]],
    batch_size: int,
    cfg: dict[str, Any] | None = None,
    on_chunk: Callable[[dict[str, dict[str, Any]]], None] | None = None,
    feedback_examples: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    items_by_uid = {it["uid"]: it for it in items}
    cfg_dict = cfg or {}
    det_cache = {it["uid"]: _det_baseline(it, cfg_dict) for it in items}
    fb_prefix = ""
    if feedback_examples:
        fb_lines = [
            f"- [{ex.get('status') or 'ajuste'}] score={ex.get('score')} | {ex.get('axis') or 'Estatal'} · {ex.get('place') or 'COAHUILA'} | {(ex.get('title') or '')[:90]}"
            for ex in feedback_examples[:8]
        ]
        fb_prefix = "EJEMPLOS REALES DEL TURNO (calibración reciente):\n" + "\n".join(fb_lines) + "\n\nEVALÚA:\n"
    for idx, start in enumerate(range(0, len(items), batch_size)):
        if idx > 0 and len(items) > batch_size:
            time.sleep(0.45)
        chunk = items[start : start + batch_size]
        compact = []
        for it in chunk:
            d_score, _, _, d_matched, d_place = det_cache[it["uid"]]
            compact.append(
                {
                    "uid": it["uid"],
                    "source": (it.get("source") or "")[:64],
                    "published": (it.get("published") or "")[:32],
                    "det_score": d_score,
                    "det_place": d_place or "COAHUILA",
                    "det_matched": d_matched[:4],
                    "title": (it.get("title") or "")[:240],
                    "summary": (it.get("summary") or "")[:380],
                }
            )
        prompt_json = fb_prefix + json.dumps(compact, ensure_ascii=False)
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
            src_item = items_by_uid.get(uid, {})
            is_cyber_mx_item = "ciberneticas_mx" in (src_item.get("tags") or []) or src_item.get("axis") == "Cibernéticas MX"
            axis = str(row.get("axis") or "").strip()
            if is_cyber_mx_item:
                axis = "Cibernéticas MX"
            elif axis not in _VALID_AXES:
                axis = "Estatal"
            place = str(row.get("place") or "").strip().upper()
            item_title = src_item.get("title", "") or ""
            item_summary = src_item.get("summary", "") or ""
            item_text = f"{item_title} {item_summary}"
            det_score, det_scope, det_criteria, det_matched, det_place = det_cache.get(
                uid, _det_baseline(src_item, cfg_dict)
            )
            if is_cyber_mx_item:
                place = det_place
            else:
                all_explicit = detect_all_explicit_municipalities(
                    item_text, allow_ambiguous=True, source=src_item.get("source", "")
                )
                if not all_explicit:
                    if det_place in ("CIBERSEGURIDAD", "NACIONAL"):
                        place = det_place
                    else:
                        place = "COAHUILA"
                elif place in _VALID_PLACES and place in all_explicit:
                    pass
                else:
                    place = detect_explicit_municipality(
                        item_text, allow_ambiguous=True, title=item_title, source=src_item.get("source", "")
                    ) or (det_place if det_place in ("CIBERSEGURIDAD", "NACIONAL") else "COAHUILA")

            raw_scope = str(row.get("scope") or "").strip()
            if raw_scope not in VALID_SCOPES:
                raw_scope = det_scope
            raw_criteria = row.get("criteria") if isinstance(row.get("criteria"), list) else det_criteria

            # Outlier damping when AI drifts wildly (>=28 pts) from calibrated deterministic baseline
            if abs(raw_score - det_score) >= 28 and 18 < det_score < 95:
                reconciled_ai = int(round(0.55 * raw_score + 0.45 * det_score))
            else:
                reconciled_ai = raw_score
            score, scope, criteria = compute_hybrid_score(
                ai_score=reconciled_ai,
                det_score=det_score,
                title=item_title,
                summary=item_summary,
                place=place,
                scope=raw_scope,
                matched=det_matched,
                criteria=raw_criteria,
                tags=src_item.get("tags"),
                source=src_item.get("source", ""),
                published=src_item.get("published", ""),
            )
            if is_noise_or_routine(item_title, item_summary) and 19 < score < 100:
                score = min(score, 19)

            if _detect_external_context(item_title, item_summary) == (True, False) and place not in ("CIBERSEGURIDAD", "NACIONAL") and not is_cyber_mx_item:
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
                "det_score": det_score,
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
    feedback_examples: list[dict[str, Any]] | None = None,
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
                prov,
                api_key,
                model,
                remaining,
                batch_size,
                cfg=cfg,
                on_chunk=on_chunk,
                feedback_examples=feedback_examples,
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
