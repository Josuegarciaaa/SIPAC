import html
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import unicodedata
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import feedparser
import httpx
import requests
from googlenewsdecoder import gnewsdecoder
from selectolax.lexbor import LexborHTMLParser

from models import Item

UA = "SIPAC-Coahuila/2.2 (+https://coahuila.gob.mx)"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BROWSER_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}
KEV_URL = (
    "https://www.cisa.gov/sites/default/files/feeds/"
    "known_exploited_vulnerabilities.json"
)
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.I)
_IMG_TAG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)
_VIDEO_POSTER_RE = re.compile(r'<video[^>]+poster=["\']([^"\']+)["\']', re.I)
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U00002300-\U000023FF"
    "\U00002B00-\U00002BFF"
    "\u200d\ufe0f\u200b"
    "]+",
    flags=re.UNICODE,
)


def strip_emojis(text: str) -> str:
    """Remove emojis, pictographs, and leading bullet clutter from text."""
    cleaned = _EMOJI_RE.sub(" ", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return re.sub(r"^[\s•·\-–—:|]+", "", cleaned).strip()


_SEO_FOOTER_RE = re.compile(
    r"\s*\|\s*(?:Peri[oó]dico\s+Z[oó]calo|El\s+Heraldo\s+de\s+Saltillo|Tele\s+Saltillo|Vanguardia|El\s+Siglo\s+de\s+Torre[oó]n)\b.*$",
    re.I,
)
_SEO_LIST_RE = re.compile(
    r"\s*(?:\|\s*)?Noticias\s+de\s+Saltillo,\s*Torre[oó]n,\s*Piedras\s+Negras.*$",
    re.I,
)
_STUB_TAG_RE = re.compile(r"^#?[A-ZÁÉÍÓÚÜÑ0-9_]{2,22}$")
_ABBREV_END_RE = re.compile(
    r"\b(?:Dip|Lic|Ing|Dr|Dra|Sr|Sra|Srta|Gral|Cmdte|Col|Av|Blvd|Carr|Prof|Profa|C)\.$",
    re.I,
)
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\bDip)(?<!\bLic)(?<!\bIng)(?<!\bDr)(?<!\bDra)(?<!\bSr)(?<!\bSra)(?<!\bCol)(?<!\bAv)(?<=[.!?])\s+"
)
_TRACKING_PARAMS = frozenset({"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "mibextid", "igsh", "igshid"})


def clean_seo_noise(text: str) -> str:
    """Remove trailing newspaper SEO link-preview footers and excess spaces."""
    s = strip_emojis(text or "")
    s = _SEO_FOOTER_RE.sub("", s)
    s = _SEO_LIST_RE.sub("", s)
    return re.sub(r"\s+", " ", s).strip(" |·-")


def compute_content_fp(title: str, summary: str = "") -> str:
    """Compute a normalized alphanumeric fingerprint immune to rotating Facebook pfbid tokens."""
    combined = f"{clean_seo_noise(title)} {clean_seo_noise(summary)}"
    nfkd = unicodedata.normalize("NFKD", combined)
    plain = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()
    plain = re.sub(r"https?://\S+", " ", plain)
    plain = re.sub(r"\b(?:ultimahora|urgente|local|np noticias)\b", " ", plain)
    plain = re.sub(r"[^a-z0-9]+", " ", plain).strip()
    return plain[:160]


def repair_patrol_headline(raw_title: str, clean_summary: str = "") -> str:
    """Repair truncated, asterisk-wrapped, or hashtag-only headlines using the full post summary."""
    title = clean_seo_noise(raw_title)
    summary = clean_seo_noise(clean_summary)
    if title.startswith("*") and title.endswith("*") and len(title) > 2:
        title = title.strip("* ").strip()
    elif title.startswith("*"):
        title = title.lstrip("* ").strip()
    title = re.sub(r"^NP\s+NOTICIAS\s*\|\s*", "", title, flags=re.I).strip()

    t_low = title.lower()
    is_stub = (
        not title
        or _STUB_TAG_RE.match(title) is not None
        or _ABBREV_END_RE.search(title) is not None
        or (len(title) < 22 and len(summary) >= 35)
        or (title.endswith(("...", "…")) and len(summary) >= 35)
    )
    if is_stub and summary:
        cand = summary
        cand = re.sub(r"^(?:#[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9_]+\s*)+", "", cand).strip()
        cand = re.sub(r"^NP\s+NOTICIAS\s*\|\s*", "", cand, flags=re.I).strip()
        cand = cand.strip("* ").strip()
        if cand:
            parts = _SENTENCE_SPLIT_RE.split(cand, maxsplit=1)
            first = parts[0].strip() if parts else cand
            if 24 <= len(first) <= 155:
                return first
            if len(cand) <= 145:
                return cand
            return cand[:145].rsplit(" ", 1)[0].strip()

    if len(title) > 155:
        title = title[:155].rsplit(" ", 1)[0].strip()
    if title.endswith(("...", "…")) and summary and summary.lower().startswith(t_low.rstrip(".… ")[:25]):
        parts = _SENTENCE_SPLIT_RE.split(summary, maxsplit=1)
        first = parts[0].strip() if parts else summary
        if 20 <= len(first) <= 155:
            return first
    return title.rstrip(".… ").strip() if title.endswith(("...", "…")) else title


def _clean_opening_headline(raw_title: str, clean_summary: str) -> str:
    return repair_patrol_headline(raw_title, clean_summary)


def stable_rss_uid(
    store, feed_url: str, link: str, title: str, summary: str = "", published: str = ""
) -> str:
    """Derive a stable UID across rotating Facebook pfbid0 links."""
    low = (link or "").lower()
    for pat in (
        r"/videos/(\d+)",
        r"/reel/(\d+)",
        r"[?&]story_fbid=(\d+)\b",
        r"[?&]fbid=(\d+)\b",
    ):
        m = re.search(pat, link or "", flags=re.I)
        if m:
            return store.uid("rss_num", feed_url, m.group(1))
    if "facebook.com" in low and "pfbid" in low:
        fp = compute_content_fp(title, summary)
        if len(fp) >= 15:
            return store.uid("rss_fp", feed_url, fp)
        return store.uid("rss_fp", feed_url, published or link)
    try:
        p = urlparse(link)
        kept = [
            (k, v)
            for k, v in parse_qsl(p.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_PARAMS
            and not k.startswith("__cft__")
            and k != "__tn__"
        ]
        clean_link = urlunparse((p.scheme, p.netloc, p.path, p.params, urlencode(kept), ""))
    except Exception:
        clean_link = link
    return store.uid("rss", feed_url, clean_link)
_IGNORED_IMG_PARTS = (
    "gstatic.com",
    "news.google.com",
    "googleusercontent.com",
    "facebook.com/tr",
    "doubleclick.net",
    "pixel",
    "spacer",
    "1x1",
    "favicon",
    ".svg",
    "data:image",
)


def _is_valid_image(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    low = url.lower()
    return not any(part in low for part in _IGNORED_IMG_PARTS)


def _clean_title_and_publisher(raw_title: str, default_pub: str = "") -> tuple[str, str]:
    title = " ".join((raw_title or "").split())
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if 2 <= len(tail) <= 60 and len(head) >= 15:
            return head.strip(), tail.strip()
    return title, default_pub


def _extract_rss_image(entry) -> str:
    for media in entry.get("media_content", []) or []:
        mtype = (media.get("type") or "").lower()
        mmedium = (media.get("medium") or "").lower()
        url = html.unescape((media.get("url") or "").strip())
        if (
            (mtype and not mtype.startswith("image/"))
            or mmedium in ("video", "audio")
            or "youtube.com/v/" in url.lower()
            or ".swf" in url.lower()
        ):
            continue
        if _is_valid_image(url):
            return url
    for thumb in entry.get("media_thumbnail", []) or []:
        url = html.unescape((thumb.get("url") or "").strip())
        if _is_valid_image(url):
            return url
    for enc in entry.get("enclosures", []) or []:
        url = html.unescape((enc.get("href") or enc.get("url") or "").strip())
        etype = (enc.get("type") or "").lower()
        if (not etype or etype.startswith("image/")) and _is_valid_image(url):
            return url
    for key in ("summary", "description"):
        raw = entry.get(key, "") or ""
        for rx in (_IMG_TAG_RE, _VIDEO_POSTER_RE):
            m = rx.search(raw)
            if m:
                url = html.unescape(m.group(1).strip())
                if _is_valid_image(url):
                    return url
    for item in entry.get("content", []) or []:
        raw = item.get("value", "") or ""
        for rx in (_IMG_TAG_RE, _VIDEO_POSTER_RE):
            m = rx.search(raw)
            if m:
                url = html.unescape(m.group(1).strip())
                if _is_valid_image(url):
                    return url
    return ""


def _extract_jsonld_image(obj, base_url: str) -> str:
    if isinstance(obj, list):
        for el in obj:
            res = _extract_jsonld_image(el, base_url)
            if res:
                return res
    elif isinstance(obj, dict):
        for key in ("image", "thumbnailUrl"):
            val = obj.get(key)
            if isinstance(val, str):
                candidate = urljoin(base_url, val.strip())
                if _is_valid_image(candidate):
                    return candidate
            elif isinstance(val, dict) and isinstance(val.get("url"), str):
                candidate = urljoin(base_url, val["url"].strip())
                if _is_valid_image(candidate):
                    return candidate
            elif isinstance(val, list):
                res = _extract_jsonld_image(val, base_url)
                if res:
                    return res
        if "@graph" in obj:
            res = _extract_jsonld_image(obj["@graph"], base_url)
            if res:
                return res
    return ""


def _extract_html_image(html_text: str, final_url: str) -> str:
    tree = LexborHTMLParser(html_text)
    meta_selectors = (
        'meta[property="og:image:secure_url"]',
        'meta[property="og:image"]',
        'meta[name="twitter:image"]',
        'meta[name="twitter:image:src"]',
        'meta[property="twitter:image"]',
        'link[rel="image_src"]',
    )
    for sel in meta_selectors:
        node = tree.css_first(sel)
        if node:
            raw = (node.attributes.get("content") or node.attributes.get("href") or "").strip()
            if raw:
                candidate = urljoin(final_url, raw)
                if _is_valid_image(candidate):
                    return candidate

    for script in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.text() or "{}")
            candidate = _extract_jsonld_image(data, final_url)
            if candidate:
                return candidate
        except Exception:
            continue

    for img_sel in ("article img", "main img", "figure img", ".entry-content img", "img"):
        for img in tree.css(img_sel)[:8]:
            src = (
                img.attributes.get("data-src")
                or img.attributes.get("data-lazy-src")
                or img.attributes.get("src")
                or ""
            ).strip()
            if not src:
                continue
            low_src = src.lower()
            if any(w in low_src for w in ("logo", "avatar", "icon", "badge", "banner-ad")):
                continue
            candidate = urljoin(final_url, src)
            if _is_valid_image(candidate):
                return candidate

    return ""


def resolve_article_url(url: str) -> str:
    """Decode Google News wrapper URLs into the original publisher URL."""
    if "news.google.com" in url:
        try:
            decoded = gnewsdecoder(url, interval=0)
            if (decoded.get("status") or decoded.get("success")) and decoded.get("decoded_url"):
                return decoded["decoded_url"]
        except Exception:
            pass
    return url


def fetch_og_image(url: str) -> str:
    """Fetch an article page over HTTP/2 and extract its lead photograph."""
    target = resolve_article_url(url)
    if any(b in target.lower() for b in ("facebook.com", "instagram.com", "tiktok.com")):
        return ""
    try:
        with httpx.Client(
            http2=True,
            follow_redirects=True,
            timeout=6.0,
            headers=BROWSER_HEADERS,
        ) as client:
            r = client.get(target)
            if r.status_code != 200:
                return ""
            return _extract_html_image(r.text[:250000], str(r.url))
    except Exception:
        return ""


def _enrich_single(item: Item) -> Item:
    real_url = resolve_article_url(item.url)
    item.url = real_url
    if not item.image:
        item.image = fetch_og_image(real_url)
    return item


def enrich_items(items: list[Item], max_workers: int = 12) -> list[Item]:
    """Resolve Google News URLs and extract images concurrently."""
    if not items:
        return items
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_enrich_single, it) for it in items]
        for fut in as_completed(futures):
            try:
                fut.result()
            except Exception:
                pass
    return items


_AUTO_SHARD_LOCK = threading.Lock()
_AUTO_SHARD_IDX = 0
_GNEWS_SEM = threading.Semaphore(4)
_HOST_SEMS_LOCK = threading.Lock()
_HOST_SEMS: dict[str, threading.Semaphore] = {}


def _get_host_sem(host: str) -> threading.Semaphore:
    key = (host or "").lower().strip()
    with _HOST_SEMS_LOCK:
        sem = _HOST_SEMS.get(key)
        if sem is None:
            sem = threading.Semaphore(2)
            _HOST_SEMS[key] = sem
        return sem


RSSHUB_BASE_URL = os.getenv("RSSHUB_BASE_URL", "http://127.0.0.1:18120").rstrip("/")


def _is_local_rsshub_url(url: str) -> bool:
    u = url or ""
    return (
        "://127.0.0.1:18120/" in u
        or "://localhost:18120/" in u
        or "://127.0.0.1:8120/" in u
        or "://localhost:8120/" in u
        or "://127.0.0.1:1200/" in u
        or "://localhost:1200/" in u
        or f"{RSSHUB_BASE_URL}/" in u
    )


def _normalize_rsshub_url(url: str) -> str:
    u = url or ""
    for prefix in (
        "http://127.0.0.1:18120",
        "http://localhost:18120",
        "http://127.0.0.1:8120",
        "http://localhost:8120",
        "http://127.0.0.1:1200",
        "http://localhost:1200",
    ):
        if u.startswith(prefix + "/") or u == prefix:
            return RSSHUB_BASE_URL + u[len(prefix):]
    return u


_TELEGRAM_CHANNEL_URL_RE = re.compile(
    r"(?:^https?://(?:www\.)?t\.me/(?:s/)?|^https?://(?:127\.0\.0\.1|localhost):\d+/telegram/channel/)([A-Za-z0-9_]{3,64})(?:[/?#].*)?$",
    re.I,
)


def _extract_telegram_channel_handle(url: str) -> str:
    """Extract public Telegram channel handle from t.me or local RSSHub Telegram URLs."""
    m = _TELEGRAM_CHANNEL_URL_RE.match((url or "").strip())
    if not m:
        return ""
    handle = m.group(1).strip()
    if handle.lower() in ("joinchat", "addstickers", "share", "proxy", "socks", "iv"):
        return ""
    return handle


def _parse_telegram_public_html(handle: str, html_text: str, limit: int) -> list[dict]:
    """Parse https://t.me/s/<handle> HTML messages into feedparser-compatible entry dicts."""
    if not html_text or "tgme_widget_message_wrap" not in html_text:
        return []

    avatar_img = ""
    m_og = re.search(
        r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']',
        html_text,
        re.I,
    )
    if m_og and _is_valid_image(m_og.group(1).strip()):
        avatar_img = html.unescape(m_og.group(1).strip())
    if not avatar_img:
        m_av = re.search(
            r'tgme_page_photo_image[^>]*>\s*<img[^>]+src=["\']([^"\']+)["\']',
            html_text,
            re.I,
        )
        if m_av and _is_valid_image(m_av.group(1).strip()):
            avatar_img = html.unescape(m_av.group(1).strip())

    blocks = html_text.split('<div class="tgme_widget_message_wrap')
    entries: list[dict] = []
    for blk in reversed(blocks[1:]):
        m_post = re.search(r'data-post=["\']([^"\']+)["\']', blk)
        if not m_post:
            continue
        post_id = m_post.group(1).strip()
        link = f"https://t.me/{post_id}"

        m_time = re.search(r'<time[^>]+datetime=["\']([^"\']+)["\']', blk)
        published = m_time.group(1).strip() if m_time else ""

        m_txt = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            blk,
            re.S,
        )
        raw_txt = m_txt.group(1) if m_txt else ""
        if not raw_txt:
            m_lp = re.search(
                r'<div class="tgme_widget_message_link_preview_title[^"]*"[^>]*>(.*?)</div>',
                blk,
                re.S,
            )
            raw_txt = m_lp.group(1) if m_lp else ""
        if not raw_txt:
            continue

        txt_spaced = re.sub(r"<br\s*/?>", "\n", raw_txt, flags=re.I)
        txt_plain = html.unescape(re.sub(r"<[^>]+>", " ", txt_spaced))
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in txt_plain.splitlines()]
        lines = [ln for ln in lines if ln]
        full_text = " ".join(lines).strip()
        if len(full_text) < 12:
            continue

        first_line = lines[0] if lines else full_text
        first_sent = re.split(r"(?<=[.!?])\s+", first_line, maxsplit=1)[0]
        title = (first_sent if len(first_sent) >= 20 else first_line)[:150].strip()
        if len(title) < 12:
            title = full_text[:150].strip()

        img_url = ""
        m_img = re.search(
            r"(?:tgme_widget_message_photo_wrap|link_preview_image|tgme_widget_message_video_thumb)[^>]*style=[\"'][^\"']*background-image:url\([\"']?([^\"')]+)[\"']?\)",
            blk,
            re.I,
        )
        if m_img:
            cand = html.unescape(m_img.group(1).strip())
            if _is_valid_image(cand):
                img_url = cand
        if not img_url and avatar_img:
            img_url = avatar_img

        entry = {
            "link": link,
            "title": title,
            "summary": full_text[:600],
            "published": published,
            "media_content": [{"url": img_url, "type": "image/jpeg"}] if img_url else [],
        }
        entries.append(entry)
        if len(entries) >= limit:
            break
    return entries


