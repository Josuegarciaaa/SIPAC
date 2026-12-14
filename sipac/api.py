import asyncio
import hmac
import html
import io
import ipaddress
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx
import requests
import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from PIL import Image, ImageDraw
from pydantic import BaseModel

try:
    import qrcode
except ImportError:  # pragma: no cover
    qrcode = None

from ai_eval import check_providers_health, evaluate_batch, get_ai_status
from models import Item
from score import (
    COAHUILA_MUNICIPALITIES,
    COAHUILA_REGIONS,
    _detect_external_context,
    annotate_corroboration,
    apply_calibration_guards,
    build_calibrated_breakdown,
    compute_hybrid_score,
    detect_all_explicit_municipalities,
    detect_explicit_municipality,
    score_item,
)
from sources import BROWSER_HEADERS, clean_seo_noise, collect, enrich_items
from store import Store, parse_published_iso

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
CONFIG_PATH = BASE_DIR / "config.yaml"
MEDIA_CACHE_DIR = BASE_DIR / "media_cache"
MEDIA_CACHE_DIR.mkdir(exist_ok=True)
LOG = logging.getLogger("sipac.api")

_UID_RE = re.compile(r"^[a-fA-F0-9]{16,128}$")
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

_DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_env_origins = [
    o.strip().rstrip("/")
    for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]
ALLOWED_ORIGINS = _env_origins or _DEFAULT_ORIGINS
ENABLE_API_DOCS = os.environ.get("ENABLE_API_DOCS", "").strip().lower() in ("1", "true", "yes")
PANEL_ACCESS_KEY = os.environ.get("PANEL_ACCESS_KEY", "").strip()
ADMIN_LOCAL_ONLY = os.environ.get("ADMIN_LOCAL_ONLY", "true").strip().lower() not in ("0", "false", "no")

_MAX_BODY_BYTES = 65536
_MAX_URL_LENGTH = 2048
_MAX_RATE_BUCKETS = 2000

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = {}

_SEC_LOCK = threading.Lock()
_STRIKES: dict[str, deque[float]] = {}
_BANNED_IPS: dict[str, float] = {}

_ATTACK_PROBE_RE = re.compile(
    r"(?i)(\.\./|%2e%2e|\x00|<script|javascript:|union\s+select|/etc/passwd|win\.ini|\.env\b|phpinfo|wp-admin|wp-login|eval\(|cmd\.exe|powershell)"
)
_QUERY_PROBE_RE = re.compile(r"(?i)(\x00|\.\./|%2e%2e|<script|union\s+select|/etc/passwd|\.env\b)")
_SECRET_REDACT_RE = re.compile(
    r"(?i)(AIza[0-9A-Za-z\-_]{10,}|gsk_[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{10,}|Bearer\s+[0-9A-Za-z\-_.=]+|access_token=[^&\s]+)"
)
_WIN_PATH_REDACT_RE = re.compile(r"(?i)[A-Z]:\\[^\s\"']+")


def _redact_text(msg: str) -> str:
    txt = str(msg or "")
    txt = _SECRET_REDACT_RE.sub("[REDACTED]", txt)
    txt = _WIN_PATH_REDACT_RE.sub("[LOCAL_PATH]", txt)
    return txt[:300]

_CTYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/gif": ".gif",
}
_EXT_CTYPE = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".gif": "image/gif",
}


def _find_cached_media(uid: str) -> Optional[Path]:
    safe_uid = "".join(ch for ch in uid if ch.isalnum())
    if not safe_uid:
        return None
    for ext in (".jpg", ".png", ".webp", ".avif", ".gif"):
        p = MEDIA_CACHE_DIR / f"{safe_uid}{ext}"
        if p.exists() and p.stat().st_size > 256:
            return p
    return None


def _is_valid_image_magic(data: bytes) -> bool:
    """Verify real raster image magic bytes (reject SVG/HTML/JS disguised as images)."""
    if len(data) < 16:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    if any(sig in data[4:16] for sig in (b"ftypavif", b"ftypavis", b"ftypmif1")):
        return True
    return False


def _fetch_safe_image_bytes(
    url: str,
    timeout: float = 8.0,
    max_bytes: int = _MAX_IMAGE_BYTES,
    max_redirects: int = 3,
) -> Optional[tuple[bytes, str]]:
    """Fetch an external image safely with hop-by-hop SSRF validation, size cap, and magic-byte check."""
    current = html.unescape((url or "").strip())
    if not current or not _is_safe_public_url(current):
        return None
    headers = {
        "User-Agent": BROWSER_HEADERS["User-Agent"],
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "es-MX,es;q=0.9",
    }
    try:
        with httpx.Client(
            http2=True,
            follow_redirects=False,
            timeout=timeout,
            headers=headers,
        ) as client:
            for _ in range(max_redirects + 1):
                with client.stream("GET", current) as r:
                    if r.status_code in (301, 302, 303, 307, 308):
                        loc = (r.headers.get("location") or "").strip()
                        if not loc:
                            return None
                        nxt = urljoin(current, loc)
                        if not _is_safe_public_url(nxt):
                            return None
                        current = nxt
                        continue
                    if r.status_code != 200:
                        return None
                    ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                    if not ctype.startswith("image/") or ctype == "image/svg+xml":
                        return None
                    clen = r.headers.get("content-length")
                    if clen and clen.isdigit() and int(clen) > max_bytes:
                        return None
                    buf = bytearray()
                    for chunk in r.iter_bytes(chunk_size=32768):
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            return None
                    data = bytes(buf)
                    if len(data) < 256 or not _is_valid_image_magic(data):
                        return None
                    return data, ctype
            return None
    except Exception:
        return None


def cache_item_image(uid: str, url: str) -> Optional[Path]:
    """Download and persist an item's image locally so expired CDN URLs never break."""
    existing = _find_cached_media(uid)
    if existing:
        return existing
    if not _UID_RE.fullmatch(uid or ""):
        return None
    fetched = _fetch_safe_image_bytes(url)
    if not fetched:
        return None
    data, ctype = fetched
    ext = _CTYPE_EXT.get(ctype, ".jpg")
    dest = MEDIA_CACHE_DIR / f"{uid}{ext}"
    dest.write_bytes(data)
    return dest


