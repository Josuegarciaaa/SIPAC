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
import sqlite3
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlparse, urlunparse

import httpx
import requests
import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel

try:
    import qrcode
except ImportError:  # pragma: no cover
    qrcode = None

from ai_eval import check_providers_health, evaluate_batch, get_ai_status
from dispatch import telegram as _dispatch_telegram
from models import Item
from score import (
    COAHUILA_MUNICIPALITIES,
    COAHUILA_REGIONS,
    _compute_affinity_delta,
    _detect_external_context,
    _match_best_pattern_72h,
    annotate_corroboration,
    apply_calibration_guards,
    build_calibrated_breakdown,
    compute_effective_score,
    compute_hybrid_score,
    detect_all_explicit_municipalities,
    detect_explicit_municipality,
    has_explicit_coahuila_anchor,
    score_item,
)
from sources import BROWSER_HEADERS, clean_seo_noise, collect, enrich_items, probe_single_rss_feed
from store import _DB_WRITE_LOCK, Store, _sql_norm, classify_media_channel, parse_published_iso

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

_RED_ALERT_LOCK = threading.Lock()
_RED_ALERT_DISPATCHED_UIDS: set[str] = set()


def _mask_secret(val: str, head: int = 6, tail: int = 4) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if len(s) <= head + tail + 2:
        return "*" * max(4, len(s))
    return f"{s[:head]}…{s[-tail:]}"


def _read_alert_channels_raw(store: Store) -> dict:
    """Load Telegram/Webhook external alert configuration from store meta with env fallback."""
    env_tg_tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    env_tg_chat = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    env_wh = (
        os.environ.get("ALERT_WEBHOOK_URL")
        or os.environ.get("DISCORD_WEBHOOK_URL")
        or ""
    ).strip()
    base = {
        "enabled": True,
        "notify_score_100": True,
        "notify_watch": True,
        "telegram_bot_token": env_tg_tok,
        "telegram_chat_id": env_tg_chat,
        "webhook_url": env_wh,
        "webhook_kind": "auto",
    }
    raw = store.get_meta("alert_channels_v1")
    if not raw:
        return base
    try:
        parsed = json.loads(raw)
        kind = str(parsed.get("webhook_kind") or "auto").strip().lower()
        if kind not in ("auto", "discord", "teams", "generic"):
            kind = "auto"
        return {
            "enabled": bool(parsed.get("enabled", True)),
            "notify_score_100": bool(parsed.get("notify_score_100", True)),
            "notify_watch": bool(parsed.get("notify_watch", True)),
            "telegram_bot_token": str(parsed.get("telegram_bot_token") or env_tg_tok).strip(),
            "telegram_chat_id": str(parsed.get("telegram_chat_id") or env_tg_chat).strip(),
            "webhook_url": str(parsed.get("webhook_url") or env_wh).strip(),
            "webhook_kind": kind,
        }
    except Exception:
        return base


def _serialize_alert_channels_public(raw: dict, is_admin: bool) -> dict:
    tg_tok = str(raw.get("telegram_bot_token") or "").strip()
    tg_chat = str(raw.get("telegram_chat_id") or "").strip()
    wh_url = str(raw.get("webhook_url") or "").strip()
    return {
        "enabled": bool(raw.get("enabled", True)),
        "notify_score_100": bool(raw.get("notify_score_100", True)),
        "notify_watch": bool(raw.get("notify_watch", True)),
        "telegram_configured": bool(tg_tok and tg_chat),
        "telegram_token_masked": _mask_secret(tg_tok, 6, 4) if is_admin else ("***" if tg_tok else ""),
        "telegram_chat_id": tg_chat if is_admin else _mask_secret(tg_chat, 2, 2),
        "webhook_configured": bool(wh_url),
        "webhook_url_masked": _mask_secret(wh_url, 26, 8) if is_admin else ("***" if wh_url else ""),
        "webhook_kind": raw.get("webhook_kind") or "auto",
        "is_admin": is_admin,
    }


def _resolve_webhook_kind(url: str, configured_kind: str) -> str:
    if configured_kind in ("discord", "teams", "generic"):
        return configured_kind
    host = (urlparse(url).hostname or "").lower()
    if "discord.com" in host or "discordapp.com" in host:
        return "discord"
    if "webhook.office.com" in host or "logic.azure.com" in host or "powerplatform.com" in host:
        return "teams"
    return "generic"


def _send_external_alert_now(
    raw_cfg: dict,
    *,
    title: str,
    summary: str,
    place: str,
    source: str,
    url: str,
    score: int,
    reason_tag: str,
) -> list[dict]:
    """Send an immediate external alert via configured Telegram bot and/or Webhook."""
    results: list[dict] = []
    tg_tok = str(raw_cfg.get("telegram_bot_token") or "").strip()
    tg_chat = str(raw_cfg.get("telegram_chat_id") or "").strip()
    wh_url = str(raw_cfg.get("webhook_url") or "").strip()
    wh_kind = _resolve_webhook_kind(wh_url, str(raw_cfg.get("webhook_kind") or "auto"))

    clean_place = str(place or "COAHUILA").strip()
    clean_source = str(source or "SIPAC Coahuila").strip()
    clean_title = str(title or "").strip()[:240]
    clean_sum = str(summary or "").strip()[:360]
    header = f"🚨 {reason_tag} · SCORE {int(score)} · {clean_place}"

    if tg_tok and tg_chat:
        tg_lines = [
            f"<b>{html.escape(header)}</b>",
            f"<b>Fuente:</b> {html.escape(clean_source)}",
            "",
            f"<b>{html.escape(clean_title)}</b>",
        ]
        if clean_sum:
            tg_lines += ["", html.escape(clean_sum)]
        if url:
            tg_lines += ["", html.escape(url)]
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{tg_tok}/sendMessage",
                data={
                    "chat_id": tg_chat,
                    "text": "\n".join(tg_lines)[:3900],
                    "parse_mode": "HTML",
                    "disable_web_page_preview": False,
                },
                timeout=12,
            )
            resp.raise_for_status()
            results.append({"channel": "telegram", "ok": True, "detail": "Enviado a Telegram"})
        except Exception as exc:
            results.append({"channel": "telegram", "ok": False, "detail": _redact_text(str(exc))[:180]})

    if wh_url:
        if not wh_url.startswith("https://") or not _is_safe_public_url(wh_url):
            results.append({"channel": "webhook", "ok": False, "detail": "URL de webhook bloqueada o insegura"})
        else:
            md_lines = [
                f"**{header}**",
                f"Fuente: {clean_source}",
                clean_title,
            ]
            if clean_sum:
                md_lines.append(clean_sum)
            if url:
                md_lines.append(url)
            plain_md = "\n".join(md_lines)
            if wh_kind == "discord":
                body = {"content": plain_md[:1900]}
            elif wh_kind == "teams":
                body = {"title": header[:120], "text": plain_md[:3000]}
            else:
                body = {
                    "event": "sipac_alert",
                    "tag": reason_tag,
                    "score": int(score),
                    "place": clean_place,
                    "source": clean_source,
                    "title": clean_title,
                    "summary": clean_sum,
                    "url": url,
                    "text": plain_md[:2500],
                }
            try:
                resp = requests.post(wh_url, json=body, timeout=12)
                resp.raise_for_status()
                results.append({"channel": "webhook", "ok": True, "detail": f"Enviado a Webhook ({wh_kind})"})
            except Exception as exc:
                results.append({"channel": "webhook", "ok": False, "detail": _redact_text(str(exc))[:180]})

    return results


def _maybe_dispatch_external_alert(it: Item, store: Store):
    """Log and dispatch immediate Telegram/Webhook alerts for score-100 emergencies or Watchlist hits."""
    if not getattr(it, "uid", ""):
        return
    sc = int(getattr(it, "score", 0) or 0)
    watch_tags = [str(m) for m in (getattr(it, "matched", None) or []) if str(m).startswith("Vigilancia: ")]
    is_red = sc >= 100
    if not is_red and not watch_tags:
        return

    raw_cfg = _read_alert_channels_raw(store)
    if not raw_cfg.get("enabled", True):
        return
    should_red = is_red and raw_cfg.get("notify_score_100", True)
    should_watch = bool(watch_tags) and raw_cfg.get("notify_watch", True)
    if not should_red and not should_watch:
        return

    with _RED_ALERT_LOCK:
        if it.uid in _RED_ALERT_DISPATCHED_UIDS:
            return
        if len(_RED_ALERT_DISPATCHED_UIDS) > 500:
            _RED_ALERT_DISPATCHED_UIDS.clear()
        _RED_ALERT_DISPATCHED_UIDS.add(it.uid)

    if is_red:
        LOG.warning("ALERTA INMEDIATA SCORE 100: [%s] %s", it.place or "COAHUILA", (it.title or "")[:100])
    if not (
        (raw_cfg.get("telegram_bot_token") and raw_cfg.get("telegram_chat_id"))
        or raw_cfg.get("webhook_url")
    ):
        return

    reason_tag = (
        "TIROTEO / EVENTO ARMADO"
        if is_red
        else f"VIGILANCIA ({watch_tags[0].replace('Vigilancia: ', '').strip()})"
    )

    def _send():
        try:
            res = _send_external_alert_now(
                raw_cfg,
                title=getattr(it, "title", "") or "",
                summary=getattr(it, "summary", "") or "",
                place=getattr(it, "place", "") or "COAHUILA",
                source=getattr(it, "source", "") or "",
                url=getattr(it, "url", "") or "",
                score=sc,
                reason_tag=reason_tag,
            )
            for r in res:
                if not r.get("ok"):
                    LOG.warning("Error alerta externa (%s): %s", r.get("channel"), r.get("detail"))
        except Exception as exc:
            LOG.warning("Error al enviar alerta externa: %s", _redact_text(str(exc)))

    _MEDIA_BG_EXECUTOR.submit(_send)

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


_MEDIA_PATH_LOCK = threading.Lock()
_MEDIA_PATH_CACHE: dict[str, Path] = {}


def _find_cached_media(uid: str) -> Optional[Path]:
    safe_uid = "".join(ch for ch in uid if ch.isalnum())
    if not safe_uid:
        return None
    with _MEDIA_PATH_LOCK:
        hit = _MEDIA_PATH_CACHE.get(safe_uid)
    if hit is not None:
        try:
            if hit.exists() and hit.stat().st_size > 256:
                return hit
        except OSError:
            pass
        with _MEDIA_PATH_LOCK:
            _MEDIA_PATH_CACHE.pop(safe_uid, None)
    for ext in (".webp", ".jpg", ".png", ".avif", ".gif"):
        p = MEDIA_CACHE_DIR / f"{safe_uid}{ext}"
        if p.exists() and p.stat().st_size > 256:
            with _MEDIA_PATH_LOCK:
                if len(_MEDIA_PATH_CACHE) >= 4000:
                    _MEDIA_PATH_CACHE.clear()
                _MEDIA_PATH_CACHE[safe_uid] = p
            return p
    return None


@lru_cache(maxsize=4096)
def _compute_image_dhash(path_str: str, mtime_ns: int) -> Optional[int]:
    """Compute 64-bit difference hash (dHash) for visual duplicate detection across media_cache."""
    try:
        with Image.open(path_str) as im:
            gray = im.convert("RGBA").convert("L").resize((9, 8), Image.Resampling.BILINEAR)
            pixels = list(gray.getdata())
        bits = 0
        ones = 0
        for row in range(8):
            base = row * 9
            for col in range(8):
                bits <<= 1
                if pixels[base + col] > pixels[base + col + 1]:
                    bits |= 1
                    ones += 1
        if ones <= 3 or ones >= 61:
            return None
        return bits
    except Exception:
        return None


def _collect_item_image_hashes(items: list[dict]) -> dict[str, int]:
    """Collect cached visual dHash values for items with local cached images."""
    hashes: dict[str, int] = {}
    for it in items:
        uid = it.get("uid") or ""
        img = it.get("image") or ""
        if not uid or not img or img == "sipac://card":
            continue
        cached = _find_cached_media(uid)
        if not cached:
            continue
        try:
            mtime_ns = cached.stat().st_mtime_ns
        except OSError:
            continue
        dh = _compute_image_dhash(str(cached), mtime_ns)
        if dh is not None:
            hashes[uid] = dh
    return hashes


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