def _fetch_telegram_channel_direct(feed: dict, handle: str, limit: int):
    """Fetch public Telegram channel posts directly from https://t.me/s/<handle> without Docker."""
    url = f"https://t.me/s/{handle}"
    try:
        with _get_host_sem("t.me"):
            time.sleep(0.12)
            with httpx.Client(
                follow_redirects=True,
                timeout=12.0,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "es-MX,es;q=0.9",
                },
            ) as client:
                r = client.get(url)
        if r.status_code != 200:
            return feed, [], "error", f"HTTP {r.status_code}"
        entries = _parse_telegram_public_html(handle, r.text, limit)
        return feed, entries, ("ok" if entries else "empty"), ""
    except Exception as exc:
        return feed, [], "error", type(exc).__name__


def _parse_feed_payload(feed, payload, limit: int):
    if payload:
        p = feedparser.parse(payload)
        if p.entries:
            return feed, p.entries[:limit], "ok", ""
    return feed, [], "empty", ""


def _fetch_rss_entries(feed, bypass_gnews_sem: bool = False):
    raw_url = feed.get("url") or ""
    limit = int(feed.get("limit", 25))
    tg_handle = _extract_telegram_channel_handle(raw_url)
    if tg_handle:
        return _fetch_telegram_channel_direct(feed, tg_handle, limit)
    is_local_rsshub = _is_local_rsshub_url(raw_url)
    url = _normalize_rsshub_url(raw_url)
    is_gnews = "news.google.com" in url.lower()
    host = urlparse(url).netloc.lower()
    if is_local_rsshub and not bypass_gnews_sem:
        time.sleep(0.85)

    def _run_httpx():
        with httpx.Client(
            http2=is_local_rsshub,
            follow_redirects=True,
            timeout=14.0 if is_local_rsshub else 12.0,
            headers=BROWSER_HEADERS
            if is_local_rsshub
            else {
                "User-Agent": BROWSER_UA,
                "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
                "Accept-Language": "es-MX,es;q=0.9",
            },
        ) as client:
            if is_gnews and not bypass_gnews_sem:
                with _GNEWS_SEM:
                    time.sleep(0.35)
                    return client.get(url)
            if not is_local_rsshub and not bypass_gnews_sem and host:
                time.sleep(0.12)
            return client.get(url)

    def _try_once():
        last_err = ""
        try:
            r = _run_httpx()
            if r.status_code == 200:
                return _parse_feed_payload(feed, r.text, limit)
            last_err = f"HTTP {r.status_code}"
            should_fallback = not is_local_rsshub and (r.status_code in {403, 406, 429} or r.status_code >= 500)
        except Exception as exc:
            last_err = type(exc).__name__
            should_fallback = not is_local_rsshub and any(
                k in last_err for k in ("Timeout", "RemoteProtocolError", "ConnectError", "ReadError")
            )

        if should_fallback:
            try:
                if is_gnews:
                    time.sleep(0.5)
                fb = requests.get(
                    url,
                    timeout=20,
                    headers={
                        "User-Agent": "curl/8.7.1",
                        "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8",
                    },
                    allow_redirects=True,
                )
                if fb.status_code == 200:
                    return _parse_feed_payload(feed, fb.content or fb.text, limit)
                last_err = f"HTTP {fb.status_code}"
            except Exception as fb_exc:
                last_err = type(fb_exc).__name__

        return feed, [], "error", last_err

    if not is_local_rsshub and not bypass_gnews_sem and host:
        with _get_host_sem(host):
            return _try_once()
    return _try_once()