def prune_media_cache(store: Store, keep_days: int = 10) -> int:
    """Remove cached images older than keep_days or belonging to deleted/expired notes."""
    active_uids = {
        r["uid"]
        for r in store.c.execute("SELECT uid FROM items").fetchall()
    }
    now_ts = time.time()
    max_age_sec = max(1, int(keep_days)) * 86400
    orphan_grace_sec = 120
    removed = 0
    for p in MEDIA_CACHE_DIR.iterdir():
        if not p.is_file():
            continue
        try:
            age_sec = now_ts - p.stat().st_mtime
        except OSError:
            continue
        if age_sec > max_age_sec or (p.stem not in active_uids and age_sec > orphan_grace_sec):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def _get_host_ipv4s() -> list[str]:
    """Return local LAN/VPN IPv4 addresses sorted with the primary outbound interface first."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            primary = s.getsockname()[0]
            if primary and not primary.startswith(("127.", "169.254.")):
                ips.append(primary)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith(("127.", "169.254.")) and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def _classify_lan_ip(ip: str) -> str:
    if ip.startswith("192.168."):
        return "Wi-Fi / LAN"
    if ip.startswith("26."):
        return "VPN Radmin"
    if ip.startswith(("172.", "10.")):
        return "Ethernet / Oficina"
    return "Red Local"


def _get_lan_endpoints(port: int = 5173) -> list[dict[str, str]]:
    ips = _get_host_ipv4s()
    # Prefer non-.1 physical/VPN interfaces over virtual bridge .1 gateways
    real = [ip for ip in ips if not ip.endswith(".1")]
    ordered = real if real else ips
    if not ordered:
        ordered = ips
    return [
        {
            "ip": ip,
            "url": f"http://{ip}:{port}",
            "label": _classify_lan_ip(ip),
        }
        for ip in ordered[:6]
    ]


def _get_lan_share_urls(port: int = 5173) -> list[str]:
    return [ep["url"] for ep in _get_lan_endpoints(port)]


def _build_png_bytes(uid: str) -> bytes:
    """Load cached/remote item image as clean RGB PNG bytes, or render a dark-graphite PNG card."""
    cached = _find_cached_media(uid)
    row = None
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.c.execute(
            "SELECT image, place, source, title FROM items WHERE uid=?", (uid,)
        ).fetchone()
    finally:
        store.c.close()

    if not cached and row and row["image"]:
        cached = cache_item_image(uid, row["image"])

    if cached and cached.exists():
        try:
            with Image.open(cached) as im:
                rgb = im.convert("RGB")
                buf = io.BytesIO()
                rgb.save(buf, format="PNG")
                return buf.getvalue()
        except Exception:
            pass

    # Fallback raster PNG when remote image could not be fetched
    place_txt = (row["place"] if row else "COAHUILA")[:28]
    src_txt = (row["source"] if row else "SIPAC Coahuila")[:48]
    title_txt = (row["title"] if row else "Alerta de patrullaje")[:140]
    img = Image.new("RGB", (800, 450), (23, 26, 33))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 800, 6), fill=(197, 139, 27))
    draw.rectangle((44, 56, 260, 88), fill=(143, 29, 40))
    draw.text((44, 24), "SIPAC · POLICIA CIBERNETICA Y ESTATAL COAHUILA", fill=(224, 169, 61))
    draw.text((56, 65), place_txt, fill=(255, 255, 255))
    draw.text((44, 108), src_txt, fill=(154, 164, 180))
    words = title_txt.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) > 54:
            if cur:
                lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    y = 152
    for ln in lines[:6]:
        draw.text((44, y), ln, fill=(248, 250, 252))
        y += 32
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _get_real_client_ip(request: Request) -> str:
    """Resolve real client IP, trusting ONLY rightmost XFF entry from the local Vite proxy."""
    peer = (request.client.host if request.client else "").strip()
    if peer.startswith("::ffff:"):
        peer = peer[7:]
    if peer in ("127.0.0.1", "::1"):
        xff_raw = (request.headers.get("x-forwarded-for") or "").strip()
        if xff_raw:
            parts = [p.strip() for p in xff_raw.split(",") if p.strip()]
            if parts:
                cand = parts[-1]
                if cand.startswith("::ffff:"):
                    cand = cand[7:]
                return cand
    return peer or "unknown"


def _is_non_bannable_ip(ip: str) -> bool:
    if not ip or ip == "unknown":
        return True
    return ip in ({"127.0.0.1", "::1"} | set(_get_host_ipv4s()))


def _is_local_host_request(request: Request) -> bool:
    norm_ip = _get_real_client_ip(request)
    host_ips = {"127.0.0.1", "::1"} | set(_get_host_ipv4s())
    return norm_ip in host_ips


def _has_valid_access_key(request: Request) -> bool:
    if not PANEL_ACCESS_KEY:
        return False
    provided = (request.headers.get("x-access-key") or "").strip()
    if not provided:
        auth = (request.headers.get("authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    return bool(provided and hmac.compare_digest(provided, PANEL_ACCESS_KEY))


def _require_host_or_key(request: Request):
    """Restrict admin mutations to the host PC unless PANEL_ACCESS_KEY is presented."""
    if not ADMIN_LOCAL_ONLY:
        return
    if _is_local_host_request(request):
        return
    if PANEL_ACCESS_KEY and _has_valid_access_key(request):
        return
    raise HTTPException(
        status_code=403,
        detail="Acción administrativa restringida al equipo principal",
    )


def _fallback_card_svg(place: str, source: str, title: str) -> bytes:
    p = html.escape((place or "COAHUILA")[:28])
    s = html.escape((source or "SIPAC Coahuila")[:48])
    t = html.escape((title or "Alerta de patrullaje")[:110])
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="800" height="450" viewBox="0 0 800 450">
  <rect width="800" height="450" fill="#0a192e"/>
  <rect width="800" height="6" fill="#c48712"/>
  <text x="44" y="42" fill="#f3c14b" font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" font-size="13" font-weight="700" letter-spacing="1.6">SIPAC · POLICÍA CIBERNÉTICA Y ESTATAL COAHUILA</text>
  <rect x="44" y="60" width="220" height="32" rx="4" fill="#9c2228"/>
  <text x="58" y="81" fill="#ffffff" font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" font-size="15" font-weight="700">{p}</text>
  <text x="44" y="128" fill="#cbd5e1" font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" font-size="17" font-weight="600">{s}</text>
  <foreignObject x="44" y="152" width="712" height="246">
    <div xmlns="http://www.w3.org/1999/xhtml" style="color:#ffffff;font-family:IBM Plex Sans,Segoe UI,Arial,sans-serif;font-size:29px;font-weight:700;line-height:1.3;">{t}</div>
  </foreignObject>
</svg>"""
    return svg.encode("utf-8")

_SCAN_LOCK = threading.Lock()
_SCAN_STATE = {
    "enabled": True,
    "interval_minutes": 5,
    "running": False,
    "last_scan_at": None,
    "next_scan_at": None,
    "last_result": None,
    "last_error": None,
}


class _ScanStore:
    """Non-marking store proxy used by /api/scan so patrol deduplication stays intact."""

    def __init__(self, real_store: Store, ignore_seen: bool = False):
        self._store = real_store
        self._ignore_seen = ignore_seen
        rows = real_store.c.execute(
            "SELECT uid FROM items WHERE image IS NOT NULL AND image != ''"
        ).fetchall()
        self._existing_items = {r[0] for r in rows}

    def uid(self, *parts) -> str:
        return self._store.uid(*parts)

    def seen(self, uid: str) -> bool:
        if uid in self._existing_items:
            return True
        return False if self._ignore_seen else self._store.seen(uid)


