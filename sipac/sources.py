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
_TRACKING_PARAMS = frozenset({"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "mibextid"})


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
        url = html.unescape((media.get("url") or "").strip())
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
            timeout=7.0,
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


def enrich_items(items: list[Item], max_workers: int = 8) -> list[Item]:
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


def _fetch_rss_entries(feed):
    url = (feed.get("url") or "").replace("://localhost:1200/", "://127.0.0.1:1200/")
    limit = int(feed.get("limit", 25))
    is_local_rsshub = "://127.0.0.1:1200/" in url
    if is_local_rsshub:
        time.sleep(0.25)
    try:
        with httpx.Client(
            http2=is_local_rsshub,
            follow_redirects=True,
            timeout=22.0 if is_local_rsshub else 12.0,
            headers=BROWSER_HEADERS if is_local_rsshub else {"User-Agent": "Mozilla/5.0"},
        ) as client:
            r = client.get(url)
            if r.status_code == 200 and r.text:
                p = feedparser.parse(r.text)
                if p.entries:
                    return feed, p.entries[:limit]
    except Exception:
        pass
    return feed, []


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


def collect(cfg, store, manual: bool = True):
    """Collect unseen candidate items concurrently from RSS, Facebook Pages, KEV, and NVD."""
    global _AUTO_SHARD_IDX
    items = []
    rss_feeds = [f for f in cfg["sources"].get("rss", []) if f.get("enabled", True)]
    if rss_feeds:
        rsshub_feeds = [
            f
            for f in rss_feeds
            if "://127.0.0.1:1200/" in (f.get("url") or "")
            or "://localhost:1200/" in (f.get("url") or "")
        ]
        direct_feeds = [f for f in rss_feeds if f not in rsshub_feeds]

        if rsshub_feeds:
            if not manual and len(rsshub_feeds) > 20:
                num_shards = max(2, (len(rsshub_feeds) + 17) // 18)
                with _AUTO_SHARD_LOCK:
                    shard = _AUTO_SHARD_IDX % num_shards
                    _AUTO_SHARD_IDX += 1
                selected_rsshub = rsshub_feeds[shard::num_shards]
            else:
                selected_rsshub = rsshub_feeds
            with ThreadPoolExecutor(max_workers=2) as pool:
                for feed, entries in pool.map(_fetch_rss_entries, selected_rsshub):
                    items += _build_rss_items(feed, entries, store)

        if direct_feeds:
            with ThreadPoolExecutor(max_workers=6) as pool:
                for feed, entries in pool.map(_fetch_rss_entries, direct_feeds):
                    items += _build_rss_items(feed, entries, store)
    items += _from_facebook_pages(cfg, store)
    if cfg["sources"].get("kev", {}).get("enabled"):
        items += _from_kev(store, cfg["sources"]["kev"].get("lookback_days", 30))
    if cfg["sources"].get("nvd", {}).get("enabled"):
        n = cfg["sources"]["nvd"]
        api_key = n.get("api_key") or os.environ.get("NVD_API_KEY") or None
        items += _from_nvd(
            store,
            n.get("lookback_hours", 6),
            n.get("min_cvss", 7.0),
            api_key,
        )
        if not api_key:
            time.sleep(6)  # respeta el límite de NVD sin key
    return items