def _build_fb_gnews_fallback_url(feed: dict) -> str:
    """Build a scoped Google News RSS backup URL for rate-limited/503 Facebook RSSHub feeds."""
    from urllib.parse import quote

    raw_name = str(feed.get("name") or "").strip()
    clean = re.sub(r"^(?:Facebook|FB)\s*[—–\-:]\s*", "", raw_name, flags=re.IGNORECASE)
    clean = re.sub(r"\([^)]*\)", " ", clean)
    clean = re.sub(r"[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ\s]", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) < 3:
        return ""
    tokens = clean.split()[:6]
    phrase = " ".join(tokens)
    tags_low = {str(t).lower() for t in (feed.get("tags") or [])}
    low_p = phrase.lower()
    if "ciberneticas_mx" in tags_low:
        q = f'"{phrase}" when:14d'
    elif any(k in low_p for k in ("coahuila", "saltillo", "torreon", "torreón", "monclova", "piedras negras", "acuña", "acuna", "sabinas", "parras", "laguna", "ramos arizpe")):
        q = f'"{phrase}" when:14d'
    else:
        q = f'"{phrase}" Coahuila when:14d'
    return f"https://news.google.com/rss/search?q={quote(q)}&hl=es-419&gl=MX&ceid=MX:es-419"


def _fetch_fb_with_fallback(feed: dict, bypass_gnews_sem: bool = False):
    """Try local RSSHub Facebook feed; on HTTP 503/timeout fall back transparently to Google News RSS."""
    orig_feed, entries, f_status, f_err = _fetch_rss_entries(feed, bypass_gnews_sem=bypass_gnews_sem)
    if f_status == "ok" and entries:
        return orig_feed, entries, f_status, f_err
    if _is_local_rsshub_url(feed.get("url") or "") and f_status == "error":
        fb_url = _build_fb_gnews_fallback_url(feed)
        if fb_url:
            fb_feed = {**feed, "url": fb_url, "limit": min(int(feed.get("limit", 15)), 12)}
            _, fb_entries, fb_st, _ = _fetch_rss_entries(fb_feed, bypass_gnews_sem=bypass_gnews_sem)
            if fb_st == "ok" and fb_entries:
                return orig_feed, fb_entries, "error", f"{f_err} (GN respaldo: {len(fb_entries)})"
    return orig_feed, entries, f_status, f_err