def _load_cfg():
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _get_store(cfg) -> Store:
    db_path = Path(cfg.get("database", "state.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Store(str(db_path))


_RSSHUB_HEALTH_CACHE: dict = {"ts": 0.0, "ok": False, "url": "http://127.0.0.1:1200"}


def _check_rsshub_health() -> dict:
    now = time.monotonic()
    if now - _RSSHUB_HEALTH_CACHE["ts"] < 30.0:
        return {
            "ok": bool(_RSSHUB_HEALTH_CACHE["ok"]),
            "url": _RSSHUB_HEALTH_CACHE["url"],
        }
    ok = False
    try:
        r = requests.get("http://127.0.0.1:1200/healthz", timeout=1.5)
        ok = r.status_code == 200
    except Exception:
        ok = False
    _RSSHUB_HEALTH_CACHE["ts"] = now
    _RSSHUB_HEALTH_CACHE["ok"] = ok
    return {"ok": ok, "url": "http://localhost:1200"}


def _run_db_hygiene(store: Store, cfg: dict) -> dict:
    """Repair truncated titles, strip SEO footers, remove pfbid duplicates, and backfill 5-bar breakdowns."""
    dedup = store.deduplicate_and_repair()
    for ruid in dedup.get("removed_uids", []):
        cached = _find_cached_media(ruid)
        if cached:
            try:
                cached.unlink()
            except OSError:
                pass

    rows = store.c.execute(
        "SELECT uid, source, title, url, summary, published, tags, publisher, score, axis, place, scope, criteria, matched, breakdown, ai_evaluated, ai_raw_score, ai_reason, wa_brief FROM items"
    ).fetchall()
    updated = 0
    for r in rows:
        d = dict(r)
        try:
            tags = json.loads(d.get("tags") or "[]")
        except Exception:
            tags = []
        old_title = d.get("title") or ""
        title = old_title
        summary = d.get("summary") or ""
        if title.strip().lower().startswith(("http://", "https://")):
            candidate_title = (
                (d.get("wa_brief") or "").strip()
                or (d.get("ai_reason") or "").strip()
                or clean_seo_noise(summary)
            )
            if candidate_title and not candidate_title.lower().startswith(("http://", "https://")):
                first_sent = candidate_title.split(".")[0].strip()
                title = (first_sent if len(first_sent) >= 24 else candidate_title)[:130].strip()
            else:
                src_short = (d.get("source") or "SIPAC").replace("Facebook — ", "").strip()
                title = f"Publicación detectada · {src_short}"

        tmp = Item(
            uid=d["uid"],
            source=d["source"],
            title=title,
            url=d.get("url") or "",
            summary=summary,
            published=d.get("published") or "",
            tags=tags,
            publisher=d.get("publisher") or "",
            ai_evaluated=bool(d.get("ai_evaluated")),
        )
        det_score = score_item(tmp, cfg)
        if d.get("ai_evaluated"):
            try:
                old_crit = json.loads(d.get("criteria") or "[]")
            except Exception:
                old_crit = []
            raw_ai = d.get("ai_raw_score")
            if raw_ai is None:
                raw_ai = int(d.get("score") or det_score)
            place = d.get("place") or tmp.place
            if tmp.place in ("CIBERSEGURIDAD", "NACIONAL") and place not in COAHUILA_MUNICIPALITIES:
                place = tmp.place
            else:
                all_exp = detect_all_explicit_municipalities(f"{title} {summary}", allow_ambiguous=True)
                if not all_exp:
                    place = "COAHUILA"
                elif place not in all_exp:
                    place = detect_explicit_municipality(f"{title} {summary}", allow_ambiguous=True, title=title) or "COAHUILA"
                if _detect_external_context(title, summary) == (True, False):
                    place = "COAHUILA"
            new_score, new_scope, new_crit = compute_hybrid_score(
                ai_score=int(raw_ai),
                det_score=det_score,
                title=title,
                summary=summary,
                place=place,
                scope=d.get("scope") or tmp.scope,
                matched=tmp.matched,
                criteria=old_crit or tmp.criteria,
            )
            new_bd = build_calibrated_breakdown(
                new_score, new_scope, title, summary, place, tmp.matched
            )
            new_matched = tmp.matched
            new_axis = d.get("axis") or tmp.axis
            if new_axis != tmp.axis and tmp.axis == "Ciberseguridad" and "indrive" in f"{title} {summary}".lower():
                new_axis = "Ciberseguridad"
        else:
            new_score, new_scope, new_crit = compute_hybrid_score(
                ai_score=None,
                det_score=det_score,
                title=title,
                summary=summary,
                place=tmp.place,
                scope=tmp.scope,
                matched=tmp.matched,
                criteria=tmp.criteria,
            )
            place = tmp.place
            new_bd = build_calibrated_breakdown(
                new_score, new_scope, title, summary, place, tmp.matched
            )
            new_matched = tmp.matched
            new_axis = tmp.axis

        old_bd_str = d.get("breakdown") or "{}"
        new_bd_json = json.dumps(new_bd, ensure_ascii=False)
        new_crit_json = json.dumps(new_crit, ensure_ascii=False)
        new_matched_json = json.dumps(new_matched, ensure_ascii=False)
        if (
            title != old_title
            or new_axis != (d.get("axis") or "")
            or new_score != int(d.get("score") or 0)
            or place != (d.get("place") or "")
            or new_scope != (d.get("scope") or "")
            or new_crit_json != (d.get("criteria") or "[]")
            or new_matched_json != (d.get("matched") or "[]")
            or old_bd_str in ("", "{}", "null")
            or new_bd_json != old_bd_str
        ):
            store.c.execute(
                """UPDATE items
                SET title=?, axis=?, score=?, place=?, scope=?, criteria=?, matched=?, breakdown=?
                WHERE uid=?""",
                (title, new_axis, new_score, place, new_scope, new_crit_json, new_matched_json, new_bd_json, d["uid"]),
            )
            updated += 1
    if updated:
        store.c.commit()
    return {"repaired": dedup.get("repaired", 0), "deduped": len(dedup.get("removed_uids", [])), "updated": updated}


def _run_ai_for_store(store: Store, cfg: dict, force: bool = False) -> dict:
    clause = "" if force else "WHERE ai_evaluated=0 ORDER BY published_at DESC, created_at DESC LIMIT 30"
    rows = store.c.execute(
        f"SELECT uid, source, title, url, summary, published, tags, publisher, image FROM items {clause}"
    ).fetchall()
    batch: list[dict] = []
    for r in rows:
        d = dict(r)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except Exception:
            d["tags"] = []
        batch.append(d)

    det_refreshed = 0
    if force and batch:
        for d in batch:
            tmp = Item(
                uid=d["uid"],
                source=d["source"],
                title=d.get("title") or "",
                url=d.get("url") or "",
                summary=d.get("summary") or "",
                published=d.get("published") or "",
                tags=d.get("tags") or [],
                publisher=d.get("publisher") or "",
            )
            new_score = score_item(tmp, cfg)
            store.c.execute(
                """UPDATE items
                SET score=?, axis=?, place=?, matched=?, scope=?, criteria=?, breakdown=?, ai_reason=?, ai_evaluated=0
                WHERE uid=?""",
                (
                    int(new_score),
                    tmp.axis,
                    tmp.place,
                    json.dumps(tmp.matched or [], ensure_ascii=False),
                    tmp.scope,
                    json.dumps(tmp.criteria or [], ensure_ascii=False),
                    json.dumps(tmp.breakdown or {}, ensure_ascii=False),
                    tmp.ai_reason,
                    tmp.uid,
                ),
            )
            det_refreshed += 1
        store.c.commit()

    status = get_ai_status(cfg)
    if not status["configured"]:
        return {
            "evaluated": 0,
            "deterministic_refreshed": det_refreshed,
            "configured": False,
            "ok": False,
        }
    if not batch:
        return {"evaluated": 0, "deterministic_refreshed": det_refreshed, **get_ai_status(cfg)}

    saved_ai = 0

    def _save_chunk(chunk_evals: dict[str, dict]):
        nonlocal saved_ai
        for uid, ev in chunk_evals.items():
            store.update_ai_eval(
                uid,
                ev["score"],
                ev["axis"],
                ev["place"],
                ev["reason"],
                ev["wa_brief"],
                scope=ev.get("scope", ""),
                criteria=ev.get("criteria", []),
                breakdown=ev.get("breakdown"),
                raw_ai_score=ev.get("raw_ai_score"),
            )
            saved_ai += 1

    try:
        evaluate_batch(batch, cfg, batch_size=15, on_chunk=_save_chunk)
    except Exception as exc:
        LOG.warning("Evaluación IA parcial/fallida (%d guardadas): %s", saved_ai, exc)
        if saved_ai == 0 and not force:
            raise

    return {
        "evaluated": saved_ai,
        "deterministic_refreshed": det_refreshed,
        **get_ai_status(cfg),
    }


def _execute_scan(include_seen: bool = True, only_with_image: bool = True, manual: bool = False):
    """Thread-safe scan routine that accumulates items into state.db without deleting history."""
    if not _SCAN_LOCK.acquire(blocking=False):
        return {"skipped": True, "reason": "Escaneo ya en curso"}
    _SCAN_STATE["running"] = True
    _SCAN_STATE["last_error"] = None
    try:
        cfg = _load_cfg()
        store = _get_store(cfg)
        try:
            scan_store = _ScanStore(store, ignore_seen=include_seen)
            raw_items = collect(cfg, scan_store, manual=manual)
            f = cfg.get("filters", {})
            min_score = int(f.get("min_score", 20))
            only_coahuila = bool(f.get("only_coahuila", True))
            max_age_days = max(1, int(cfg.get("max_age_days", 10)))
            media_keep_days = max(1, int(cfg.get("media_cache_keep_days", max_age_days)))
            cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()

            seen_titles = set()
            candidates = []
            for it in raw_items:
                pub_iso = parse_published_iso(it.published)
                if pub_iso and pub_iso < cutoff_iso:
                    continue
                if (it.title or "").strip().lower().startswith(("http://", "https://")):
                    clean_sum = clean_seo_noise(it.summary or "")
                    if clean_sum and not clean_sum.lower().startswith(("http://", "https://")):
                        first_s = clean_sum.split(".")[0].strip()
                        it.title = (first_s if len(first_s) >= 24 else clean_sum)[:130].strip()
                norm_title = " ".join(it.title.lower().split())
                if norm_title in seen_titles:
                    continue
                seen_titles.add(norm_title)
                it.score = score_item(it, cfg)
                if only_coahuila and not it.place:
                    continue
                req_score = max(min_score, 35) if it.place in ("CIBERSEGURIDAD", "NACIONAL") else min_score
                if it.score >= req_score:
                    candidates.append(it)

            enrich_items(candidates, max_workers=8)
            for it in candidates:
                if (it.title or "").strip().lower().startswith(("http://", "https://")):
                    clean_sum = clean_seo_noise(it.summary or "")
                    if clean_sum and not clean_sum.lower().startswith(("http://", "https://")):
                        first_s = clean_sum.split(".")[0].strip()
                        it.title = (first_s if len(first_s) >= 24 else clean_sum)[:130].strip()
                    else:
                        it.title = f"Publicación detectada · {(it.source or 'SIPAC').replace('Facebook — ', '').strip()}"

            saved = 0
            with_image = 0
            to_cache = []
            for it in candidates:
                if it.image:
                    with_image += 1
                if only_with_image and not it.image:
                    continue
                store.save_item(it, channels=[], status="detected")
                if it.image:
                    to_cache.append((it.uid, it.image))
                saved += 1

            if to_cache:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    list(pool.map(lambda pair: cache_item_image(pair[0], pair[1]), to_cache))

            pruned_uids = store.prune_items(max_age_days)
            store.prune(int(cfg.get("database_keep_days", max_age_days)))
            for puid in pruned_uids:
                cached = _find_cached_media(puid)
                if cached:
                    try:
                        cached.unlink()
                    except OSError:
                        pass
            media_pruned = prune_media_cache(store, media_keep_days)

            ai_count = 0
            if get_ai_status(cfg)["configured"]:
                try:
                    ai_res = _run_ai_for_store(store, cfg, force=False)
                    ai_count = ai_res.get("evaluated", 0)
                except Exception as exc:
                    LOG.warning("Evaluación IA durante escaneo falló: %s", exc)

            hygiene = _run_db_hygiene(store, cfg) if saved > 0 else {"deduped": 0, "repaired": 0}

            result = {
                "collected": len(raw_items),
                "relevant": len(candidates),
                "with_image": with_image,
                "saved": saved,
                "pruned": len(pruned_uids),
                "media_pruned": media_pruned,
                "ai_evaluated": ai_count,
                "deduped": hygiene.get("deduped", 0),
                "repaired": hygiene.get("repaired", 0),
            }
            _SCAN_STATE["last_scan_at"] = datetime.now(timezone.utc).isoformat()
            _SCAN_STATE["last_result"] = result
            return result
        finally:
            store.c.close()
    except Exception as exc:
        _SCAN_STATE["last_error"] = _redact_text(str(exc))
        LOG.warning("Auto-scan falló: %s", _redact_text(str(exc)))
        raise
    finally:
        _SCAN_STATE["running"] = False
        _SCAN_LOCK.release()


async def _auto_scan_loop(stop_event: asyncio.Event):
    first_boot = True
    while not stop_event.is_set():
        cfg = _load_cfg()
        if first_boot:
            first_boot = False
            try:
                def _boot_hygiene():
                    st = _get_store(cfg)
                    try:
                        return _run_db_hygiene(st, cfg)
                    finally:
                        st.c.close()

                hy = await asyncio.to_thread(_boot_hygiene)
                LOG.info("Higiene inicial de base completada: %s", hy)
            except Exception as exc:
                LOG.warning("Higiene inicial falló: %s", exc)
            try:
                await asyncio.to_thread(check_providers_health, cfg)
            except Exception as exc:
                LOG.warning("AI health check inicial falló: %s", exc)
        interval_min = max(1, int(cfg.get("auto_scan_minutes", 5)))
        _SCAN_STATE["interval_minutes"] = interval_min
        _SCAN_STATE["enabled"] = True

        try:
            res = await asyncio.to_thread(_execute_scan, True, True, False)
            LOG.info("Auto-scan (%d min) completado: %s", interval_min, res)
        except Exception as exc:
            LOG.warning("Auto-scan error: %s", exc)

        next_dt = datetime.now(timezone.utc) + timedelta(minutes=interval_min)
        _SCAN_STATE["next_scan_at"] = next_dt.isoformat()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_min * 60)
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop_event = asyncio.Event()
    task = asyncio.create_task(_auto_scan_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="SIPAC Coahuila API",
    version="3.0.0",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
)


def _apply_security_headers(resp: Response, path: str) -> Response:
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(), payment=()"
    resp.headers["Cross-Origin-Resource-Policy"] = "same-site"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if path.startswith("/api/media/") or path.startswith("/api/image-proxy"):
        resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    else:
        resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        if path.startswith("/api/") and path != "/api/lan-qr.png":
            resp.headers.setdefault("Cache-Control", "no-store, private")
            resp.headers.setdefault("Pragma", "no-cache")
    return resp


def _check_rate_limit(client_ip: str, method: str, path: str) -> bool:
    if method == "POST" and path == "/api/ai/evaluate":
        bucket_name, max_req = "ai_eval", 4
    elif method == "POST" and path == "/api/scan":
        bucket_name, max_req = "scan", 6
    elif method == "POST" and path == "/api/wa-config":
        bucket_name, max_req = "wa_cfg", 10
    elif method == "POST" and (
        path.startswith("/api/host-clipboard/") or path.startswith("/api/host-whatsapp/")
    ):
        bucket_name, max_req = "host_act", 25
    elif path == "/api/lan-qr.png":
        bucket_name, max_req = "lan_qr", 30
    elif path == "/api/image-proxy":
        bucket_name, max_req = "img_proxy", 60
    else:
        bucket_name, max_req = "api", 180

    now = time.monotonic()
    key = (client_ip, bucket_name)
    with _RATE_LOCK:
        if key not in _RATE_BUCKETS and len(_RATE_BUCKETS) >= _MAX_RATE_BUCKETS:
            stale = [
                k
                for k, dq_item in _RATE_BUCKETS.items()
                if not dq_item or (now - dq_item[-1]) >= 60.0
            ]
            for sk in stale:
                _RATE_BUCKETS.pop(sk, None)
            if len(_RATE_BUCKETS) >= _MAX_RATE_BUCKETS:
                for ok in list(_RATE_BUCKETS.keys())[:200]:
                    _RATE_BUCKETS.pop(ok, None)
        dq = _RATE_BUCKETS.get(key)
        if dq is None:
            dq = deque()
            _RATE_BUCKETS[key] = dq
        while dq and (now - dq[0]) >= 60.0:
            dq.popleft()
        if len(dq) >= max_req:
            return False
        dq.append(now)
    return True


def _origin_from_url(raw: str) -> str:
    try:
        p = urlparse(raw)
        if p.scheme and p.netloc:
            return f"{p.scheme}://{p.netloc}".rstrip("/")
    except Exception:
        pass
    return ""


def _is_allowed_host_header(host_header: str) -> bool:
    raw = (host_header or "").strip().lower()
    if not raw:
        return True
    host = ""
    if raw.startswith("["):
        end = raw.find("]")
        if end == -1:
            return False
        host = raw[1:end]
    elif ":" in raw:
        host = raw.rsplit(":", 1)[0]
    else:
        host = raw
    local_name = socket.gethostname().lower()
    if (
        host in ("localhost", "127.0.0.1", "::1", "testserver", local_name)
        or host.endswith(".local")
        or host in _get_host_ipv4s()
        or host.startswith("26.")
    ):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except Exception:
        return False


def _is_allowed_origin(origin: str) -> bool:
    if not origin:
        return True
    norm = origin.strip().rstrip("/")
    if norm in ALLOWED_ORIGINS:
        return True
    try:
        p = urlparse(norm)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False
        if p.port not in (5173, 8000, None):
            return False
        host = p.hostname.lower().strip("[]")
        local_name = socket.gethostname().lower()
        if (
            host in ("localhost", "127.0.0.1", "::1", local_name)
            or host.endswith(".local")
            or host in _get_host_ipv4s()
            or host.startswith("26.")
        ):
            return True
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except Exception:
        return False


def _record_security_event(client_ip: str, method: str, path: str, code: int, reason: str):
    now = time.monotonic()
    if not _is_non_bannable_ip(client_ip) and code in (401, 403, 413, 414, 429):
        with _SEC_LOCK:
            dq = _STRIKES.get(client_ip)
            if dq is None:
                dq = deque()
                _STRIKES[client_ip] = dq
            while dq and (now - dq[0]) >= 300.0:
                dq.popleft()
            dq.append(now)
            if len(dq) >= 12:
                _BANNED_IPS[client_ip] = now + 600.0
    try:
        st = _get_store(_load_cfg())
        try:
            st.log_security_event(client_ip, method, path, code, reason)
        finally:
            st.c.close()
    except Exception:
        pass


def _is_ip_banned(client_ip: str) -> bool:
    if _is_non_bannable_ip(client_ip):
        return False
    now = time.monotonic()
    with _SEC_LOCK:
        exp = _BANNED_IPS.get(client_ip)
        if not exp:
            return False
        if now >= exp:
            _BANNED_IPS.pop(client_ip, None)
            _STRIKES.pop(client_ip, None)
            return False
        return True


def _active_ban_count() -> int:
    now = time.monotonic()
    with _SEC_LOCK:
        expired = [ip for ip, exp in _BANNED_IPS.items() if now >= exp]
        for ip in expired:
            _BANNED_IPS.pop(ip, None)
        return len(_BANNED_IPS)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    method = request.method.upper()
    client_ip = _get_real_client_ip(request)

    host_hdr = request.headers.get("host") or ""
    if not _is_allowed_host_header(host_hdr):
        _record_security_event(client_ip, method, path, 403, f"Host no autorizado: {host_hdr[:60]}")
        return _apply_security_headers(
            JSONResponse(status_code=403, content={"detail": "Host no autorizado"}),
            path,
        )

    if _is_ip_banned(client_ip):
        return _apply_security_headers(
            JSONResponse(
                status_code=403,
                content={"detail": "IP bloqueada temporalmente por actividad sospechosa"},
            ),
            path,
        )

    if len(str(request.url)) > _MAX_URL_LENGTH:
        _record_security_event(client_ip, method, path, 414, "URL demasiado larga")
        return _apply_security_headers(
            JSONResponse(status_code=414, content={"detail": "URL demasiado larga"}),
            path,
        )

    if method in ("POST", "PUT", "PATCH"):
        clen_hdr = (request.headers.get("content-length") or "").strip()
        if clen_hdr:
            if not clen_hdr.isdigit() or int(clen_hdr) > _MAX_BODY_BYTES:
                _record_security_event(client_ip, method, path, 413, "Cuerpo excede límite permitido")
                return _apply_security_headers(
                    JSONResponse(status_code=413, content={"detail": "Cuerpo de solicitud demasiado grande"}),
                    path,
                )

    decoded_path = unquote(path)
    decoded_query = unquote(request.url.query or "")
    if _ATTACK_PROBE_RE.search(path) or _ATTACK_PROBE_RE.search(decoded_path) or _QUERY_PROBE_RE.search(decoded_query):
        _record_security_event(client_ip, method, path, 403, "Patrón de ataque bloqueado")
        return _apply_security_headers(
            JSONResponse(status_code=403, content={"detail": "Solicitud bloqueada por filtro de seguridad"}),
            path,
        )

    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin and not _is_allowed_origin(origin):
        _record_security_event(client_ip, method, path, 403, f"Origen no autorizado: {origin[:60]}")
        return _apply_security_headers(
            JSONResponse(status_code=403, content={"detail": "Origen no autorizado"}),
            path,
        )

    if method in ("POST", "PUT", "PATCH", "DELETE"):
        sec_fetch = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch == "cross-site":
            _record_security_event(client_ip, method, path, 403, "Solicitud cross-site bloqueada")
            return _apply_security_headers(
                JSONResponse(status_code=403, content={"detail": "Solicitud cross-site bloqueada"}),
                path,
            )
        if not origin:
            referer = (request.headers.get("referer") or "").strip()
            if referer and not _is_allowed_origin(_origin_from_url(referer)):
                _record_security_event(client_ip, method, path, 403, "Referer no autorizado")
                return _apply_security_headers(
                    JSONResponse(status_code=403, content={"detail": "Referer no autorizado"}),
                    path,
                )

    if (
        PANEL_ACCESS_KEY
        and method != "OPTIONS"
        and path.startswith("/api/")
        and path != "/api/security/auth-required"
    ):
        if not _has_valid_access_key(request):
            _record_security_event(client_ip, method, path, 401, "Clave de acceso inválida o ausente")
            return _apply_security_headers(
                JSONResponse(status_code=401, content={"detail": "Acceso no autorizado"}),
                path,
            )

    if method != "OPTIONS" and path.startswith("/api/"):
        if not _check_rate_limit(client_ip, method, path):
            _record_security_event(client_ip, method, path, 429, "Límite de frecuencia excedido")
            return _apply_security_headers(
                JSONResponse(
                    status_code=429,
                    content={"detail": "Demasiadas solicitudes; intenta en unos segundos"},
                    headers={"Retry-After": "60"},
                ),
                path,
            )

    response = await call_next(request)
    if response.status_code == 403 and path.startswith("/api/"):
        _record_security_event(client_ip, method, path, 403, "Acceso denegado")
    return _apply_security_headers(response, path)


app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|\[::1\]|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|26\.\d{1,3}\.\d{1,3}\.\d{1,3})(?::(5173|8000))?$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Access-Key", "Authorization"],
)