def _compress_image_to_webp(
    data: bytes, ctype: str, max_dim: int = 960, quality: int = 78
) -> tuple[bytes, str]:
    """Resize large raster images and compress to WebP to shrink media_cache ~75-85%."""
    if data[:6] in (b"GIF87a", b"GIF89a") or ctype == "image/gif":
        return data, ".gif"
    orig_ext = _CTYPE_EXT.get(ctype, ".jpg")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im)
            has_alpha = im.mode in ("RGBA", "LA") or (
                im.mode == "P" and "transparency" in (im.info or {})
            )
            im = im.convert("RGBA" if has_alpha else "RGB")
            was_resized = max(im.size) > max_dim
            if was_resized:
                im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="WEBP", quality=quality, method=4)
            webp_bytes = buf.getvalue()
        if webp_bytes and len(webp_bytes) > 256 and (len(webp_bytes) < len(data) or was_resized):
            return webp_bytes, ".webp"
    except Exception:
        pass
    return data, orig_ext


def cache_item_image(uid: str, url: str) -> Optional[Path]:
    """Download, resize/compress to WebP, and persist an item's image locally."""
    existing = _find_cached_media(uid)
    if existing:
        return existing
    if not _UID_RE.fullmatch(uid or ""):
        return None
    fetched = _fetch_safe_image_bytes(url)
    if not fetched:
        return None
    data, ctype = fetched
    out_bytes, ext = _compress_image_to_webp(data, ctype)
    dest = MEDIA_CACHE_DIR / f"{uid}{ext}"
    tmp = MEDIA_CACHE_DIR / f"{uid}.{os.getpid()}.tmp"
    try:
        tmp.write_bytes(out_bytes)
        tmp.replace(dest)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        dest.write_bytes(out_bytes)
    with _MEDIA_PATH_LOCK:
        _MEDIA_PATH_CACHE[uid] = dest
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
                with _MEDIA_PATH_LOCK:
                    _MEDIA_PATH_CACHE.pop(p.stem, None)
            except OSError:
                pass
    return removed


_HOST_IPS_LOCK = threading.Lock()
_HOST_IPS_CACHE: dict = {"ts": 0.0, "ips": []}


def _get_host_ipv4s() -> list[str]:
    """Return local LAN/VPN IPv4 addresses sorted with the primary outbound interface first."""
    now = time.monotonic()
    with _HOST_IPS_LOCK:
        if _HOST_IPS_CACHE["ips"] and (now - _HOST_IPS_CACHE["ts"]) < 120.0:
            return list(_HOST_IPS_CACHE["ips"])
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
    with _HOST_IPS_LOCK:
        _HOST_IPS_CACHE["ips"] = list(ips)
        _HOST_IPS_CACHE["ts"] = now
    return ips


def _classify_lan_ip(ip: str) -> str:
    if ip.startswith("192.168."):
        return "Wi-Fi / LAN"
    if ip.startswith("26."):
        return "VPN Radmin"
    if ip.startswith(("172.", "10.")):
        return "Ethernet / Oficina"
    return "Red Local"


_LAN_CACHE: dict = {"ts": 0.0, "endpoints": []}
_MEDIA_COUNT_CACHE: dict = {"ts": 0.0, "count": 0}
_STATS_CACHE_LOCK = threading.Lock()
_STATS_CACHE: dict = {"ts": 0.0, "data": None}
_ITEMS_CACHE_LOCK = threading.Lock()
_ITEMS_CACHE: dict[tuple, tuple[float, dict]] = {}
_ITEMS_CACHE_TTL_SEC = 12.0
_MEDIA_BG_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sipac-media")

_SSE_LOCK = threading.Lock()
_SSE_VERSION = 0
_SSE_LAST_EVENT: dict = {"v": 0, "type": "init", "ts": ""}


def _emit_sse_event(event_type: str, extra: dict | None = None):
    global _SSE_VERSION, _SSE_LAST_EVENT
    with _SSE_LOCK:
        _SSE_VERSION += 1
        _SSE_LAST_EVENT = {
            "v": _SSE_VERSION,
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            **(extra or {}),
        }


def _invalidate_stats_cache(emit_sse: bool = True, event_type: str = "data_updated"):
    with _STATS_CACHE_LOCK:
        _STATS_CACHE["ts"] = 0.0
        _STATS_CACHE["data"] = None
    with _ITEMS_CACHE_LOCK:
        _ITEMS_CACHE.clear()
    if emit_sse:
        _emit_sse_event(event_type)


def _get_lan_endpoints_cached(port: int = 5173) -> list[dict[str, str]]:
    now = time.monotonic()
    if _LAN_CACHE["endpoints"] and (now - _LAN_CACHE["ts"]) < 300.0:
        return _LAN_CACHE["endpoints"]
    eps = _get_lan_endpoints(port)
    _LAN_CACHE["endpoints"] = eps
    _LAN_CACHE["ts"] = now
    return eps


def _get_media_cache_count() -> int:
    now = time.monotonic()
    if (now - _MEDIA_COUNT_CACHE["ts"]) < 30.0:
        return int(_MEDIA_COUNT_CACHE["count"])
    cnt = sum(1 for p in MEDIA_CACHE_DIR.iterdir() if p.is_file())
    _MEDIA_COUNT_CACHE["count"] = cnt
    _MEDIA_COUNT_CACHE["ts"] = now
    return cnt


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
    store = _get_read_store(cfg)
    row = store.c.execute(
        "SELECT image, place, source, title FROM items WHERE uid=?", (uid,)
    ).fetchone()

    if not cached and row and row["image"] and row["image"] != "sipac://card":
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
    "interval_minutes": 1,
    "interval_seconds": 60,
    "running": False,
    "phase": "idle",
    "live_saved": 0,
    "live_collected": 0,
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


_CFG_LOCK = threading.Lock()
_CFG_CACHE: dict = {"mtime": 0.0, "data": None}


def _load_cfg():
    try:
        mtime = CONFIG_PATH.stat().st_mtime
    except OSError:
        mtime = 0.0
    with _CFG_LOCK:
        if _CFG_CACHE["data"] is not None and _CFG_CACHE["mtime"] == mtime:
            return _CFG_CACHE["data"]
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    with _CFG_LOCK:
        _CFG_CACHE["mtime"] = mtime
        _CFG_CACHE["data"] = data
    return data


def _invalidate_cfg_cache():
    with _CFG_LOCK:
        _CFG_CACHE["mtime"] = 0.0
        _CFG_CACHE["data"] = None


_READ_STORE_TLS = threading.local()