def probe_single_rss_feed(feed: dict) -> dict:
    """Test a single RSS/RSSHub feed on demand and return live health telemetry."""
    _, entries, status, err = _fetch_rss_entries(feed, bypass_gnews_sem=True)
    return {
        "source_name": feed.get("name", ""),
        "url": feed.get("url", ""),
        "status": status,
        "items_count": len(entries),
        "error": err,
    }


def _build_rss_items(feed, entries, store):
    out = []
    for e in entries:
        link = (e.get("link") or "").strip()
        raw_title = (e.get("title") or "").strip()
        if not link.lower().startswith(("http://", "https://")) or not raw_title:
            continue
        title, publisher = _clean_title_and_publisher(raw_title, feed.get("name", "rss"))
        raw_summary = e.get("summary", "") or ""
        clean_summary = clean_seo_noise(re.sub(r"<[^>]+>", " ", raw_summary))
        if publisher and clean_summary.endswith(publisher):
            clean_summary = clean_summary[: -len(publisher)].strip()
        title = repair_patrol_headline(title, clean_summary)
        if clean_summary.lower() == title.lower():
            clean_summary = ""
        pub_raw = e.get("published", "")
        uid = stable_rss_uid(store, feed["url"], link, title, clean_summary, pub_raw)
        if store.seen(uid):
            continue
        out.append(
            Item(
                uid=uid,
                source=feed.get("name", "rss"),
                title=title,
                url=link,
                summary=clean_summary[:600],
                published=pub_raw,
                tags=feed.get("tags", []),
                image=_extract_rss_image(e),
                publisher=publisher,
            )
        )
    return out