_DEFAULT_WA_CONFIG = {
    "mode": "app",
    "chatName": "CIBERNETICA SSP 2025",
    "phone": "",
    "groupUrl": "",
    "label": "CIBERNETICA SSP 2025",
}


def _read_wa_config(store: Store) -> dict[str, str]:
    raw = store.get_meta("wa_config_v2")
    if not raw:
        return dict(_DEFAULT_WA_CONFIG)
    try:
        parsed = json.loads(raw)
        mode = str(parsed.get("mode") or "app").strip().lower()
        if mode not in ("app", "group", "web"):
            mode = "app"
        chat_name = str(parsed.get("chatName") or "CIBERNETICA SSP 2025").strip()[:80]
        label = str(parsed.get("label") or chat_name or "CIBERNETICA SSP 2025").strip()[:80]
        return {
            "mode": mode,
            "chatName": chat_name or "CIBERNETICA SSP 2025",
            "phone": re.sub(r"\D", "", str(parsed.get("phone") or ""))[:20],
            "groupUrl": str(parsed.get("groupUrl") or "").strip()[:240],
            "label": label or "CIBERNETICA SSP 2025",
        }
    except Exception:
        return dict(_DEFAULT_WA_CONFIG)


def _is_safe_public_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.port not in (None, 80, 443):
            return False
        host = parsed.hostname.lower().rstrip(".")
        if (
            host in ("localhost", "localhost.localdomain")
            or host.endswith(".local")
            or host.endswith(".internal")
        ):
            return False
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_global
        except ValueError:
            pass
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        if not infos:
            return False
        for info in infos:
            addr = info[4][0].split("%")[0]
            ip = ipaddress.ip_address(addr)
            if not ip.is_global:
                return False
        return True
    except Exception:
        return False