def _get_store(cfg) -> Store:
    db_path = Path(cfg.get("database", "state.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Store.get_shared_writer(str(db_path))


def _get_read_store(cfg) -> Store:
    """Return a thread-local reusable read Store to avoid opening SQLite on every request."""
    db_path = Path(cfg.get("database", "state.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    key = str(db_path)
    st = getattr(_READ_STORE_TLS, "store", None)
    st_path = getattr(_READ_STORE_TLS, "db_path", None)
    if st is None or st_path != key:
        if st is not None:
            try:
                st.c.close()
            except Exception:
                pass
        st = Store(key)
        _READ_STORE_TLS.store = st
        _READ_STORE_TLS.db_path = key
    return st


RSSHUB_BASE_URL = os.getenv("RSSHUB_BASE_URL", "http://127.0.0.1:18120").rstrip("/")
RSSHUB_PUBLIC_URL = RSSHUB_BASE_URL.replace("127.0.0.1", "localhost")
_RSSHUB_HEALTH_CACHE: dict = {"ts": 0.0, "ok": False, "url": RSSHUB_PUBLIC_URL}


def _check_rsshub_health() -> dict:
    now = time.monotonic()
    if now - _RSSHUB_HEALTH_CACHE["ts"] < 30.0:
        return {
            "ok": bool(_RSSHUB_HEALTH_CACHE["ok"]),
            "url": _RSSHUB_HEALTH_CACHE["url"],
        }
    ok = False
    try:
        r = requests.get(f"{RSSHUB_BASE_URL}/healthz", timeout=1.5)
        ok = r.status_code == 200
    except Exception:
        ok = False
    _RSSHUB_HEALTH_CACHE["ts"] = now
    _RSSHUB_HEALTH_CACHE["ok"] = ok
    _RSSHUB_HEALTH_CACHE["url"] = RSSHUB_PUBLIC_URL
    return {"ok": ok, "url": RSSHUB_PUBLIC_URL}


def _run_db_hygiene(store: Store, cfg: dict, recent_only: bool = True) -> dict:
    """Repair truncated titles, strip SEO footers, remove pfbid duplicates, and backfill 5-bar breakdowns."""
    dedup = store.deduplicate_and_repair(recent_only=recent_only)
    for ruid in dedup.get("removed_uids", []):
        cached = _find_cached_media(ruid)
        if cached:
            try:
                cached.unlink()
            except OSError:
                pass

    where_sql = (
        "WHERE datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) >= datetime('now', '-24 hours') "
        "OR lower(title) LIKE 'http%' OR breakdown IN ('', '{}', 'null') OR breakdown IS NULL"
        if recent_only
        else ""
    )
    rows = store.c.execute(
        f"SELECT uid, source, title, url, summary, published, published_at, tags, publisher, score, axis, place, scope, criteria, matched, breakdown, ai_evaluated, ai_raw_score, ai_reason, wa_brief FROM items {where_sql}"
    ).fetchall()
    pending_updates: list[tuple] = []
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
        if "ciberneticas_mx" in tags or tmp.axis == "Cibernéticas MX":
            place = tmp.place
            new_score = det_score
            new_scope = tmp.scope
            new_crit = tmp.criteria
            new_bd = build_calibrated_breakdown(
                new_score, new_scope, title, summary, place, tmp.matched
            )
            new_matched = tmp.matched
            new_axis = "Cibernéticas MX"
        elif d.get("ai_evaluated"):
            try:
                old_crit = json.loads(d.get("criteria") or "[]")
            except Exception:
                old_crit = []
            if any("Ajuste táctico de guardia" in str(c) for c in old_crit):
                continue
            raw_ai = d.get("ai_raw_score")
            if raw_ai is None:
                raw_ai = int(d.get("score") or det_score)
            place = d.get("place") or tmp.place
            if tmp.place in ("CIBERSEGURIDAD", "NACIONAL") and place not in COAHUILA_MUNICIPALITIES:
                place = tmp.place
            else:
                has_coah, _ = has_explicit_coahuila_anchor(title, summary, source=d["source"])
                all_exp = detect_all_explicit_municipalities(f"{title} {summary}", allow_ambiguous=has_coah, source=d["source"])
                if not all_exp:
                    place = "COAHUILA"
                elif place not in all_exp:
                    place = detect_explicit_municipality(f"{title} {summary}", allow_ambiguous=has_coah, title=title, source=d["source"]) or "COAHUILA"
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
                tags=tags,
                source=d["source"],
                published=d.get("published_at") or d.get("published") or "",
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
                tags=tags,
                source=d["source"],
                published=d.get("published_at") or d.get("published") or "",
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
            pending_updates.append(
                (title, new_axis, new_score, place, new_scope, new_crit_json, new_matched_json, new_bd_json, d["uid"])
            )
    if pending_updates:
        store._run_write(
            lambda: store.c.executemany(
                """UPDATE items
                SET title=?, axis=?, score=?, place=?, scope=?, criteria=?, matched=?, breakdown=?
                WHERE uid=?""",
                pending_updates,
            )
        )
    cluster_inherited = 0
    try:
        cluster_inherited = store.reconcile_cluster_context(hours=96)
    except Exception as exc:
        LOG.warning("Reconciliación de contexto de clúster omitida: %s", exc)
    return {
        "repaired": dedup.get("repaired", 0),
        "deduped": len(dedup.get("removed_uids", [])),
        "updated": len(pending_updates),
        "cluster_inherited": cluster_inherited,
    }


def _run_ai_for_store(store: Store, cfg: dict, force: bool = False) -> dict:
    clause = (
        ""
        if force
        else """WHERE ai_evaluated=0 AND score >= 22
        ORDER BY
            CASE WHEN datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) >= datetime('now', '-48 hours') THEN 1 ELSE 0 END DESC,
            score DESC,
            published_at DESC,
            created_at DESC
        LIMIT 60"""
    )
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
        with _DB_WRITE_LOCK:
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
                det_score=ev.get("det_score"),
            )
            saved_ai += 1

    try:
        fb_examples = store.get_turn_feedback_examples(8)
        evaluate_batch(batch, cfg, batch_size=20, on_chunk=_save_chunk, feedback_examples=fb_examples)
    except Exception as exc:
        LOG.warning("Evaluación IA parcial/fallida (%d guardadas): %s", saved_ai, exc)
        if saved_ai == 0 and not force:
            raise
    finally:
        if saved_ai > 0 or det_refreshed > 0:
            _invalidate_stats_cache(event_type="ai_updated")

    return {
        "evaluated": saved_ai,
        "deterministic_refreshed": det_refreshed,
        **get_ai_status(cfg),
    }


def _execute_scan(include_seen: bool = True, only_with_image: bool = True, manual: bool = False):
    """Thread-safe streaming scan: Facebook first, then X/Cyber/Web, persisting live batches immediately."""
    if not _SCAN_LOCK.acquire(blocking=False):
        return {"skipped": True, "running": True, "phase": _SCAN_STATE.get("phase", "facebook"), "reason": "Escaneo ya en curso"}
    _SCAN_STATE["running"] = True
    _SCAN_STATE["phase"] = "facebook"
    _SCAN_STATE["live_saved"] = 0
    _SCAN_STATE["live_collected"] = 0
    _SCAN_STATE["last_error"] = None
    try:
        cfg = _load_cfg()
        store = _get_store(cfg)
        try:
            scan_store = _ScanStore(store, ignore_seen=include_seen)
            f = cfg.get("filters", {})
            min_score = int(f.get("min_score", 20))
            only_coahuila = bool(f.get("only_coahuila", True))
            max_age_days = max(1, int(cfg.get("max_age_days", 10)))
            media_keep_days = max(1, int(cfg.get("media_cache_keep_days", max_age_days)))
            cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
            active_watch_terms = store.list_watch_terms(only_active=True)
            scan_cfg = dict(cfg)
            try:
                scan_cfg["_affinity_profile"] = store.get_adaptive_affinity_profile()
                scan_cfg["_patterns_72h"] = store.get_recurring_patterns_72h()
            except Exception:
                pass

            seen_titles = set()
            totals = {
                "collected": 0,
                "relevant": 0,
                "with_image": 0,
                "saved": 0,
            }

            def _ingest_batch(batch_items, phase: str):
                _SCAN_STATE["phase"] = phase
                if not batch_items:
                    return
                totals["collected"] += len(batch_items)
                batch_candidates = []
                for it in batch_items:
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
                    it.score = score_item(it, scan_cfg)
                    watch_hits = _match_watch_terms(
                        it.title, it.summary, it.source, it.place, active_watch_terms
                    )
                    if watch_hits:
                        it.score = min(100, max(int(it.score or 0), 86))
                        if not it.place:
                            it.place = "COAHUILA"
                        cur_matched = list(it.matched or [])
                        for wh in watch_hits:
                            tag_wh = f"Vigilancia: {wh}"
                            if tag_wh not in cur_matched:
                                cur_matched.append(tag_wh)
                        it.matched = cur_matched
                    if only_coahuila and not it.place and it.axis != "Cibernéticas MX":
                        continue
                    req_score = (
                        max(min_score, 25)
                        if it.axis == "Cibernéticas MX"
                        else (
                            max(min_score, 35)
                            if it.place in ("CIBERSEGURIDAD", "NACIONAL")
                            else (
                                max(min_score, 22)
                                if (
                                    "coahuila_native" not in (it.tags or [])
                                    and it.place not in COAHUILA_MUNICIPALITIES
                                )
                                else min_score
                            )
                        )
                    )
                    if it.score >= req_score:
                        batch_candidates.append(it)

                totals["relevant"] += len(batch_candidates)
                if not batch_candidates:
                    _SCAN_STATE["live_collected"] = totals["collected"]
                    return

                enrich_items(batch_candidates, max_workers=16)
                to_cache = []
                to_save = []
                for it in batch_candidates:
                    if (it.title or "").strip().lower().startswith(("http://", "https://")):
                        clean_sum = clean_seo_noise(it.summary or "")
                        if clean_sum and not clean_sum.lower().startswith(("http://", "https://")):
                            first_s = clean_sum.split(".")[0].strip()
                            it.title = (first_s if len(first_s) >= 24 else clean_sum)[:130].strip()
                        else:
                            it.title = f"Publicación detectada · {(it.source or 'SIPAC').replace('Facebook — ', '').strip()}"

                    tag_set = set(it.tags or [])
                    is_text_osint = bool(tag_set & {"Reddit", "OSINT", "Foros", "4chan", "Telegram", "TikTok", "X", "Twitter", "radar_social"})
                    is_coah_place = bool(it.place and it.place not in ("CIBERSEGURIDAD", "NACIONAL"))
                    if not it.image and (
                        int(it.score or 0) >= 100
                        or ("coahuila_native" in tag_set and is_text_osint and it.score >= 12)
                        or ("ciberneticas_mx" in tag_set and ("radar_social" in tag_set or is_text_osint) and it.score >= 25)
                        or (is_coah_place and is_text_osint and it.score >= 18)
                        or (is_text_osint and it.score >= 30)
                        or (it.score >= 65 and ("Instagram" in tag_set or "cyber_intel" in tag_set))
                    ):
                        it.image = "sipac://card"

                    if it.image:
                        totals["with_image"] += 1
                    if only_with_image and not it.image:
                        continue
                    to_save.append(it)
                    if it.image and it.image != "sipac://card":
                        to_cache.append((it.uid, it.image))
                    totals["saved"] += 1

                if to_save:
                    store.save_items_batch(to_save, channels=[], status="detected")
                    has_red = any(int(it.score or 0) >= 100 for it in to_save)
                    for it in to_save:
                        _maybe_dispatch_external_alert(it, store)
                    if has_red:
                        _emit_sse_event("red_alert", {"saved": len(to_save)})

                for uid_img in to_cache:
                    _MEDIA_BG_EXECUTOR.submit(cache_item_image, uid_img[0], uid_img[1])

                _SCAN_STATE["live_collected"] = totals["collected"]
                _SCAN_STATE["live_saved"] = totals["saved"]
                _invalidate_stats_cache(event_type="items_updated")

            def _record_health(health_records):
                if not health_records:
                    return
                enriched = []
                for rec in health_records:
                    enriched.append({
                        **rec,
                        "channel": classify_media_channel(
                            rec.get("source_name", ""),
                            rec.get("tags", []),
                            rec.get("url", ""),
                        ),
                    })
                store.record_source_health_batch(enriched)

            health_map = store.list_source_health()
            collect(
                cfg,
                scan_store,
                manual=manual,
                on_batch=_ingest_batch,
                on_health=_record_health,
                health_map=health_map,
            )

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

            _SCAN_STATE["phase"] = "ai"
            ai_count = 0
            if get_ai_status(cfg)["configured"]:
                try:
                    ai_res = _run_ai_for_store(store, cfg, force=False)
                    ai_count = ai_res.get("evaluated", 0)
                except Exception as exc:
                    LOG.warning("Evaluación IA durante escaneo falló: %s", exc)

            hygiene = _run_db_hygiene(store, cfg) if totals["saved"] > 0 else {"deduped": 0, "repaired": 0}

            result = {
                "collected": totals["collected"],
                "relevant": totals["relevant"],
                "with_image": totals["with_image"],
                "saved": totals["saved"],
                "pruned": len(pruned_uids),
                "media_pruned": media_pruned,
                "ai_evaluated": ai_count,
                "deduped": hygiene.get("deduped", 0),
                "repaired": hygiene.get("repaired", 0),
            }
            _SCAN_STATE["last_scan_at"] = datetime.now(timezone.utc).isoformat()
            _SCAN_STATE["last_result"] = result
            _invalidate_stats_cache(event_type="scan_done")
            return result
        finally:
            store.close()
    except Exception as exc:
        _SCAN_STATE["last_error"] = _redact_text(str(exc))
        LOG.warning("Auto-scan falló: %s", _redact_text(str(exc)))
        raise
    finally:
        _SCAN_STATE["running"] = False
        _SCAN_STATE["phase"] = "idle"
        _SCAN_STATE["live_saved"] = 0
        _SCAN_STATE["live_collected"] = 0
        _SCAN_LOCK.release()


_LAST_BACKUP_DATE = ""
_LAST_BACKUP_FILE = ""
_BACKUP_LOCK = threading.Lock()


def _backup_sqlite_db(cfg: dict, keep_days: int = 7) -> str:
    """Create a daily online hot backup of state.db using sqlite3.Connection.backup()."""
    global _LAST_BACKUP_DATE, _LAST_BACKUP_FILE
    today = datetime.now().strftime("%Y-%m-%d")
    with _BACKUP_LOCK:
        db_path = Path(cfg.get("database", "state.db"))
        if not db_path.is_absolute():
            db_path = BASE_DIR / db_path
        if not db_path.exists():
            return ""
        backups_dir = BASE_DIR / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        dest = backups_dir / f"state-{today}.db"
        if not dest.exists() or dest.stat().st_size == 0:
            tmp_dest = backups_dir / f"state-{today}.db.tmp"
            src_conn = None
            dst_conn = None
            try:
                src_conn = sqlite3.connect(str(db_path), timeout=30.0)
                dst_conn = sqlite3.connect(str(tmp_dest), timeout=30.0)
                src_conn.backup(dst_conn, pages=250, sleep=0.02)
                dst_conn.close()
                dst_conn = None
                src_conn.close()
                src_conn = None
                tmp_dest.replace(dest)
                LOG.info("Respaldo SQLite creado: %s (%.1f MB)", dest.name, dest.stat().st_size / (1024 * 1024))
            except Exception as exc:
                LOG.warning("Respaldo SQLite falló: %s", exc)
                if tmp_dest.exists():
                    try:
                        tmp_dest.unlink()
                    except Exception:
                        pass
                return _LAST_BACKUP_FILE
            finally:
                if dst_conn is not None:
                    try:
                        dst_conn.close()
                    except Exception:
                        pass
                if src_conn is not None:
                    try:
                        src_conn.close()
                    except Exception:
                        pass
        cutoff = time.time() - (max(1, int(keep_days)) * 86400)
        for old_f in backups_dir.glob("state-*.db"):
            try:
                if old_f != dest and old_f.stat().st_mtime < cutoff:
                    old_f.unlink()
            except Exception:
                pass
        # Flush WAL right after backup to keep state.db-wal compact
        try:
            ck_conn = sqlite3.connect(str(db_path), timeout=20.0)
            ck_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            ck_conn.close()
        except Exception as exc:
            LOG.warning("WAL checkpoint tras backup falló: %s", exc)
        # Optional external mirror (USB / OneDrive / LAN folder) via SIPAC_EXTERNAL_BACKUP_DIR
        ext_dir_raw = (os.environ.get("SIPAC_EXTERNAL_BACKUP_DIR") or "").strip()
        if ext_dir_raw and dest.exists():
            try:
                import shutil
                ext_dir = Path(ext_dir_raw)
                ext_dir.mkdir(parents=True, exist_ok=True)
                ext_dest = ext_dir / dest.name
                if not ext_dest.exists():
                    shutil.copy2(str(dest), str(ext_dest))
                    LOG.info("Backup externo espejado en %s", ext_dest)
            except Exception as exc:
                LOG.warning("Copia de respaldo externo omitida: %s", exc)
        _LAST_BACKUP_DATE = today
        _LAST_BACKUP_FILE = dest.name
        return dest.name


async def _auto_scan_loop(stop_event: asyncio.Event):
    first_boot = True
    while not stop_event.is_set():
        cfg = _load_cfg()
        if first_boot:
            first_boot = False
            try:
                bk_name = await asyncio.to_thread(_backup_sqlite_db, cfg, 7)
                if bk_name:
                    LOG.info("Backup diario listo: %s", bk_name)
            except Exception as exc:
                LOG.warning("Backup inicial falló: %s", exc)
            try:
                def _boot_hygiene():
                    with _SCAN_LOCK:
                        st = _get_store(cfg)
                        try:
                            return _run_db_hygiene(st, cfg)
                        finally:
                            st.close()

                hy = await asyncio.to_thread(_boot_hygiene)
                LOG.info("Higiene inicial de base completada: %s", hy)
            except Exception as exc:
                LOG.warning("Higiene inicial falló: %s", exc)
            try:
                await asyncio.to_thread(check_providers_health, cfg)
            except Exception as exc:
                LOG.warning("AI health check inicial falló: %s", exc)
        elif _LAST_BACKUP_DATE != datetime.now().strftime("%Y-%m-%d"):
            try:
                await asyncio.to_thread(_backup_sqlite_db, cfg, 7)
            except Exception as exc:
                LOG.warning("Backup diario programado falló: %s", exc)
        interval_sec = max(30, int(cfg.get("auto_scan_seconds") or int(cfg.get("auto_scan_minutes", 1)) * 60))
        _SCAN_STATE["interval_seconds"] = interval_sec
        _SCAN_STATE["interval_minutes"] = max(1, round(interval_sec / 60))
        _SCAN_STATE["enabled"] = True

        try:
            res = await asyncio.to_thread(_execute_scan, True, True, False)
            LOG.info("Auto-scan (%ds) completado: %s", interval_sec, res)
        except Exception as exc:
            LOG.warning("Auto-scan error: %s", exc)

        next_dt = datetime.now(timezone.utc) + timedelta(seconds=interval_sec)
        _SCAN_STATE["next_scan_at"] = next_dt.isoformat()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_sec)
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
    is_trusted_host = _is_non_bannable_ip(client_ip)
    if path == "/api/stream":
        bucket_name, max_req = "sse", 60
    elif method == "GET" and path.startswith("/api/media/"):
        # Local cached media reads must never self-block card/grid rendering
        bucket_name, max_req = "media", 3600 if is_trusted_host else 1500
    elif method == "POST" and path == "/api/ai/evaluate":
        bucket_name, max_req = "ai_eval", 4
    elif method == "POST" and path == "/api/scan":
        bucket_name, max_req = "scan", 6
    elif method == "POST" and path == "/api/wa-config":
        bucket_name, max_req = "wa_cfg", 10
    elif method == "POST" and path.startswith("/api/suggested-sources"):
        bucket_name, max_req = "suggest_src", 20
    elif method == "POST" and path.startswith("/api/watch-terms"):
        bucket_name, max_req = "watch_term", 25
    elif method == "POST" and path == "/api/sources/health/probe":
        bucket_name, max_req = "src_probe", 20
    elif method == "POST" and (
        path.startswith("/api/host-clipboard/") or path.startswith("/api/host-whatsapp/")
    ):
        bucket_name, max_req = "host_act", 25
    elif path == "/api/lan-qr.png":
        bucket_name, max_req = "lan_qr", 40
    elif path == "/api/image-proxy":
        bucket_name, max_req = "img_proxy", 240 if is_trusted_host else 120
    elif method == "GET":
        bucket_name, max_req = "api_get", 600 if is_trusted_host else 360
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
            st.close()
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

    # Optional LAN Operator PIN: keeps GET/SSE/images open for C4 read-only TVs while protecting mutations
    if (
        method in ("POST", "PUT", "PATCH", "DELETE")
        and path.startswith("/api/")
        and not _is_loopback_ip(client_ip)
        and path not in ("/api/security/verify-pin", "/api/host-whatsapp/open-text")
        and (
            path.startswith("/api/items/")
            or path.startswith("/api/watch-terms")
            or path.startswith("/api/sources/")
            or path.startswith("/api/ai/")
            or path.startswith("/api/scan")
            or path.startswith("/api/wa-config")
            or path.startswith("/api/alert-channels")
        )
    ):
        try:
            _pin_st = _get_read_store(_load_cfg())
            _pin_cfg = _pin_st.get_operator_pin_config()
            if _pin_cfg["enabled"]:
                _hdr_pin = (request.headers.get("x-operator-pin") or "").strip()
                if not _pin_st.verify_operator_pin(_hdr_pin):
                    _record_security_event(client_ip, method, path, 403, "Modo solo lectura: PIN de operador requerido")
                    return _apply_security_headers(
                        JSONResponse(
                            status_code=403,
                            content={"detail": "Equipo en modo solo lectura. Desbloquea con PIN de operador."},
                        ),
                        path,
                    )
        except Exception:
            pass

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
    GZipMiddleware,
    minimum_size=1024,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|\[::1\]|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|26\.\d{1,3}\.\d{1,3}\.\d{1,3})(?::(5173|8000))?$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Access-Key", "X-Operator", "X-Operator-Pin", "Authorization"],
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
    now = time.monotonic()
    with _STATS_CACHE_LOCK:
        cached = _STATS_CACHE["data"]
        if cached is not None and (now - _STATS_CACHE["ts"]) < 12.0:
            rsshub_health = _check_rsshub_health()
            return {
                **cached,
                "rsshub": {
                    "ok": bool(rsshub_health.get("ok")),
                    "url": rsshub_health.get("url") or RSSHUB_PUBLIC_URL,
                    "engine": "RSSHub Docker local",
                },
                "auto_scan": dict(_SCAN_STATE),
            }

    cfg = _load_cfg()
    store = _get_read_store(cfg)
    data = store.stats()
    counts_by_src = {s["source"]: s["count"] for s in data.get("by_source", [])}
    active_sources = [
        {
            "name": feed["name"],
            "url": "",
            "tags": feed.get("tags", []),
            "media": classify_media_channel(
                feed["name"], feed.get("tags", []), feed.get("url", "")
            ),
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
                    "media": "facebook",
                    "count": counts_by_src.get(page["name"], 0),
                }
            )
    osint_chan = cfg.get("sources", {}).get("osint_4chan", {})
    if osint_chan.get("enabled"):
        for brd in osint_chan.get("boards", ["g", "news"]):
            bname = str(brd).strip().lower()
            if not bname:
                continue
            src_name = f"4chan — /{bname}/ OSINT"
            active_sources.append(
                {
                    "name": src_name,
                    "url": "",
                    "tags": ["Reddit", "OSINT", "Foros", "4chan", "Ciberseguridad"],
                    "media": "reddit",
                    "count": counts_by_src.get(src_name, 0),
                }
            )
    rd_arctic = cfg.get("sources", {}).get("reddit_arctic", {})
    if rd_arctic.get("enabled"):
        for entry in rd_arctic.get("subreddits", []):
            sub = str(entry.get("subreddit") or "").strip()
            if not sub:
                continue
            src_name = entry.get("name") or f"Reddit — r/{sub} (En Vivo)"
            active_sources.append(
                {
                    "name": src_name,
                    "url": "",
                    "tags": entry.get("tags", ["Reddit", "OSINT"]),
                    "media": "reddit",
                    "count": counts_by_src.get(src_name, 0),
                }
            )
    data["active_sources"] = active_sources
    src_med_counts = {
        "all": len(active_sources),
        "social": 0,
        "facebook": 0,
        "instagram": 0,
        "x": 0,
        "tiktok": 0,
        "telegram": 0,
        "youtube": 0,
        "reddit": 0,
        "web": 0,
    }
    for s_entry in active_sources:
        m_tag = s_entry["media"]
        src_med_counts[m_tag] = src_med_counts.get(m_tag, 0) + 1
        if m_tag in ("facebook", "instagram", "x", "tiktok", "telegram", "youtube", "reddit"):
            src_med_counts["social"] += 1
    data["source_media_counts"] = src_med_counts
    data["municipalities"] = COAHUILA_MUNICIPALITIES
    place_counts = {p["place"]: p["count"] for p in data.get("by_place", [])}
    data["regions"] = list(COAHUILA_REGIONS.keys())
    data["by_region"] = [
        {"region": rname, "count": sum(place_counts.get(m, 0) for m in munis)}
        for rname, munis in COAHUILA_REGIONS.items()
    ]
    data["media_cache_keep_days"] = int(cfg.get("media_cache_keep_days", 10))
    data["media_cache_files"] = _get_media_cache_count()
    rsshub_health = _check_rsshub_health()
    data["rsshub"] = {
        "ok": bool(rsshub_health.get("ok")),
        "url": rsshub_health.get("url") or RSSHUB_PUBLIC_URL,
        "engine": "RSSHub Docker local",
    }
    lan_eps = _get_lan_endpoints_cached(5173)
    data["lan_endpoints"] = lan_eps
    data["lan_urls"] = [ep["url"] for ep in lan_eps]
    data["wa_config"] = _read_wa_config(store)
    data["auto_scan"] = dict(_SCAN_STATE)
    data["ai"] = {
        **get_ai_status(cfg),
        "evaluated_count": data.get("ai_evaluated_count", 0),
    }
    data["intelligence"] = store.intelligence()
    data["spikes"] = data["intelligence"].get("spikes", [])
    data["ai_pending_count"] = int(
        store.c.execute("SELECT COUNT(*) FROM items WHERE ai_evaluated=0 AND score >= 22").fetchone()[0]
    )
    data["pending_suggestions_count"] = store.count_pending_suggested_sources()
    data["watch_terms_count"] = store.count_active_watch_terms()
    ac_raw = _read_alert_channels_raw(store)
    data["alert_channels_configured"] = bool(
        (ac_raw.get("telegram_bot_token") and ac_raw.get("telegram_chat_id"))
        or ac_raw.get("webhook_url")
    )
    data["last_backup_file"] = _LAST_BACKUP_FILE
    with _STATS_CACHE_LOCK:
        _STATS_CACHE["data"] = data
        _STATS_CACHE["ts"] = time.monotonic()
    return data


@app.get("/api/stream")
async def stream_events(request: Request):
    """Server-Sent Events stream pushing live item/alert/scan updates to LAN clients."""
    async def _gen():
        with _SSE_LOCK:
            last_v = _SSE_VERSION
            init_payload = json.dumps({**_SSE_LAST_EVENT, "type": "connected"}, ensure_ascii=False)
        yield f"event: sipac\ndata: {init_payload}\n\n"
        ticks = 0
        while True:
            if await request.is_disconnected():
                break
            await asyncio.sleep(1.0)
            ticks += 1
            with _SSE_LOCK:
                cur_v = _SSE_VERSION
                payload_obj = dict(_SSE_LAST_EVENT)
            if cur_v > last_v:
                last_v = cur_v
                yield f"event: sipac\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"
                ticks = 0
            elif ticks >= 20:
                yield ": ping\n\n"
                ticks = 0

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
    only_corroborated: bool = Query(False),
    only_watch: bool = Query(False),
    only_pinned: bool = Query(False),
    only_reputational: bool = Query(False),
    category: Optional[str] = Query(None, max_length=32),
    media: Optional[str] = Query(None, max_length=32),
):
    raw_cat = (category or "").strip().lower()
    cat_val = raw_cat if raw_cat in ("poblacional", "ciberseguridad", "ciberneticas_mx") else None
    raw_med = (media or "").strip().lower()
    med_val = raw_med if raw_med in ("social", "facebook", "instagram", "x", "tiktok", "telegram", "youtube", "reddit", "web") else None
    cache_key = (
        limit,
        source or "",
        min_score,
        max_score,
        bool(hide_noise),
        (q or "").strip().lower(),
        status or "",
        axis or "",
        place or "",
        region or "",
        scope or "",
        bool(has_image),
        sort,
        hours,
        bool(only_matched),
        bool(only_corroborated),
        bool(only_watch),
        bool(only_pinned),
        bool(only_reputational),
        cat_val or "",
        med_val or "",
    )
    now = time.monotonic()
    with _ITEMS_CACHE_LOCK:
        hit = _ITEMS_CACHE.get(cache_key)
        if hit and (now - hit[0]) < _ITEMS_CACHE_TTL_SEC:
            return hit[1]

    cfg = _load_cfg()
    store = _get_read_store(cfg)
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
        category=cat_val,
        media=med_val,
        only_pinned=only_pinned,
        only_reputational=only_reputational,
    )
    items = annotate_corroboration(items, image_hashes=_collect_item_image_hashes(items))
    active_watch_terms = store.list_watch_terms(only_active=True)
    if active_watch_terms:
        for it in items:
            wh = _match_watch_terms(
                it.get("title", ""),
                it.get("summary", ""),
                it.get("source", ""),
                it.get("place", ""),
                active_watch_terms,
            )
            it["watch_hits"] = wh
            if wh:
                it["score"] = min(100, max(int(it.get("score") or 0), 86))
    else:
        for it in items:
            it["watch_hits"] = []
    if only_watch:
        items = [it for it in items if it.get("watch_hits")]
    if only_corroborated:
        items = [it for it in items if (it.get("corroborated_count") or 1) >= 2]
    now_ep = time.time()
    try:
        aff_prof = store.get_adaptive_affinity_profile()
        pat_72h = store.get_recurring_patterns_72h()
    except Exception:
        aff_prof = None
        pat_72h = None
    for it in items:
        pat_hit = (
            _match_best_pattern_72h(
                str(it.get("title") or ""),
                str(it.get("summary") or ""),
                str(it.get("place") or ""),
                it.get("matched") or [],
                pat_72h,
            )
            if (pat_72h and int(it.get("score") or 0) >= 40)
            else None
        )
        if pat_hit:
            it["pattern_72h"] = pat_hit
            crit_cur = list(it.get("criteria") or [])
            if pat_hit["label"] not in crit_cur:
                crit_cur.append(pat_hit["label"])
                it["criteria"] = crit_cur[:5]
        if aff_prof and int(it.get("score") or 0) >= 30:
            ad = _compute_affinity_delta(
                str(it.get("source") or ""),
                str(it.get("axis") or ""),
                it.get("matched") or [],
                aff_prof,
            )
            if ad:
                it["affinity_delta"] = ad
        it["effective_score"] = compute_effective_score(
            it, now_epoch=now_ep, affinity_profile=aff_prof, patterns_72h=pat_72h
        )
    if sort == "recent_relevant":
        items.sort(
            key=lambda it: (
                1 if (int(it.get("score") or 0) >= 100 and it.get("status") not in ("dispatched", "dismissed")) else 0,
                int(it.get("effective_score") or 0),
                str(it.get("published_at") or it.get("created_at") or ""),
            ),
            reverse=True,
        )
    result = {"items": items, "count": len(items)}
    with _ITEMS_CACHE_LOCK:
        if len(_ITEMS_CACHE) >= 96:
            _ITEMS_CACHE.clear()
        _ITEMS_CACHE[cache_key] = (time.monotonic(), result)
    return result