def _from_kev(store, days=30):
    out = []
    try:
        data = requests.get(KEV_URL, headers={"User-Agent": UA}, timeout=30).json()
    except Exception:
        return out
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    for v in data.get("vulnerabilities", []):
        if v.get("dateAdded", "") < cutoff:
            continue
        cve = v["cveID"]
        uid = store.uid("kev", cve)
        if store.seen(uid):
            continue
        out.append(
            Item(
                uid=uid,
                source="CISA KEV",
                title=f"{cve}: {v['vulnerabilityName']}",
                url=f"https://nvd.nist.gov/vuln/detail/{cve}",
                cve=cve,
                summary=v.get("shortDescription", "")[:600],
                ransomware=v.get("knownRansomwareCampaignUse") == "Known",
                tags=[v.get("vendorProject", ""), v.get("product", "")],
            )
        )
    return out


def _from_nvd(store, hours=6, min_cvss=7.0, api_key=None):
    out = []
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    fmt = "%Y-%m-%dT%H:%M:%S.000"
    params = {
        "pubStartDate": start.strftime(fmt),
        "pubEndDate": end.strftime(fmt),
        "resultsPerPage": 100,
    }
    headers = {"User-Agent": UA}
    if api_key:
        headers["apiKey"] = api_key
    try:
        r = requests.get(NVD_URL, params=params, headers=headers, timeout=60)
        if r.status_code != 200:
            return out
        data = r.json()
    except Exception:
        return out

    for v in data.get("vulnerabilities", []):
        cve_obj = v.get("cve", {})
        cve = cve_obj.get("id", "")
        if not cve:
            continue
        metrics = cve_obj.get("metrics", {})
        score = 0.0
        for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            if key in metrics and metrics[key]:
                score = metrics[key][0]["cvssData"]["baseScore"]
                break
        if score < min_cvss:
            continue
        uid = store.uid("nvd", cve)
        if store.seen(uid):
            continue
        desc = next(
            (d["value"] for d in cve_obj.get("descriptions", []) if d.get("lang") == "en"),
            "",
        )
        out.append(
            Item(
                uid=uid,
                source="NVD",
                title=f"{cve} (CVSS {score})",
                url=f"https://nvd.nist.gov/vuln/detail/{cve}",
                cve=cve,
                summary=desc[:600],
                cvss=score,
                published=cve_obj.get("published", ""),
            )
        )
    return out