@app.get("/api/stats")
def get_stats():
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        data = store.stats()
        counts_by_src = {s["source"]: s["count"] for s in data.get("by_source", [])}
        active_sources = [
            {
                "name": feed["name"],
                "url": "",
                "tags": feed.get("tags", []),
                "count": counts_by_src.get(feed["name"], 0),
            }
            for feed in cfg.get("sources", {}).get("rss", [])
            if feed.get("enabled", True)
        ]
        for page in cfg.get("sources", {}).get("facebook_pages", []):
            if page.get("enabled", True):
                active_sources.append(
                    {
                        "name": page["name"],
                        "url": "",
                        "tags": page.get("tags", []),
                        "count": counts_by_src.get(page["name"], 0),
                    }
                )
        data["active_sources"] = active_sources
        data["municipalities"] = COAHUILA_MUNICIPALITIES
        place_counts = {p["place"]: p["count"] for p in data.get("by_place", [])}
        data["regions"] = list(COAHUILA_REGIONS.keys())
        data["by_region"] = [
            {"region": rname, "count": sum(place_counts.get(m, 0) for m in munis)}
            for rname, munis in COAHUILA_REGIONS.items()
        ]
        data["media_cache_keep_days"] = int(cfg.get("media_cache_keep_days", 10))
        data["media_cache_files"] = sum(1 for p in MEDIA_CACHE_DIR.iterdir() if p.is_file())
        rsshub_health = _check_rsshub_health()
        data["rsshub"] = {"ok": bool(rsshub_health.get("ok")), "engine": "RSSHub Docker local"}
        data["lan_endpoints"] = _get_lan_endpoints(5173)
        data["lan_urls"] = [ep["url"] for ep in data["lan_endpoints"]]
        data["wa_config"] = _read_wa_config(store)
        data["auto_scan"] = dict(_SCAN_STATE)
        data["ai"] = {
            **get_ai_status(cfg),
            "evaluated_count": data.get("ai_evaluated_count", 0),
        }
        return data
    finally:
        store.c.close()