def _extract_operator(request: Optional[Request], body_operator: str = "") -> str:
    raw = (body_operator or "").strip()
    if not raw and request is not None:
        raw = (request.headers.get("x-operator") or "").strip()
    if not raw:
        return ""
    try:
        raw = unquote(raw)
    except Exception:
        pass
    return _clean_user_text(raw, 40)


class StatusPayload(BaseModel):
    status: str
    operator: str = ""


class NotePayload(BaseModel):
    note: str = ""
    operator: str = ""


class PinPayload(BaseModel):
    pinned: bool = True
    operator: str = ""


class ManualScorePayload(BaseModel):
    score: int
    operator: str = ""


_STATUS_LABELS_ES = {
    "detected": "Detectada",
    "reviewed": "En revisión",
    "dispatched": "Enviada",
    "dismissed": "Descartada",
}


@app.post("/api/items/{uid}/status")
def set_item_status(uid: str, payload: StatusPayload, request: Request):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    next_status = (payload.status or "").strip().lower()
    if next_status not in ("detected", "reviewed", "dispatched", "dismissed"):
        raise HTTPException(status_code=400, detail="Estado no permitido")
    op = _extract_operator(request, payload.operator)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        cur = store.get_item(uid)
        if not cur:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        updated = store.update_item_status(uid, next_status, operator=op)
        if not updated:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        short_title = (cur.get("title") or "")[:72]
        store.log_audit_event(
            uid,
            op or f"LAN {(_get_real_client_ip(request) or '')[-11:]}",
            "estado",
            f"{_STATUS_LABELS_ES.get(next_status, next_status)} · {short_title}",
        )
        _invalidate_stats_cache()
        return {"ok": True, "uid": uid, "status": next_status, "handled_by": op or cur.get("handled_by", "")}
    finally:
        store.close()