def _from_facebook_pages(cfg, store):
    """Collect posts from configured Facebook Pages using the Meta Graph API."""
    out = []
    for page in cfg.get("sources", {}).get("facebook_pages", []):
        if not page.get("enabled", True):
            continue
        page_id = (
            page.get("page_id")
            or os.environ.get(page.get("env_page_id", ""), "")
        ).strip()
        token = (
            page.get("access_token")
            or os.environ.get(page.get("env_token", ""), "")
        ).strip()
        if not page_id or not token:
            continue
        try:
            r = requests.get(
                f"https://graph.facebook.com/v21.0/{page_id}/posts",
                params={
                    "fields": "id,message,created_time,permalink_url,full_picture",
                    "limit": int(page.get("limit", 20)),
                    "access_token": token,
                },
                timeout=15,
            )
            if r.status_code != 200:
                continue
            posts = r.json().get("data", [])
        except Exception:
            continue

        page_name = page.get("name", "Facebook")
        tags = page.get("tags", ["Facebook", "coahuila_native"])
        for p in posts:
            msg = clean_seo_noise(p.get("message") or "")
            if not msg:
                continue
            lines = [strip_emojis(ln) for ln in (p.get("message") or "").splitlines() if strip_emojis(ln)]
            title = repair_patrol_headline(lines[0] if lines else msg, msg)
            post_id = p.get("id", "")
            link = p.get("permalink_url") or f"https://www.facebook.com/{post_id}"
            uid = store.uid("fb_page", page_id, post_id or link)
            if store.seen(uid):
                continue
            out.append(
                Item(
                    uid=uid,
                    source=page_name,
                    title=title,
                    url=link,
                    summary=msg[:600],
                    published=p.get("created_time", ""),
                    tags=tags,
                    image=p.get("full_picture") or "",
                    publisher=page_name,
                )
            )
    return out


_4CHAN_OSINT_KEYWORDS = (
    "coahuila",
    "saltillo",
    "torreon",
    "monclova",
    "piedras negras",
    "mexico",
    "cartel",
    "ransomware",
    "data breach",
    "database leak",
    "breachforums",
    "zero-day",
    "0day",
    "cve-",
    "phishing",
    "infostealer",
    "lockbit",
    "exploit",
    "malware",
    "botnet",
    "ddos",
    "hacked",
    "filtracion",
    "cyberattack",
)


def _from_4chan_osint(cfg, store):
    """Collect security/OSINT threads matching target keywords from read-only 4chan catalog API."""
    chan_cfg = cfg.get("sources", {}).get("osint_4chan", {})
    if not chan_cfg.get("enabled"):
        return []
    boards = [str(b).strip().lower() for b in (chan_cfg.get("boards") or ["g", "news"]) if str(b).strip()]
    limit_per_board = int(chan_cfg.get("limit_per_board", 8))
    out = []
    for board in boards:
        try:
            r = requests.get(
                f"https://a.4cdn.org/{board}/catalog.json",
                headers={"User-Agent": UA},
                timeout=10,
            )
            if r.status_code != 200:
                continue
            pages = r.json()
        except Exception:
            continue
        added = 0
        for page in pages[:5]:
            for t in page.get("threads", []):
                no = t.get("no")
                if not no:
                    continue
                sub = clean_seo_noise(re.sub(r"<[^>]+>", " ", html.unescape(t.get("sub") or "")))
                com = clean_seo_noise(re.sub(r"<[^>]+>", " ", html.unescape(t.get("com") or "")))
                combined = f"{sub} {com}".strip()
                if not combined:
                    continue
                low = combined.lower()
                if not any(kw in low for kw in _4CHAN_OSINT_KEYWORDS):
                    continue
                uid = store.uid("4chan", board, str(no))
                if store.seen(uid):
                    continue
                title = (sub or com.split(".")[0] or f"Hilo OSINT /{board}/")[:145].strip()
                ts_val = t.get("time")
                pub_iso = (
                    datetime.fromtimestamp(int(ts_val), tz=timezone.utc).isoformat()
                    if ts_val
                    else ""
                )
                out.append(
                    Item(
                        uid=uid,
                        source=f"4chan — /{board}/ OSINT",
                        title=title,
                        url=f"https://boards.4chan.org/{board}/thread/{no}",
                        summary=com[:500],
                        published=pub_iso,
                        tags=["Reddit", "OSINT", "Foros", "4chan", "Ciberseguridad", "cyber_intel"],
                        image="sipac://card",
                        publisher=f"4chan /{board}/",
                    )
                )
                added += 1
                if added >= limit_per_board:
                    break
            if added >= limit_per_board:
                break
    return out