@app.get("/api/items")
def get_items(
    limit: int = Query(100, ge=1, le=500),
    source: Optional[str] = Query(None, max_length=80),
    min_score: int = Query(0, ge=0, le=100),
    max_score: int = Query(100, ge=0, le=100),
    hide_noise: bool = Query(False),
    q: Optional[str] = Query(None, max_length=120),
    status: Optional[str] = Query(None, max_length=80),
    axis: Optional[str] = Query(None, max_length=80),
    place: Optional[str] = Query(None, max_length=80),
    region: Optional[str] = Query(None, max_length=40),
    scope: Optional[str] = Query(None, max_length=40),
    has_image: bool = Query(False),
    sort: str = Query("recent_relevant", max_length=80),
    hours: int = Query(0, ge=0, le=720),
    only_matched: bool = Query(False),
):
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        effective_min = max(min_score, 22) if hide_noise else min_score
        region_places = COAHUILA_REGIONS.get(region) if (region and not place) else None
        items = store.list_items(
            limit=limit,
            source=source or None,
            min_score=effective_min,
            max_score=max_score,
            q=q or None,
            status=status or None,
            axis=axis or None,
            place=place or None,
            places=region_places,
            scope=scope or None,
            has_image=has_image,
            sort=sort,
            hours=hours,
            only_matched=only_matched,
        )
        items = annotate_corroboration(items)
        return {"items": items, "count": len(items)}
    finally:
        store.c.close()