@app.post("/api/items/{uid}/note")
def set_item_note_endpoint(uid: str, payload: NotePayload, request: Request):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    clean_note = _clean_user_text(payload.note, 600)
    op = _extract_operator(request, payload.operator)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        cur = store.get_item(uid)
        if not cur:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        updated = store.set_item_note(uid, clean_note, operator=op)
        if not updated:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        store.log_audit_event(
            uid,
            op or f"LAN {(_get_real_client_ip(request) or '')[-11:]}",
            "nota",
            (clean_note[:80] if clean_note else "Nota borrada") + f" · {(cur.get('title') or '')[:55]}",
        )
        _invalidate_stats_cache()
        return {"ok": True, "uid": uid, "operator_note": clean_note, "handled_by": op or cur.get("handled_by", "")}
    finally:
        store.close()


@app.post("/api/items/{uid}/pin")
def set_item_pin_endpoint(uid: str, payload: PinPayload, request: Request):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    op = _extract_operator(request, payload.operator)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        cur = store.get_item(uid)
        if not cur:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        updated = store.set_item_pinned(uid, bool(payload.pinned), operator=op)
        if not updated:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        store.log_audit_event(
            uid,
            op or f"LAN {(_get_real_client_ip(request) or '')[-11:]}",
            "fijada" if payload.pinned else "desfijada",
            (cur.get("title") or "")[:90],
        )
        _invalidate_stats_cache()
        return {"ok": True, "uid": uid, "pinned": bool(payload.pinned), "handled_by": op or cur.get("handled_by", "")}
    finally:
        store.close()


@app.post("/api/items/{uid}/score")
def set_item_manual_score_endpoint(uid: str, payload: ManualScorePayload, request: Request):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    next_score = max(0, min(100, int(payload.score)))
    op = _extract_operator(request, payload.operator)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        item = store.get_item(uid)
        if not item:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        breakdown = build_calibrated_breakdown(
            next_score,
            item.get("scope") or "Informativo",
            item.get("title") or "",
            item.get("summary") or "",
            item.get("place") or "COAHUILA",
            item.get("matched") or [],
        )
        old_crit = [
            c
            for c in (item.get("criteria") or [])
            if str(c).strip() and "Ajuste táctico de guardia" not in str(c)
        ]
        next_crit = ["Ajuste táctico de guardia", *old_crit[:5]]
        updated = store.set_item_manual_score(uid, next_score, breakdown, next_crit, operator=op)
        if not updated:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        client_ip = _get_real_client_ip(request)
        store.log_audit_event(
            uid,
            op or f"LAN {(client_ip or '')[-11:]}",
            "prioridad",
            f"Score {item.get('score')} → {next_score} · {(item.get('title') or '')[:70]}",
        )
        try:
            store.log_security_event(
                client_ip,
                "POST",
                f"/api/items/{uid[:8]}/score",
                200,
                f"Ajuste táctico de guardia: {item.get('score')} -> {next_score}",
            )
        except Exception:
            pass
        _invalidate_stats_cache()
        return {
            "ok": True,
            "uid": uid,
            "score": next_score,
            "breakdown": breakdown,
            "criteria": next_crit,
            "handled_by": op or item.get("handled_by", ""),
        }
    finally:
        store.close()