def _norm_ascii(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _from_reddit_arctic(cfg, store):
    """Collect real-time Reddit submissions via Arctic Shift API for Coahuila & Security subreddits."""
    rd_cfg = cfg.get("sources", {}).get("reddit_arctic", {})
    if not rd_cfg.get("enabled"):
        return []
    sub_cfgs = rd_cfg.get("subreddits") or []
    default_days = max(1, int(rd_cfg.get("lookback_days", 4)))
    out = []
    for entry in sub_cfgs:
        sub = str(entry.get("subreddit") or "").strip()
        if not sub:
            continue
        limit = int(entry.get("limit", 15))
        src_name = entry.get("name") or f"Reddit — r/{sub} (En Vivo)"
        tags = list(entry.get("tags") or ["Reddit", "OSINT"])
        raw_kws = [ _norm_ascii(k) for k in (entry.get("filter_keywords") or []) if str(k).strip() ]

        posts = []
        for idx_try, (days_win, lim_win) in enumerate(((default_days, limit), (2, min(limit, 12)))):
            try:
                r = requests.get(
                    "https://arctic-shift.photon-reddit.com/api/posts/search",
                    params={
                        "subreddit": sub,
                        "limit": lim_win,
                        "after": f"{days_win}d",
                        "sort": "desc",
                    },
                    headers={"User-Agent": UA},
                    timeout=10,
                )
                if r.status_code == 200:
                    posts = r.json().get("data") or []
                    break
                if r.status_code == 422 and idx_try == 0:
                    time.sleep(0.7)
                    continue
                break
            except Exception:
                if idx_try == 0:
                    time.sleep(0.5)
                    continue
                break

        for p in posts:
            post_id = str(p.get("id") or "").strip()
            raw_title = (p.get("title") or "").strip()
            if not post_id or not raw_title or raw_title in ("[removed]", "[deleted]"):
                continue
            raw_body = (p.get("selftext") or "").strip()
            if raw_body in ("[removed]", "[deleted]"):
                raw_body = ""
            clean_title = clean_seo_noise(raw_title)[:150].strip()
            clean_body = clean_seo_noise(re.sub(r"https?://\S+", " ", raw_body))[:520].strip()
            if raw_kws:
                haystack = _norm_ascii(f"{clean_title} {clean_body}")
                if not any(kw in haystack for kw in raw_kws):
                    continue
            uid = store.uid("reddit_as", sub.lower(), post_id)
            if store.seen(uid):
                continue
            permalink = str(p.get("permalink") or "").strip()
            if permalink.startswith("/"):
                link = f"https://www.reddit.com{permalink}"
            else:
                link = str(p.get("url") or f"https://www.reddit.com/r/{sub}/comments/{post_id}/")
            raw_url = str(p.get("url") or "").strip()
            thumb = str(p.get("thumbnail") or "").strip()
            img_url = ""
            if raw_url.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp")) and _is_valid_image(raw_url):
                img_url = raw_url
            elif thumb.startswith("https://") and _is_valid_image(thumb):
                img_url = thumb
            ts_val = p.get("created_utc")
            pub_iso = (
                datetime.fromtimestamp(int(ts_val), tz=timezone.utc).isoformat()
                if ts_val
                else ""
            )
            out.append(
                Item(
                    uid=uid,
                    source=src_name,
                    title=clean_title,
                    url=link,
                    summary=clean_body,
                    published=pub_iso,
                    tags=tags,
                    image=img_url,
                    publisher=f"Reddit r/{sub}",
                )
            )
        time.sleep(0.55)
    return out


def _direct_feed_priority(feed: dict) -> int:
    tags = set(feed.get("tags") or [])
    if tags & {"X", "Twitter", "Instagram", "IG", "TikTok", "Telegram", "YouTube", "YT", "Reddit", "OSINT"}:
        return 0
    if "Ciberseguridad" in tags or "cyber_intel" in tags:
        return 1
    return 2


def collect(cfg, store, manual: bool = True, on_batch=None, on_health=None, health_map=None):
    """Collect unseen candidate items concurrently: Phase 1 Facebook-first, Phase 2 X/Cyber/Web."""
    global _AUTO_SHARD_IDX
    items = []
    rss_feeds = [f for f in cfg["sources"].get("rss", []) if f.get("enabled", True)]
    if rss_feeds:
        rsshub_feeds = [
            f
            for f in rss_feeds
            if _is_local_rsshub_url(f.get("url") or "")
            and not _extract_telegram_channel_handle(f.get("url") or "")
        ]
        direct_feeds = sorted(
            [f for f in rss_feeds if f not in rsshub_feeds],
            key=_direct_feed_priority,
        )

        # Phase 1: Facebook first (sharded rotation + smart cooldown backoff + GN fallback for 503 feeds)
        if rsshub_feeds:
            fb_fallback_only = []
            if not manual and len(rsshub_feeds) > 10:
                num_shards = max(2, (len(rsshub_feeds) + 9) // 10)
                with _AUTO_SHARD_LOCK:
                    shard = _AUTO_SHARD_IDX % num_shards
                    cycle_num = _AUTO_SHARD_IDX
                    _AUTO_SHARD_IDX += 1
                shard_slice = rsshub_feeds[shard::num_shards]
                if health_map:
                    selected_rsshub = []
                    for f in shard_slice:
                        hrec = health_map.get(f.get("name", "")) or {}
                        consec = int(hrec.get("consecutive_errors") or 0)
                        if consec >= 10:
                            # Auto-pause chronically failing RSSHub routes (retry every 10 cycles) and use GN backup
                            if (cycle_num + hash(f.get("name", ""))) % 10 != 0:
                                fb_fallback_only.append(f)
                                continue
                        elif consec >= 5:
                            # Retry flaky RSSHub routes every 4 cycles; otherwise use GN backup
                            if (cycle_num + hash(f.get("name", ""))) % 4 != 0:
                                fb_fallback_only.append(f)
                                continue
                        selected_rsshub.append(f)
                else:
                    selected_rsshub = shard_slice
            else:
                selected_rsshub = rsshub_feeds
            fb_batch = []
            fb_health = []
            completed_fb = 0
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(_fetch_fb_with_fallback, f) for f in selected_rsshub]
                for fut in as_completed(futures):
                    try:
                        feed, entries, f_status, f_err = fut.result()
                    except Exception:
                        continue
                    fb_health.append({
                        "source_name": feed.get("name", ""),
                        "url": feed.get("url", ""),
                        "tags": feed.get("tags", []),
                        "status": f_status,
                        "items_count": len(entries),
                        "error": f_err,
                    })
                    built = _build_rss_items(feed, entries, store)
                    items.extend(built)
                    fb_batch.extend(built)
                    completed_fb += 1
                    if on_batch and fb_batch and completed_fb % 4 == 0:
                        on_batch(fb_batch, "facebook")
                        fb_batch = []
            # Feed paused RSSHub routes transparently through Google News (capped at 4/cycle)
            for pf in fb_fallback_only[:4]:
                fb_url = _build_fb_gnews_fallback_url(pf)
                if not fb_url:
                    continue
                try:
                    _, fb_entries, fb_st, _ = _fetch_rss_entries({**pf, "url": fb_url, "limit": 10})
                    if fb_st == "ok" and fb_entries:
                        built_fb = _build_rss_items(pf, fb_entries, store)
                        items.extend(built_fb)
                        fb_batch.extend(built_fb)
                except Exception:
                    continue
            if on_batch and fb_batch:
                on_batch(fb_batch, "facebook")
            if on_health and fb_health:
                try:
                    on_health(fb_health)
                except Exception:
                    pass

        fb_pages_items = _from_facebook_pages(cfg, store)
        if fb_pages_items:
            items.extend(fb_pages_items)
            if on_batch:
                on_batch(fb_pages_items, "facebook")

        # Phase 2: X / Twitter, Cybersecurity, and Direct Web RSS
        if direct_feeds:
            web_batch = []
            web_health = []
            completed_web = 0
            with ThreadPoolExecutor(max_workers=16) as pool:
                futures = [pool.submit(_fetch_rss_entries, f) for f in direct_feeds]
                for fut in as_completed(futures):
                    try:
                        feed, entries, f_status, f_err = fut.result()
                    except Exception:
                        continue
                    web_health.append({
                        "source_name": feed.get("name", ""),
                        "url": feed.get("url", ""),
                        "tags": feed.get("tags", []),
                        "status": f_status,
                        "items_count": len(entries),
                        "error": f_err,
                    })
                    built = _build_rss_items(feed, entries, store)
                    items.extend(built)
                    web_batch.extend(built)
                    completed_web += 1
                    if on_batch and web_batch and completed_web % 10 == 0:
                        on_batch(web_batch, "x_cyber_web")
                        web_batch = []
            if on_batch and web_batch:
                on_batch(web_batch, "x_cyber_web")
            if on_health and web_health:
                try:
                    on_health(web_health)
                except Exception:
                    pass
    else:
        fb_pages_items = _from_facebook_pages(cfg, store)
        if fb_pages_items:
            items.extend(fb_pages_items)
            if on_batch:
                on_batch(fb_pages_items, "facebook")

    extra_items = []
    if cfg["sources"].get("reddit_arctic", {}).get("enabled"):
        extra_items += _from_reddit_arctic(cfg, store)
    if cfg["sources"].get("osint_4chan", {}).get("enabled"):
        extra_items += _from_4chan_osint(cfg, store)
    if cfg["sources"].get("kev", {}).get("enabled"):
        extra_items += _from_kev(store, cfg["sources"]["kev"].get("lookback_days", 30))
    if cfg["sources"].get("nvd", {}).get("enabled"):
        n = cfg["sources"]["nvd"]
        api_key = n.get("api_key") or os.environ.get("NVD_API_KEY") or None
        extra_items += _from_nvd(
            store,
            n.get("lookback_hours", 6),
            n.get("min_cvss", 7.0),
            api_key,
        )
        if not api_key:
            time.sleep(6)  # respeta el límite de NVD sin key
    if extra_items:
        items.extend(extra_items)
        if on_batch:
            on_batch(extra_items, "x_cyber_web")
    return items