class StatusPayload(BaseModel):
    status: str


@app.post("/api/items/{uid}/status")
def set_item_status(uid: str, payload: StatusPayload):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    next_status = (payload.status or "").strip().lower()
    if next_status not in ("detected", "reviewed", "dispatched"):
        raise HTTPException(status_code=400, detail="Estado no permitido")
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        updated = store.update_item_status(uid, next_status)
        if not updated:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        return {"ok": True, "uid": uid, "status": next_status}
    finally:
        store.c.close()


@app.get("/api/media/{uid}/png")
def get_item_media_png(uid: str):
    """Return the note image converted cleanly to RGB PNG bytes for clipboard/WhatsApp sharing."""
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    png_bytes = _build_png_bytes(uid)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


class HostClipPayload(BaseModel):
    text: str = ""


_CLIPBOARD_LOCK = threading.Lock()


class WaConfigPayload(BaseModel):
    mode: str = "app"
    chatName: str = "CIBERNETICA SSP 2025"
    phone: str = ""
    groupUrl: str = ""
    label: str = "CIBERNETICA SSP 2025"


@app.get("/api/wa-config")
def get_wa_config():
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        return _read_wa_config(store)
    finally:
        store.c.close()


@app.post("/api/wa-config")
def save_wa_config(payload: WaConfigPayload, request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        mode = (payload.mode or "app").strip().lower()
        if mode not in ("app", "group", "web"):
            mode = "app"
        chat_name = (payload.chatName or "CIBERNETICA SSP 2025").strip()[:80]
        label = (payload.label or chat_name or "CIBERNETICA SSP 2025").strip()[:80]
        group_url = (payload.groupUrl or "").strip()[:240]
        if group_url and not group_url.startswith(("https://chat.whatsapp.com/", "https://web.whatsapp.com/")):
            raise HTTPException(status_code=400, detail="Enlace de grupo WhatsApp inválido")
        clean = {
            "mode": mode,
            "chatName": chat_name or "CIBERNETICA SSP 2025",
            "phone": re.sub(r"\D", "", payload.phone or "")[:20],
            "groupUrl": group_url,
            "label": label or "CIBERNETICA SSP 2025",
        }
        store.set_meta("wa_config_v2", json.dumps(clean, ensure_ascii=False))
        return clean
    finally:
        store.c.close()


@app.get("/api/lan-qr.png")
def get_lan_qr_png(url: Optional[str] = Query(None, max_length=256)):
    """Render an offline QR code PNG for accessing SIPAC over the local network."""
    allowed_urls = set(_get_lan_share_urls(5173)) | {"http://localhost:5173", "http://127.0.0.1:5173"}
    target = (url or "").strip() or (_get_lan_share_urls(5173)[0] if _get_lan_share_urls(5173) else "http://localhost:5173")
    if target not in allowed_urls:
        raise HTTPException(status_code=400, detail="URL de red local no permitida")
    if qrcode is None:
        raise HTTPException(status_code=503, detail="Módulo QR no disponible")

    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(target)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#111317", back_color="#ffffff").convert("RGB")
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/host-clipboard/{uid}")
def copy_image_to_host_clipboard(uid: str, request: Request, payload: HostClipPayload | None = None):
    """On the local Windows host PC, place the note's RGB bitmap directly onto the OS clipboard."""
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    if sys.platform != "win32" or not _is_local_host_request(request):
        return {"ok": False, "host": False}

    png_bytes = _build_png_bytes(uid)
    stage_path = BASE_DIR / ".clipboard_stage.png"
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "if ($env:SIPAC_CLIP_TXT) { "
        "[System.Windows.Forms.Clipboard]::SetText($env:SIPAC_CLIP_TXT); "
        "Start-Sleep -Milliseconds 70 }; "
        "$img = [System.Drawing.Image]::FromFile($env:SIPAC_CLIP_PNG); "
        "try { [System.Windows.Forms.Clipboard]::SetImage($img) } finally { $img.Dispose() }"
    )
    with _CLIPBOARD_LOCK:
        stage_path.write_bytes(png_bytes)
        env = dict(os.environ)
        env["SIPAC_CLIP_PNG"] = str(stage_path)
        env["SIPAC_CLIP_TXT"] = ((payload.text if payload else "") or "")[:3000]
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Sta", "-Command", ps_script],
                env=env,
                capture_output=True,
                text=True,
                timeout=8,
            )
            if proc.returncode != 0:
                LOG.warning("Host clipboard fallo: %s", proc.stderr.strip()[:200])
                return {"ok": False, "host": True}
        finally:
            try:
                stage_path.unlink()
            except OSError:
                pass
    return {"ok": True, "host": True}


class HostWhatsAppPayload(BaseModel):
    text: str = ""
    chat_name: str = "CIBERNETICA SSP 2025"
    phone: str = ""
    group_url: str = ""


def _build_windows_whatsapp_uri(phone: str, group_url: str, text: str) -> tuple[str, bool]:
    g = (group_url or "").strip()
    m = re.search(r"chat\.whatsapp\.com/([A-Za-z0-9_-]{10,40})", g, flags=re.I)
    if m:
        return f"whatsapp://chat?code={m.group(1)}", True
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) >= 8:
        return f"whatsapp://send?phone={digits}&text={quote((text or '')[:1800])}", False
    return "whatsapp://", False