@app.post("/api/items/{uid}/reevaluate")
def reevaluate_single_item_endpoint(uid: str, request: Request):
    if not _UID_RE.fullmatch(uid or ""):
        raise HTTPException(status_code=400, detail="Identificador inválido")
    op = _extract_operator(request)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.c.execute(
            "SELECT uid, source, title, url, summary, published, published_at, tags, publisher, image, scope FROM items WHERE uid=?",
            (uid,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        d = dict(row)
        try:
            tags = json.loads(d.get("tags") or "[]")
        except Exception:
            tags = []

        tmp = Item(
            uid=d["uid"],
            source=d["source"],
            title=d.get("title") or "",
            url=d.get("url") or "",
            summary=d.get("summary") or "",
            published=d.get("published") or "",
            tags=tags,
            publisher=d.get("publisher") or "",
        )
        det_score = score_item(tmp, cfg)
        hyb_score, hyb_scope, hyb_crit = compute_hybrid_score(
            ai_score=None,
            det_score=det_score,
            title=tmp.title,
            summary=tmp.summary,
            place=tmp.place,
            scope=tmp.scope,
            matched=tmp.matched,
            criteria=tmp.criteria,
            tags=tags,
            source=d["source"],
            published=d.get("published_at") or d.get("published") or "",
        )
        det_bd = build_calibrated_breakdown(
            hyb_score, hyb_scope, tmp.title, tmp.summary, tmp.place, tmp.matched
        )

        mode = "deterministic"
        ai_stat = get_ai_status(cfg)
        ai_res = None
        if ai_stat.get("configured"):
            try:
                batch_item = {
                    "uid": d["uid"],
                    "source": d["source"],
                    "title": tmp.title,
                    "url": d.get("url") or "",
                    "summary": tmp.summary,
                    "published": d.get("published_at") or d.get("published") or "",
                    "tags": tags,
                    "publisher": d.get("publisher") or "",
                    "image": d.get("image") or "",
                }
                evals = evaluate_batch([batch_item], cfg, batch_size=1)
                ai_res = evals.get(uid)
            except Exception as exc:
                LOG.warning("Re-evaluación IA unitaria falló para %s: %s", uid[:8], exc)

        if ai_res:
            store.update_ai_eval(
                uid,
                ai_res["score"],
                ai_res["axis"],
                ai_res["place"],
                ai_res["reason"],
                ai_res["wa_brief"],
                scope=ai_res.get("scope", hyb_scope),
                criteria=ai_res.get("criteria", hyb_crit),
                breakdown=ai_res.get("breakdown", det_bd),
                raw_ai_score=ai_res.get("raw_ai_score"),
            )
            mode = "ai"
        else:
            def _save_det():
                store.c.execute(
                    """UPDATE items
                    SET score=?, ai_raw_score=NULL, axis=?, place=?, matched=?, scope=?, criteria=?, breakdown=?, ai_reason=?, ai_evaluated=0
                    WHERE uid=?""",
                    (
                        int(hyb_score),
                        tmp.axis,
                        tmp.place,
                        json.dumps(tmp.matched or [], ensure_ascii=False),
                        hyb_scope,
                        json.dumps(hyb_crit or [], ensure_ascii=False),
                        json.dumps(det_bd or {}, ensure_ascii=False),
                        tmp.ai_reason,
                        uid,
                    ),
                )
            store._run_write(_save_det)

        if op:
            store.set_item_handled_by(uid, op)
        store.log_audit_event(
            uid,
            op or f"LAN {(_get_real_client_ip(request) or '')[-11:]}",
            "reevaluar",
            f"Modo {mode} · {(tmp.title or '')[:72]}",
        )
        _invalidate_stats_cache()
        updated_item = store.get_item(uid)
        return {"ok": True, "mode": mode, "item": updated_item}
    finally:
        store.close()


def _is_loopback_ip(ip: str) -> bool:
    clean = (ip or "").strip().lower()
    if clean in ("127.0.0.1", "::1", "localhost", "testclient"):
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def _run_ai_backfill_batch(cfg: dict, limit: int = 60) -> dict:
    store = _get_store(cfg)
    try:
        status = get_ai_status(cfg)
        if not status.get("configured"):
            return {"ok": False, "evaluated": 0, "configured": False, "message": "Proveedor IA no configurado"}
        rows = store.c.execute(
            """SELECT uid, source, title, url, summary, published, tags, publisher, image
            FROM items WHERE ai_evaluated=0 AND score >= 22
            ORDER BY score DESC, datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) DESC
            LIMIT ?""",
            (int(limit),),
        ).fetchall()
        batch = []
        for r in rows:
            d = dict(r)
            try:
                d["tags"] = json.loads(d.get("tags") or "[]")
            except Exception:
                d["tags"] = []
            batch.append(d)
        if not batch:
            return {"ok": True, "evaluated": 0, "configured": True}
        evals = evaluate_batch(batch, cfg, batch_size=20, feedback_examples=store.get_turn_feedback_examples(8))
        updated = 0
        for uid, res in (evals or {}).items():
            try:
                store.update_ai_eval(
                    uid,
                    res["score"],
                    res["axis"],
                    res["place"],
                    res["reason"],
                    res["wa_brief"],
                    scope=res.get("scope", "Informativo"),
                    criteria=res.get("criteria"),
                    breakdown=res.get("breakdown"),
                    raw_ai_score=res.get("raw_ai_score"),
                    det_score=res.get("det_score"),
                )
                updated += 1
            except Exception:
                continue
        return {"ok": True, "evaluated": updated, "requested": len(batch), "configured": True}
    finally:
        store.close()


def _get_ai_pending_count(cfg: dict) -> int:
    st = _get_read_store(cfg)
    return int(st.c.execute("SELECT COUNT(*) FROM items WHERE ai_evaluated=0 AND score >= 22").fetchone()[0])


from routes.operations import build_operations_router

app.include_router(
    build_operations_router(
        load_cfg=lambda: _load_cfg(),
        get_store=lambda c: _get_store(c),
        get_read_store=lambda c: _get_read_store(c),
        get_real_client_ip=lambda r: _get_real_client_ip(r),
        is_loopback_ip=lambda ip: _is_loopback_ip(ip),
        run_ai_backfill=lambda c, lim: _run_ai_backfill_batch(c, lim),
        invalidate_stats_cache=lambda: _invalidate_stats_cache(),
        get_ai_pending_count=lambda c: _get_ai_pending_count(c),
    )
)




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
        store.close()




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
        store.close()


class AlertChannelsPayload(BaseModel):
    enabled: bool = True
    notify_score_100: bool = True
    notify_watch: bool = True
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    webhook_url: str = ""
    webhook_kind: str = "auto"
    clear_telegram: bool = False
    clear_webhook: bool = False


@app.get("/api/alert-channels")
def get_alert_channels(request: Request):
    cfg = _load_cfg()
    store = _get_read_store(cfg)
    is_admin = _is_local_host_request(request) or _has_valid_access_key(request)
    raw = _read_alert_channels_raw(store)
    return _serialize_alert_channels_public(raw, is_admin)


@app.post("/api/alert-channels")
def save_alert_channels(payload: AlertChannelsPayload, request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        prev = _read_alert_channels_raw(store)
        tg_tok = "" if payload.clear_telegram else (payload.telegram_bot_token or "").strip()
        if not tg_tok and not payload.clear_telegram:
            tg_tok = prev.get("telegram_bot_token", "")
        tg_chat = "" if payload.clear_telegram else (payload.telegram_chat_id or "").strip()[:80]
        if not tg_chat and not payload.clear_telegram:
            tg_chat = prev.get("telegram_chat_id", "")

        wh_url = "" if payload.clear_webhook else (payload.webhook_url or "").strip()[:600]
        if not wh_url and not payload.clear_webhook:
            wh_url = prev.get("webhook_url", "")
        if wh_url:
            if not wh_url.startswith("https://") or not _is_safe_public_url(wh_url):
                raise HTTPException(
                    status_code=400,
                    detail="Webhook inválido: debe ser https:// hacia un servidor público (Discord, Teams u otro).",
                )

        wh_kind = (payload.webhook_kind or "auto").strip().lower()
        if wh_kind not in ("auto", "discord", "teams", "generic"):
            wh_kind = "auto"

        clean = {
            "enabled": bool(payload.enabled),
            "notify_score_100": bool(payload.notify_score_100),
            "notify_watch": bool(payload.notify_watch),
            "telegram_bot_token": tg_tok[:240],
            "telegram_chat_id": tg_chat[:80],
            "webhook_url": wh_url[:600],
            "webhook_kind": wh_kind,
        }
        store.set_meta("alert_channels_v1", json.dumps(clean, ensure_ascii=False))
        return _serialize_alert_channels_public(clean, True)
    finally:
        store.close()


@app.post("/api/alert-channels/test")
def test_alert_channels(request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    store = _get_read_store(cfg)
    raw = _read_alert_channels_raw(store)
    has_tg = bool(raw.get("telegram_bot_token") and raw.get("telegram_chat_id"))
    has_wh = bool(raw.get("webhook_url"))
    if not has_tg and not has_wh:
        raise HTTPException(
            status_code=400,
            detail="Configura primero un Bot de Telegram o un Webhook.",
        )
    results = _send_external_alert_now(
        raw,
        title="Prueba de enlace inmediato SIPAC Coahuila (Alertas 100 y Vigilancia Especial)",
        summary="Mensaje de verificación operativa enviado desde el Panel de Configuración.",
        place="COAHUILA",
        source="SIPAC C4i · Prueba",
        url="",
        score=100,
        reason_tag="PRUEBA ENLACE",
    )
    any_ok = any(r.get("ok") for r in results)
    return {"ok": any_ok, "results": results}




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


@app.post("/api/host-whatsapp/open-text")
def open_host_windows_whatsapp_text(request: Request, payload: HostWhatsAppPayload | None = None):
    """Copy a full Shift Briefing text to the local Windows clipboard and launch WhatsApp Desktop."""
    if sys.platform != "win32" or not _is_local_host_request(request):
        return {"ok": False, "host": False}

    text = ((payload.text if payload else "") or "")[:12000]
    phone = (payload.phone if payload else "") or ""
    group_url = (payload.group_url if payload else "") or ""
    wa_uri, direct_group = _build_windows_whatsapp_uri(phone, group_url, "")
    if not wa_uri.startswith("whatsapp://") or any(ch in wa_uri for ch in ("\r", "\n", "\x00")):
        raise HTTPException(status_code=400, detail="URI inválido")

    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "if ($env:SIPAC_CLIP_TXT) { [System.Windows.Forms.Clipboard]::SetText($env:SIPAC_CLIP_TXT) }; "
        "Start-Process $env:SIPAC_WA_URI"
    )
    with _CLIPBOARD_LOCK:
        env = dict(os.environ)
        env["SIPAC_CLIP_TXT"] = text
        env["SIPAC_WA_URI"] = wa_uri
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Sta", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            LOG.warning("Host WhatsApp open-text fallo: %s", proc.stderr.strip()[:200])
            return {"ok": False, "host": True, "direct_group": direct_group}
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
        return FileResponse(
            path=cached,
            media_type=ctype,
            headers={
                "Cache-Control": "public, max-age=604800, immutable",
            },
        )

    cfg = _load_cfg()
    store = _get_read_store(cfg)
    row = store.c.execute(
        "SELECT image, place, source, title FROM items WHERE uid=?", (uid,)
    ).fetchone()

    if row and row["image"] and row["image"] != "sipac://card":
        downloaded = cache_item_image(uid, row["image"])
        if downloaded:
            ctype = _EXT_CTYPE.get(downloaded.suffix.lower(), "image/jpeg")
            return FileResponse(
                path=downloaded,
                media_type=ctype,
                headers={
                    "Cache-Control": "public, max-age=604800, immutable",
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
    background: bool = Query(True),
):
    if background:
        if _SCAN_LOCK.locked() or _SCAN_STATE.get("running"):
            return {
                "skipped": True,
                "running": True,
                "phase": _SCAN_STATE.get("phase", "facebook"),
                "reason": "Escaneo ya en curso",
            }
        threading.Thread(
            target=_execute_scan,
            args=(include_seen, only_with_image, True),
            daemon=True,
        ).start()
        return {"started": True, "running": True, "phase": "facebook"}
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
        store.close()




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
        store.close()


_CONFIG_WRITE_LOCK = threading.Lock()
_TRACKING_QUERY_KEYS = {
    "mibextid",
    "rdid",
    "share_url",
    "fbclid",
    "is_from_webapp",
    "sender_device",
    "_t",
    "_r",
    "igshid",
    "si",
    "feature",
    "s",
    "t",
}


class SuggestedSourcePayload(BaseModel):
    url: str
    name: str = ""
    source_type: str = "pagina"
    category: str = "poblacional"
    municipality: str = ""
    submitted_by: str = ""
    notes: str = ""


class SuggestedSourceStatusPayload(BaseModel):
    status: str


def _clean_user_text(val: str, max_len: int) -> str:
    txt = str(val or "").replace("<", "").replace(">", "")
    txt = re.sub(r"[\x00-\x1f\x7f]+", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _norm_cfg_rss_url(url: str) -> str:
    s = (url or "").strip()
    for p in (
        "http://127.0.0.1:8120",
        "http://localhost:8120",
        "http://127.0.0.1:1200",
        "http://localhost:1200",
        "http://127.0.0.1:18120",
        "http://localhost:18120",
    ):
        if s.lower().startswith(p):
            s = RSSHUB_BASE_URL + s[len(p):]
            break
    return s.rstrip("/").lower()


def _build_suggested_yaml_snippet(
    name: str,
    rss_url: str,
    platform: str,
    category: str,
    municipality: str = "",
) -> str:
    plat_tag = {
        "facebook": "Facebook",
        "tiktok": "TikTok",
        "instagram": "Instagram",
        "x": "X",
        "youtube": "YouTube",
        "telegram": "Telegram",
        "reddit": "Reddit",
    }.get(platform, "WebRSS")
    tags = [plat_tag]
    if category == "ciberseguridad":
        tags.extend(["Ciberseguridad", "cyber_intel"])
    elif category == "ciberneticas_mx":
        tags.extend(["CiberneticasMX", "ciberneticas_mx", "cyber_intel"])
    else:
        tags.extend(["Coahuila", "Estatal", "coahuila_native"])
    if municipality:
        m_clean = _clean_user_text(municipality, 48)
        if m_clean and m_clean.lower() not in {t.lower() for t in tags}:
            tags.append(m_clean)
    safe_name = name.replace('"', '\\"')
    safe_url = rss_url.replace('"', '\\"')
    return (
        f'    - name: "{safe_name}"\n'
        f"      enabled: true\n"
        f"      limit: 15\n"
        f'      url: "{safe_url}"\n'
        f'      tags: [{", ".join(tags)}]'
    )


def _parse_suggested_source_url(
    raw_url: str,
    custom_name: str,
    source_type: str,
    category: str,
    municipality: str,
) -> dict:
    raw = (raw_url or "").strip()
    if not raw or len(raw) > 1000:
        raise HTTPException(status_code=400, detail="Ingresa una URL válida de página, grupo o perfil.")
    if "://" not in raw:
        raw = "https://" + raw.lstrip("/")
    if not _is_safe_public_url(raw):
        raise HTTPException(status_code=400, detail="La URL debe ser pública y válida (http:// o https://).")

    parsed = urlparse(raw)
    clean_q = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_QUERY_KEYS and not k.lower().startswith("utm_")
    ]
    clean_path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if clean_path != "/" and clean_path.endswith("/"):
        clean_path = clean_path.rstrip("/")
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in ("m.facebook.com", "mbasic.facebook.com", "fb.com"):
        host = "facebook.com"
    elif host in ("m.tiktok.com", "vm.tiktok.com"):
        host = "tiktok.com"
    elif host == "twitter.com":
        host = "x.com"
    elif host == "m.instagram.com":
        host = "instagram.com"

    norm_url = urlunparse(("https", host, clean_path, "", urlencode(clean_q), ""))

    cat_val = (category or "poblacional").strip().lower()
    if cat_val not in ("poblacional", "ciberseguridad", "ciberneticas_mx"):
        cat_val = "poblacional"

    req_type = (source_type or "pagina").strip().lower()
    if req_type not in ("pagina", "grupo", "perfil", "canal", "sitio"):
        req_type = "pagina"

    platform = "web"
    rss_url = norm_url
    slug_label = host

    segs = [s for s in clean_path.split("/") if s]
    q_dict = dict(clean_q)

    if host == "facebook.com" or host.endswith(".facebook.com"):
        platform = "facebook"
        if segs and segs[0].lower() == "groups" and len(segs) >= 2:
            if len(segs) >= 4 and segs[2].lower() == "user" and re.sub(r"[^0-9]", "", segs[3]):
                fb_uid = re.sub(r"[^0-9]", "", segs[3])
                req_type = "pagina"
                slug_label = fb_uid
                rss_url = f"{RSSHUB_BASE_URL}/facebook/page/{fb_uid}"
            else:
                req_type = "grupo"
                grp = segs[1]
                slug_label = grp
                if grp.isdigit():
                    rss_url = f"{RSSHUB_BASE_URL}/facebook/group/{grp}"
                else:
                    rss_url = (
                        f"https://news.google.com/rss/search?q=site%3Afacebook.com%2Fgroups%2F"
                        f"{quote(grp)}+when%3A14d&hl=es-419&gl=MX&ceid=MX:es-419"
                    )
        elif clean_path.lower() == "/profile.php" and q_dict.get("id"):
            fb_id = re.sub(r"[^0-9]", "", q_dict["id"])
            if not fb_id:
                raise HTTPException(status_code=400, detail="No se detectó un ID válido en la URL de Facebook.")
            req_type = "pagina"
            slug_label = fb_id
            rss_url = f"{RSSHUB_BASE_URL}/facebook/page/{fb_id}"
        elif segs:
            slug = segs[0]
            if slug.lower() in ("share", "photo.php", "watch", "reel", "events", "marketplace"):
                raise HTTPException(
                    status_code=400,
                    detail="Pega el enlace directo de la página o grupo (no de una publicación o foto individual).",
                )
            req_type = "pagina" if req_type not in ("pagina", "grupo") else req_type
            slug_label = slug
            rss_url = f"{RSSHUB_BASE_URL}/facebook/page/{slug}"
        else:
            raise HTTPException(status_code=400, detail="Indica la página o grupo específico de Facebook.")

    elif host == "tiktok.com" or host.endswith(".tiktok.com"):
        platform = "tiktok"
        req_type = "perfil"
        handle = ""
        for seg in segs:
            if seg.startswith("@") and len(seg) > 1:
                handle = seg[1:]
                break
        if not handle and segs:
            handle = segs[0].lstrip("@")
        if not handle or handle.lower() in ("explore", "following", "foryou", "live"):
            raise HTTPException(status_code=400, detail="Indica un perfil de TikTok válido (ej. https://www.tiktok.com/@cuenta).")
        slug_label = f"@{handle}"
        rss_url = f"{RSSHUB_BASE_URL}/tiktok/user/@{handle}"

    elif host == "instagram.com" or host.endswith(".instagram.com"):
        platform = "instagram"
        req_type = "perfil"
        if not segs or segs[0].lower() in ("p", "reel", "stories", "explore"):
            raise HTTPException(status_code=400, detail="Indica un perfil de Instagram válido (ej. https://www.instagram.com/cuenta).")
        handle = segs[0].lstrip("@")
        slug_label = f"@{handle}"
        rss_url = f"{RSSHUB_BASE_URL}/instagram/user/{handle}"

    elif host == "x.com" or host.endswith(".x.com"):
        platform = "x"
        req_type = "perfil"
        if not segs or segs[0].lower() in ("home", "explore", "search", "i"):
            raise HTTPException(status_code=400, detail="Indica una cuenta de X válida (ej. https://x.com/usuario).")
        handle = segs[0].lstrip("@")
        slug_label = f"@{handle}"
        rss_url = (
            f"https://news.google.com/rss/search?q=site%3Ax.com+%22{quote(handle)}"
            f"%22+when%3A14d&hl=es-419&gl=MX&ceid=MX:es-419"
        )

    elif host in ("t.me", "telegram.me", "telegram.dog"):
        platform = "telegram"
        req_type = "canal"
        ch = segs[1] if (len(segs) >= 2 and segs[0].lower() == "s") else (segs[0] if segs else "")
        ch = ch.lstrip("@")
        if not ch:
            raise HTTPException(status_code=400, detail="Indica un canal público de Telegram válido (ej. https://t.me/canal).")
        slug_label = ch
        rss_url = f"{RSSHUB_BASE_URL}/telegram/channel/{ch}"

    elif host == "reddit.com" or host.endswith(".reddit.com"):
        platform = "reddit"
        req_type = "grupo"
        if len(segs) >= 2 and segs[0].lower() == "r":
            sub = segs[1]
            slug_label = f"r/{sub}"
            rss_url = f"https://www.reddit.com/r/{sub}/new/.rss"
        else:
            raise HTTPException(status_code=400, detail="Indica un subreddit válido (ej. https://www.reddit.com/r/saltillo).")

    elif host in ("youtube.com", "youtu.be") or host.endswith(".youtube.com"):
        platform = "youtube"
        req_type = "canal"
        if len(segs) >= 2 and segs[0].lower() == "channel" and segs[1].startswith("UC"):
            cid = segs[1]
            slug_label = cid
            rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
        elif segs:
            slug_label = segs[-1]
            rss_url = norm_url
        else:
            raise HTTPException(status_code=400, detail="Indica un canal de YouTube válido.")

    else:
        platform = "web"
        if req_type == "pagina":
            req_type = "sitio"
        slug_label = host
        rss_url = norm_url

    plat_prefix = {
        "facebook": "Facebook Grupo" if req_type == "grupo" else "Facebook",
        "tiktok": "TikTok",
        "instagram": "Instagram",
        "x": "X",
        "youtube": "YouTube",
        "telegram": "Telegram",
        "reddit": "Reddit",
        "web": "Web RSS",
    }[platform]

    clean_name = _clean_user_text(custom_name, 90)
    if not clean_name:
        clean_name = f"{plat_prefix} — {slug_label}"
    muni_clean = _clean_user_text(municipality, 48)
    yaml_snippet = _build_suggested_yaml_snippet(
        clean_name, rss_url, platform, cat_val, muni_clean
    )
    return {
        "url": norm_url,
        "normalized_url": norm_url.lower(),
        "name": clean_name,
        "platform": platform,
        "source_type": req_type,
        "category": cat_val,
        "municipality": muni_clean,
        "rss_url": rss_url,
        "yaml_snippet": yaml_snippet,
    }


def _find_existing_config_feed(cfg: dict, rss_url: str, norm_url: str) -> Optional[str]:
    target_rss = _norm_cfg_rss_url(rss_url)
    target_norm = _norm_cfg_rss_url(norm_url)
    for fd in cfg.get("sources", {}).get("rss", []) or []:
        u = _norm_cfg_rss_url(fd.get("url", ""))
        if u and u in (target_rss, target_norm):
            return str(fd.get("name") or u)
    return None


def _append_feed_to_config_yaml(entry_yaml: str):
    with _CONFIG_WRITE_LOCK:
        raw = CONFIG_PATH.read_text(encoding="utf-8")
        marker = "\n  facebook_pages:"
        if marker not in raw:
            raise HTTPException(
                status_code=500,
                detail="No se localizó el bloque facebook_pages en config.yaml",
            )
        idx = raw.index(marker)
        new_raw = raw[:idx] + "\n" + entry_yaml.rstrip() + "\n" + raw[idx:]
        parsed = yaml.safe_load(new_raw)
        if not isinstance(parsed, dict) or not parsed.get("sources", {}).get("rss"):
            raise HTTPException(status_code=500, detail="Validación YAML inválida")
        tmp_path = CONFIG_PATH.with_suffix(".yaml.tmp")
        tmp_path.write_text(new_raw, encoding="utf-8")
        os.replace(tmp_path, CONFIG_PATH)
        with _CFG_LOCK:
            _CFG_CACHE["data"] = None
            _CFG_CACHE["mtime"] = 0.0
    _invalidate_stats_cache()


def _format_suggested_row(row: dict, is_admin: bool) -> dict:
    item = dict(row)
    if not is_admin and item.get("submitted_ip"):
        ip_parts = str(item["submitted_ip"]).split(".")
        item["submitted_ip"] = (
            f"***.***.{ip_parts[2]}.{ip_parts[3]}" if len(ip_parts) == 4 else "LAN"
        )
    item["yaml_snippet"] = _build_suggested_yaml_snippet(
        item.get("name") or "Fuente Coahuila",
        item.get("rss_url") or item.get("url") or "",
        item.get("platform") or "web",
        item.get("category") or "poblacional",
        item.get("municipality") or "",
    )
    return item


@app.get("/api/suggested-sources")
def list_suggested_sources_endpoint(
    request: Request,
    status: Optional[str] = Query(None, max_length=24),
):
    cfg = _load_cfg()
    store = _get_read_store(cfg)
    is_admin = _is_local_host_request(request) or _has_valid_access_key(request)
    st_filter = (status or "").strip().lower() or None
    rows = store.list_suggested_sources(status=st_filter, limit=250)
    return {
        "items": [_format_suggested_row(r, is_admin) for r in rows],
        "counts": store.suggested_sources_counts(),
        "is_admin": is_admin,
    }


@app.post("/api/suggested-sources")
def create_suggested_source_endpoint(
    payload: SuggestedSourcePayload,
    request: Request,
):
    parsed = _parse_suggested_source_url(
        payload.url,
        payload.name,
        payload.source_type,
        payload.category,
        payload.municipality,
    )
    cfg = _load_cfg()
    existing_cfg = _find_existing_config_feed(cfg, parsed["rss_url"], parsed["normalized_url"])
    if existing_cfg:
        raise HTTPException(
            status_code=409,
            detail=f"Esta fuente ya está monitoreada en SIPAC ({existing_cfg}).",
        )
    client_ip = _get_real_client_ip(request)
    submitted_by = _clean_user_text(payload.submitted_by, 48) or (
        "Equipo principal" if _is_local_host_request(request) else "Compañero LAN"
    )
    notes = _clean_user_text(payload.notes, 240)
    store = _get_store(cfg)
    try:
        row, created = store.add_suggested_source(
            url=parsed["url"],
            normalized_url=parsed["normalized_url"],
            name=parsed["name"],
            platform=parsed["platform"],
            source_type=parsed["source_type"],
            category=parsed["category"],
            municipality=parsed["municipality"],
            submitted_by=submitted_by,
            submitted_ip=client_ip,
            notes=notes,
            rss_url=parsed["rss_url"],
        )
    finally:
        store.close()

    if not created:
        st_label = row.get("status", "pendiente")
        raise HTTPException(
            status_code=409,
            detail=f"Esta página o grupo ya fue sugerido antes (estado actual: {st_label}).",
        )
    _invalidate_stats_cache()
    is_admin = _is_local_host_request(request) or _has_valid_access_key(request)
    return {
        "ok": True,
        "item": _format_suggested_row(row, is_admin),
        "yaml_snippet": parsed["yaml_snippet"],
    }


@app.post("/api/suggested-sources/{sug_id}/status")
def update_suggested_source_status_endpoint(
    sug_id: int,
    payload: SuggestedSourceStatusPayload,
    request: Request,
):
    _require_host_or_key(request)
    next_status = (payload.status or "").strip().lower()
    if next_status not in ("pendiente", "agregada", "descartada"):
        raise HTTPException(status_code=400, detail="Estado no válido.")
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.update_suggested_source_status(sug_id, next_status)
        if not row:
            raise HTTPException(status_code=404, detail="Sugerencia no encontrada.")
    finally:
        store.close()
    _invalidate_stats_cache()
    return {"ok": True, "item": _format_suggested_row(row, True)}


@app.post("/api/suggested-sources/{sug_id}/approve")
def approve_suggested_source_endpoint(sug_id: int, request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.get_suggested_source(sug_id)
        if not row:
            raise HTTPException(status_code=404, detail="Sugerencia no encontrada.")
        rss_url = (row.get("rss_url") or row.get("url") or "").strip()
        norm_u = (row.get("normalized_url") or "").strip()
        existing = _find_existing_config_feed(cfg, rss_url, norm_u)
        if not existing:
            snippet = _build_suggested_yaml_snippet(
                row.get("name") or "Fuente Coahuila",
                rss_url,
                row.get("platform") or "web",
                row.get("category") or "poblacional",
                row.get("municipality") or "",
            )
            _append_feed_to_config_yaml(snippet)
            msg = f"Fuente integrada a config.yaml ({row.get('name')}). Se cargará en el siguiente escaneo."
        else:
            msg = f"Ya existía en config.yaml ({existing}); marcada como agregada."
        updated = store.update_suggested_source_status(sug_id, "agregada")
    finally:
        store.close()
    _invalidate_stats_cache()
    return {
        "ok": True,
        "item": _format_suggested_row(updated or row, True),
        "message": msg,
    }


@app.post("/api/suggested-sources/{sug_id}/delete")
def delete_suggested_source_endpoint(sug_id: int, request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        deleted = store.delete_suggested_source(sug_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Sugerencia no encontrada.")
    finally:
        store.close()
    _invalidate_stats_cache()
    return {"ok": True}


class WatchTermPayload(BaseModel):
    term: str
    notes: str = ""
    created_by: str = ""


class ProbeSourcePayload(BaseModel):
    source_name: str


class DisableSourcesPayload(BaseModel):
    source_name: str = ""
    min_consecutive_errors: int = 0


def _disable_rss_sources_in_cfg(target_names: set[str]) -> list[str]:
    """Set enabled: false in-place inside config.yaml for matching RSS source names while preserving comments."""
    if not target_names:
        return []
    with _CFG_LOCK:
        raw = CONFIG_PATH.read_text(encoding="utf-8")
        lines = raw.splitlines(keepends=True)
        out_lines: list[str] = []
        disabled_names: list[str] = []
        in_rss = False
        cur_block_idx: int | None = None
        cur_name = ""
        cur_has_enabled = False
        cur_indent = "      "

        def _flush_block():
            nonlocal cur_block_idx, cur_name, cur_has_enabled
            if cur_block_idx is not None and cur_name in target_names:
                if not cur_has_enabled:
                    out_lines.insert(cur_block_idx + 1, f"{cur_indent}enabled: false\n")
                if cur_name not in disabled_names:
                    disabled_names.append(cur_name)
            cur_block_idx = None
            cur_name = ""
            cur_has_enabled = False

        for line in lines:
            if not in_rss:
                out_lines.append(line)
                if re.match(r"^\s{2}rss:\s*(?:#.*)?$", line):
                    in_rss = True
                continue

            if re.match(r"^\s{2}[a-zA-Z0-9_]+:\s*(?:#.*)?$", line) or (line.strip() and not line.startswith(" ")):
                _flush_block()
                in_rss = False
                out_lines.append(line)
                continue

            m_name = re.match(r"^(\s*)-\s+name:\s*(.+?)\s*$", line)
            if m_name:
                _flush_block()
                try:
                    parsed_name = str(yaml.safe_load(m_name.group(2)) or "").strip()
                except Exception:
                    parsed_name = m_name.group(2).strip().strip('"').strip("'")
                cur_name = parsed_name
                cur_indent = m_name.group(1) + "  "
                cur_block_idx = len(out_lines)
                out_lines.append(line)
                continue

            if cur_name and cur_name in target_names:
                m_en = re.match(r"^(\s*)enabled:\s*(true|false)(.*)$", line, re.IGNORECASE)
                if m_en:
                    cur_has_enabled = True
                    if m_en.group(2).lower() == "true":
                        eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                        line = f"{m_en.group(1)}enabled: false{m_en.group(3)}{eol}"
            out_lines.append(line)

        _flush_block()
        new_raw = "".join(out_lines)
        yaml.safe_load(new_raw)
        tmp_path = CONFIG_PATH.with_suffix(".yaml.tmp")
        tmp_path.write_text(new_raw, encoding="utf-8")
        os.replace(tmp_path, CONFIG_PATH)
        _CFG_CACHE["mtime"] = 0.0
        _CFG_CACHE["data"] = None
        return disabled_names


def _match_watch_terms(
    title: str, summary: str, source: str, place: str, active_terms: list[dict]
) -> list[str]:
    if not active_terms:
        return []
    haystack = _sql_norm(f"{title or ''} {summary or ''} {source or ''} {place or ''}")
    hits: list[str] = []
    for wt in active_terms:
        nt = (wt.get("normalized_term") or "").strip()
        if nt and nt in haystack:
            hits.append(wt.get("term") or nt)
    return hits


@app.get("/api/watch-terms")
def list_watch_terms_endpoint():
    cfg = _load_cfg()
    store = _get_read_store(cfg)
    items = store.list_watch_terms(only_active=False)
    active_count = sum(1 for it in items if it.get("active"))
    return {"items": items, "active_count": active_count}


@app.post("/api/watch-terms")
def create_watch_term_endpoint(payload: WatchTermPayload, request: Request):
    clean_term = _clean_user_text(payload.term, 80)
    if len(clean_term) < 2:
        raise HTTPException(
            status_code=400,
            detail="Escribe al menos 2 caracteres para vigilar (ej. placa, colonia o nombre).",
        )
    notes = _clean_user_text(payload.notes, 180)
    created_by = _clean_user_text(payload.created_by, 48) or (
        "Equipo principal" if _is_local_host_request(request) else "Guardia LAN"
    )
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row, created = store.add_watch_term(clean_term, notes=notes, created_by=created_by)
    finally:
        store.close()
    if not created:
        raise HTTPException(
            status_code=409,
            detail=f"El objetivo '{row.get('term', clean_term)}' ya existe en Vigilancia Especial.",
        )
    row["active"] = bool(row.get("active", 1))
    _invalidate_stats_cache()
    return {"ok": True, "item": row}


@app.post("/api/watch-terms/{term_id}/toggle")
def toggle_watch_term_endpoint(term_id: int):
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        row = store.toggle_watch_term(term_id)
        if not row:
            raise HTTPException(status_code=404, detail="Objetivo no encontrado.")
    finally:
        store.close()
    _invalidate_stats_cache()
    return {"ok": True, "item": row}


@app.post("/api/watch-terms/{term_id}/delete")
def delete_watch_term_endpoint(term_id: int):
    cfg = _load_cfg()
    store = _get_store(cfg)
    try:
        deleted = store.delete_watch_term(term_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Objetivo no encontrado.")
    finally:
        store.close()
    _invalidate_stats_cache()
    return {"ok": True}


@app.get("/api/sources/health")
def get_sources_health_endpoint(request: Request):
    cfg = _load_cfg()
    store = _get_read_store(cfg)
    health_map = store.list_source_health()
    activity_map = store.source_item_activity()
    is_admin = _is_local_host_request(request) or _has_valid_access_key(request)

    rows: list[dict] = []
    seen_names: set[str] = set()

    for fd in cfg.get("sources", {}).get("rss", []) or []:
        if not fd.get("enabled", True):
            continue
        name = str(fd.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        url = str(fd.get("url") or "")
        tags = fd.get("tags") or []
        ch = classify_media_channel(name, tags, url)
        h = health_map.get(name, {})
        act = activity_map.get(name, {})
        total_items = int(act.get("total_items") or 0)
        items_24h = int(act.get("items_24h") or 0)
        consec_err = int(h.get("consecutive_errors") or 0)
        last_status = h.get("last_status") or "unknown"
        if consec_err >= 1:
            health_state = "error"
        elif items_24h > 0 or last_status == "ok" or total_items > 0:
            health_state = "activa"
        else:
            health_state = "sin_actividad"
        rows.append({
            "name": name,
            "channel": ch,
            "url": url,
            "kind": "rss",
            "health_state": health_state,
            "total_items": total_items,
            "items_24h": items_24h,
            "last_item_at": act.get("last_item_at") or "",
            "last_checked_at": h.get("last_checked_at") or "",
            "last_ok_at": h.get("last_ok_at") or "",
            "last_status": last_status,
            "last_error": h.get("last_error") or "",
            "consecutive_errors": consec_err,
            "last_items_count": int(h.get("last_items_count") or 0),
        })

    if cfg.get("sources", {}).get("reddit_arctic", {}).get("enabled"):
        for sub in cfg["sources"]["reddit_arctic"].get("subreddits", []) or []:
            sname = str(sub.get("name") or f"Reddit — r/{sub.get('subreddit', '')}").strip()
            if sname in seen_names:
                continue
            seen_names.add(sname)
            act = activity_map.get(sname, {})
            tot = int(act.get("total_items") or 0)
            i24 = int(act.get("items_24h") or 0)
            rows.append({
                "name": sname,
                "channel": "reddit",
                "url": f"https://www.reddit.com/r/{sub.get('subreddit', '')}",
                "kind": "arctic",
                "health_state": "activa" if tot > 0 else "sin_actividad",
                "total_items": tot,
                "items_24h": i24,
                "last_item_at": act.get("last_item_at") or "",
                "last_checked_at": "",
                "last_ok_at": "",
                "last_status": "ok" if tot > 0 else "unknown",
                "last_error": "",
                "consecutive_errors": 0,
                "last_items_count": 0,
            })

    order_rank = {"error": 0, "sin_actividad": 1, "activa": 2}
    rows.sort(
        key=lambda r: (
            order_rank.get(r["health_state"], 3),
            -r["consecutive_errors"],
            -r["items_24h"],
            -r["total_items"],
            r["name"].lower(),
        )
    )

    disabled_count = sum(
        1 for fd in (cfg.get("sources", {}).get("rss", []) or []) if not fd.get("enabled", True)
    )
    chronic_error_count = sum(
        1 for r in rows if r["kind"] == "rss" and int(r.get("consecutive_errors") or 0) >= 5
    )

    summary = {
        "total": len(rows),
        "activa": 0,
        "sin_actividad": 0,
        "error": 0,
        "chronic_error_count": chronic_error_count,
        "disabled_count": disabled_count,
    }
    by_channel: dict[str, dict] = {}
    for r in rows:
        summary[r["health_state"]] += 1
        ch = r["channel"]
        bucket = by_channel.setdefault(ch, {"total": 0, "activa": 0, "sin_actividad": 0, "error": 0})
        bucket["total"] += 1
        bucket[r["health_state"]] += 1

    return {
        "summary": summary,
        "by_channel": by_channel,
        "items": rows,
        "is_admin": is_admin,
    }


@app.post("/api/sources/health/probe")
def probe_source_health_endpoint(payload: ProbeSourcePayload, request: Request):
    _require_host_or_key(request)
    target_name = _clean_user_text(payload.source_name, 140)
    cfg = _load_cfg()
    target_feed = None
    for fd in cfg.get("sources", {}).get("rss", []) or []:
        if (fd.get("name") or "").strip() == target_name:
            target_feed = fd
            break
    if not target_feed:
        raise HTTPException(status_code=404, detail="Fuente RSS no localizada en config.yaml.")

    res = probe_single_rss_feed(target_feed)
    ch = classify_media_channel(
        target_feed.get("name", ""),
        target_feed.get("tags", []),
        target_feed.get("url", ""),
    )
    rec = {**res, "channel": ch}
    store = _get_store(cfg)
    try:
        store.record_source_health_batch([rec])
    finally:
        store.close()

    return {
        "ok": res["status"] in ("ok", "empty"),
        "source_name": target_name,
        "status": res["status"],
        "items_count": res["items_count"],
        "error": res["error"],
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/sources/health/disable")
def disable_sources_health_endpoint(payload: DisableSourcesPayload, request: Request):
    _require_host_or_key(request)
    cfg = _load_cfg()
    target_name = _clean_user_text(payload.source_name, 140)
    min_errs = int(payload.min_consecutive_errors or 0)
    targets: set[str] = set()

    if target_name:
        targets.add(target_name)
    elif min_errs >= 1:
        store = _get_read_store(cfg)
        health_map = store.list_source_health()
        for fd in cfg.get("sources", {}).get("rss", []) or []:
            if not fd.get("enabled", True):
                continue
            fname = str(fd.get("name") or "").strip()
            if not fname:
                continue
            consec = int((health_map.get(fname) or {}).get("consecutive_errors") or 0)
            if consec >= min_errs:
                targets.add(fname)
    else:
        raise HTTPException(status_code=400, detail="Indica source_name o min_consecutive_errors >= 1.")

    if not targets:
        return {"ok": True, "disabled_count": 0, "disabled_names": []}

    disabled = _disable_rss_sources_in_cfg(targets)
    _invalidate_cfg_cache()
    _invalidate_stats_cache()
    return {
        "ok": True,
        "disabled_count": len(disabled),
        "disabled_names": disabled,
    }