@app.post("/api/host-whatsapp/open/{uid}")
def open_host_windows_whatsapp(uid: str, request: Request, payload: HostWhatsAppPayload | None = None):
    """On the local Windows host PC, copy pure bitmap + seed text in Win+V and launch native WhatsApp Desktop."""
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    if sys.platform != "win32" or not _is_local_host_request(request):
        return {"ok": False, "host": False}

    text = ((payload.text if payload else "") or "")[:3000]
    phone = (payload.phone if payload else "") or ""
    group_url = (payload.group_url if payload else "") or ""
    wa_uri, direct_group = _build_windows_whatsapp_uri(phone, group_url, text)
    if not wa_uri.startswith("whatsapp://") or any(ch in wa_uri for ch in ("\r", "\n", "\x00")):
        raise HTTPException(status_code=400, detail="URI inválido")

    png_bytes = _build_png_bytes(uid)
    stage_path = BASE_DIR / ".clipboard_stage.png"
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "if ($env:SIPAC_CLIP_TXT) { "
        "[System.Windows.Forms.Clipboard]::SetText($env:SIPAC_CLIP_TXT); "
        "Start-Sleep -Milliseconds 70 }; "
        "$img = [System.Drawing.Image]::FromFile($env:SIPAC_CLIP_PNG); "
        "try { [System.Windows.Forms.Clipboard]::SetImage($img) } finally { $img.Dispose() }; "
        "Start-Process $env:SIPAC_WA_URI"
    )
    with _CLIPBOARD_LOCK:
        stage_path.write_bytes(png_bytes)
        env = dict(os.environ)
        env["SIPAC_CLIP_PNG"] = str(stage_path)
        env["SIPAC_CLIP_TXT"] = text
        env["SIPAC_WA_URI"] = wa_uri
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Sta", "-Command", ps_script],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode != 0:
                LOG.warning("Host WhatsApp launch fallo: %s", proc.stderr.strip()[:200])
                return {"ok": False, "host": True}
        finally:
            try:
                stage_path.unlink()
            except OSError:
                pass
    return {
        "ok": True,
        "host": True,
        "uri_scheme": "whatsapp://",
        "direct_group": direct_group,
    }


@app.get("/api/media/{uid}")
def get_item_media(uid: str):
    """Serve locally cached image for an item (never expires), with fallback card SVG."""
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    cached = _find_cached_media(uid)
    if cached:
        ctype = _EXT_CTYPE.get(cached.suffix.lower(), "image/jpeg")
        return Response(
            content=cached.read_bytes(),
            media_type=ctype,
            headers={
                "Cache-Control": "public, max-age=86400",
            },
        )

    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.c.execute(
            "SELECT image, place, source, title FROM items WHERE uid=?", (uid,)
        ).fetchone()
    finally:
        store.c.close()

    if row and row["image"]:
        downloaded = cache_item_image(uid, row["image"])
        if downloaded:
            ctype = _EXT_CTYPE.get(downloaded.suffix.lower(), "image/jpeg")
            return Response(
                content=downloaded.read_bytes(),
                media_type=ctype,
                headers={
                    "Cache-Control": "public, max-age=86400",
                },
            )

    svg = _fallback_card_svg(
        row["place"] if row else "COAHUILA",
        row["source"] if row else "Patrullaje",
        row["title"] if row else "Publicación",
    )
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/image-proxy")
def image_proxy(url: str = Query(..., max_length=2048)):
    clean_url = html.unescape((url or "").strip())
    if not _is_safe_public_url(clean_url):
        raise HTTPException(status_code=400, detail="URL de imagen no válida")
    fetched = _fetch_safe_image_bytes(clean_url)
    if not fetched:
        raise HTTPException(status_code=502, detail="No se pudo cargar la imagen")
    data, ctype = fetched
    return Response(
        content=data,
        media_type=ctype,
        headers={
            "Cache-Control": "public, max-age=3600",
        },
    )


@app.get("/api/facebook/posts")
def get_facebook_posts():
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not page_id or not token:
        return {
            "page_id": page_id,
            "posts": [],
            "error": "Faltan FB_PAGE_ID o FB_PAGE_TOKEN en .env",
        }
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{page_id}/posts",
            params={
                "fields": "id,message,created_time,permalink_url,full_picture",
                "limit": 20,
                "access_token": token,
            },
            timeout=15,
        )
        if r.status_code != 200:
            return {
                "page_id": page_id,
                "posts": [],
                "error": f"Meta API respondió error {r.status_code}",
            }
        data = r.json()
        return {"page_id": page_id, "posts": data.get("data", [])}
    except Exception:
        return {"page_id": page_id, "posts": [], "error": "Error al consultar Meta API"}


@app.post("/api/scan")
def run_scan(
    include_seen: bool = Query(False),
    only_with_image: bool = Query(True),
):
    return _execute_scan(
        include_seen=include_seen,
        only_with_image=only_with_image,
        manual=True,
    )


@app.get("/api/security/auth-required")
def get_security_auth_required():
    return {"auth_required": bool(PANEL_ACCESS_KEY)}


@app.get("/api/security/status")
def get_security_status(request: Request):
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        is_local = _is_local_host_request(request)
        summary = store.security_summary()
        raw_events = store.list_security_events(limit=30)
        events = []
        for ev in raw_events:
            if is_local:
                events.append(ev)
            else:
                ip_parts = str(ev.get("ip") or "").split(".")
                masked_ip = f"***.***.{ip_parts[2]}.{ip_parts[3]}" if len(ip_parts) == 4 else "remoto"
                events.append({**ev, "ip": masked_ip})
        return {
            "is_local_host": is_local,
            "controls": {
                "host_only_admin": ADMIN_LOCAL_ONLY,
                "access_key_enabled": bool(PANEL_ACCESS_KEY),
                "anti_spoof_xff": True,
                "cors_strict": True,
                "dns_rebinding_guard": True,
                "rate_limit_active": True,
                "auto_ban_active": True,
                "ssrf_guard": True,
                "csv_formula_guard": True,
                "vite_fs_lock": True,
                "no_server_banner": True,
                "csp_headers": True,
                "payload_size_limit": _MAX_BODY_BYTES,
            },
            "banned_ips_count": _active_ban_count(),
            "summary": summary,
            "events": events,
        }
    finally:
        store.c.close()


@app.post("/api/ai/evaluate")
def run_ai_evaluate(request: Request, force: bool = Query(True)):
    _require_host_or_key(request)
    cfg = _load_cfg()
    if not get_ai_status(cfg)["configured"]:
        raise HTTPException(status_code=400, detail="No hay API key de IA configurada en .env")
    store = _get_store(cfg)
    try:
        return _run_ai_for_store(store, cfg, force=force)
    except Exception as exc:
        LOG.warning("Error evaluando con IA: %s", _redact_text(str(exc)))
        raise HTTPException(status_code=502, detail="Error temporal en el motor de clasificación")
    finally:
        store.c.close()
