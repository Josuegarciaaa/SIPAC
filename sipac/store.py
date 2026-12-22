import hashlib
import html
import json
import os
import sqlite3
import threading
import time
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional
from urllib.parse import urlparse

from sources import clean_seo_noise, compute_content_fp, repair_patrol_headline


def classify_media_channel(source: str, tags=None, url: str = "") -> str:
    """Classify an item or feed into one of: 'facebook', 'instagram', 'x', 'tiktok', 'telegram', 'youtube', 'reddit', or 'web'."""
    if isinstance(tags, str):
        try:
            parsed_tags = json.loads(tags or "[]")
        except Exception:
            parsed_tags = []
    else:
        parsed_tags = tags or []
    tag_set = {str(t).strip().lower() for t in parsed_tags if t}
    src_low = (source or "").strip().lower()
    host = ""
    try:
        parsed_host = urlparse(url or "").hostname
        if parsed_host:
            host = parsed_host.lower()
            if host.startswith("www."):
                host = host[4:]
    except Exception:
        host = ""

    if (
        "tiktok" in tag_set
        or src_low.startswith("tiktok")
        or host in ("tiktok.com", "m.tiktok.com", "vm.tiktok.com")
        or host.endswith(".tiktok.com")
    ):
        return "tiktok"
    if (
        "instagram" in tag_set
        or "ig" in tag_set
        or src_low.startswith(("instagram", "ig —", "ig /"))
        or host in ("instagram.com", "instagr.am", "m.instagram.com")
        or host.endswith(".instagram.com")
    ):
        return "instagram"
    if (
        "telegram" in tag_set
        or "tg" in tag_set
        or src_low.startswith(("telegram", "tg —", "tg /"))
        or host in ("t.me", "telegram.me", "telegram.dog")
    ):
        return "telegram"
    if (
        "youtube" in tag_set
        or "yt" in tag_set
        or src_low.startswith(("youtube", "yt —", "yt /"))
        or host in ("youtube.com", "m.youtube.com", "youtu.be")
        or host.endswith(".youtube.com")
    ):
        return "youtube"
    if (
        "x" in tag_set
        or "twitter" in tag_set
        or src_low.startswith(("x /", "x —", "twitter"))
        or host in ("x.com", "twitter.com", "mobile.twitter.com", "bsky.app")
        or host.endswith((".x.com", ".twitter.com", ".bsky.app"))
    ):
        return "x"
    if (
        "facebook" in tag_set
        or src_low.startswith("facebook")
        or host in ("facebook.com", "m.facebook.com", "mbasic.facebook.com", "fb.com", "fb.watch")
        or host.endswith(".facebook.com")
    ):
        return "facebook"
    if (
        "reddit" in tag_set
        or "foros" in tag_set
        or "4chan" in tag_set
        or ("osint" in tag_set and "webrss" not in tag_set and not src_low.startswith("web rss"))
        or src_low.startswith(("reddit", "osint", "4chan", "foros"))
        or host in ("reddit.com", "old.reddit.com", "boards.4chan.org", "a.4cdn.org", "news.ycombinator.com")
        or host.endswith(".reddit.com")
    ):
        return "reddit"
    return "web"


def _clean_html_text(val: str) -> str:
    if not val:
        return ""
    s = html.unescape(str(val)).replace("\xa0", " ").strip()
    return s


def _sql_norm(text) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _build_search_blob(
    title="",
    summary="",
    source="",
    ai_reason="",
    tags="",
    matched="",
    publisher="",
    place="",
    scope="",
    criteria="",
) -> str:
    parts = [title, summary, source, ai_reason, tags, matched, publisher, place, scope, criteria]
    joined = " ".join(str(p) for p in parts if p)
    return _sql_norm(joined)


def parse_published_iso(raw: str) -> str:
    """Normalize RFC 2822 or ISO 8601 timestamps into sortable UTC ISO-8601."""
    s = (raw or "").strip()
    if not s:
        return ""
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return ""


_SCHEMA_INIT_LOCK = threading.Lock()
_SCHEMA_INIT_DONE: set[str] = set()
_DB_WRITE_LOCK = threading.RLock()
_SHARED_WRITERS_LOCK = threading.Lock()
_SHARED_WRITERS: dict[str, "Store"] = {}
_INTEL_CACHE_LOCK = threading.Lock()
_AFFINITY_CACHE: dict[str, tuple[float, dict]] = {}
_PATTERNS_72H_CACHE: dict[str, tuple[float, dict]] = {}


def invalidate_learning_caches(path: str | None = None):
    """Invalidate cached adaptive affinity profile and 72h recurring patterns."""
    with _INTEL_CACHE_LOCK:
        if path:
            key = os.path.abspath(str(path))
            _AFFINITY_CACHE.pop(key, None)
            _PATTERNS_72H_CACHE.pop(key, None)
        else:
            _AFFINITY_CACHE.clear()
            _PATTERNS_72H_CACHE.clear()


class Store:
    """SQLite persistence layer for deduplication, state, and collected patrol items."""

    @classmethod
    def get_shared_writer(cls, path="state.db") -> "Store":
        """Return a singleton shared writer Store per database file to serialize writes and eliminate locks."""
        key = os.path.abspath(str(path))
        with _SHARED_WRITERS_LOCK:
            inst = _SHARED_WRITERS.get(key)
            if inst is None:
                inst = cls(path=key, shared_writer=True)
                _SHARED_WRITERS[key] = inst
            return inst

    def __init__(self, path="state.db", shared_writer: bool = False):
        self._path = str(path)
        self._shared_writer = bool(shared_writer)
        self.c = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        try:
            self.c.execute("PRAGMA busy_timeout=30000;")
            self.c.execute("PRAGMA synchronous=NORMAL;")
            self.c.execute("PRAGMA cache_size=-32000;")
            self.c.execute("PRAGMA temp_store=MEMORY;")
            self.c.execute("PRAGMA mmap_size=134217728;")
            self.c.execute("PRAGMA wal_autocheckpoint=1000;")
        except sqlite3.OperationalError:
            pass
        self.c.create_function("norm_fold", 1, _sql_norm)
        norm_path = os.path.abspath(str(path))
        with _SCHEMA_INIT_LOCK:
            already_init = norm_path in _SCHEMA_INIT_DONE
        if already_init:
            return
        with _DB_WRITE_LOCK:
            with _SCHEMA_INIT_LOCK:
                if norm_path in _SCHEMA_INIT_DONE:
                    return
            try:
                self.c.execute("PRAGMA journal_mode=WAL;")
            except sqlite3.OperationalError:
                pass
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS seen(
            uid TEXT PRIMARY KEY, first_seen TEXT, source TEXT)"""
        )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)"""
        )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS items(
            uid TEXT PRIMARY KEY,
            source TEXT,
            title TEXT,
            url TEXT,
            summary TEXT,
            published TEXT,
            cvss REAL,
            cve TEXT,
            ransomware INTEGER,
            tags TEXT,
            score INTEGER,
            channels TEXT,
            status TEXT,
            created_at TEXT,
            image TEXT DEFAULT '',
            publisher TEXT DEFAULT '',
            axis TEXT DEFAULT '',
            place TEXT DEFAULT '',
            matched TEXT DEFAULT '[]',
            published_at TEXT DEFAULT '',
            ai_reason TEXT DEFAULT '',
            wa_brief TEXT DEFAULT '',
            scope TEXT DEFAULT '',
            criteria TEXT DEFAULT '[]',
            content_fp TEXT DEFAULT '',
            breakdown TEXT DEFAULT '{}',
            ai_evaluated INTEGER DEFAULT 0,
            ai_raw_score INTEGER DEFAULT NULL,
            det_score INTEGER DEFAULT NULL,
            media TEXT DEFAULT '',
            search_blob TEXT DEFAULT '',
            operator_note TEXT DEFAULT '',
            pinned INTEGER DEFAULT 0,
            handled_by TEXT DEFAULT '')"""
        )
        for col_def in (
            "image TEXT DEFAULT ''",
            "publisher TEXT DEFAULT ''",
            "axis TEXT DEFAULT ''",
            "place TEXT DEFAULT ''",
            "matched TEXT DEFAULT '[]'",
            "published_at TEXT DEFAULT ''",
            "ai_reason TEXT DEFAULT ''",
            "wa_brief TEXT DEFAULT ''",
            "scope TEXT DEFAULT ''",
            "criteria TEXT DEFAULT '[]'",
            "content_fp TEXT DEFAULT ''",
            "breakdown TEXT DEFAULT '{}'",
            "ai_evaluated INTEGER DEFAULT 0",
            "ai_raw_score INTEGER DEFAULT NULL",
            "det_score INTEGER DEFAULT NULL",
            "media TEXT DEFAULT ''",
            "search_blob TEXT DEFAULT ''",
            "operator_note TEXT DEFAULT ''",
            "pinned INTEGER DEFAULT 0",
            "handled_by TEXT DEFAULT ''",
        ):
            try:
                self.c.execute(f"ALTER TABLE items ADD COLUMN {col_def}")
            except sqlite3.OperationalError:
                pass
        self.c.execute("UPDATE items SET ai_raw_score=score WHERE ai_evaluated=1 AND ai_raw_score IS NULL")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_source_fp ON items(source, content_fp)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_pub_score ON items(published_at DESC, score DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_axis_place ON items(axis, place)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_status ON items(status)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_score ON items(score DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_media_axis ON items(media, axis)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_cat_pub ON items(axis, media, published_at DESC, score DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_place_pub ON items(place, published_at DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_score_status_pub ON items(score DESC, status, published_at DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_source_pub ON items(source, published_at DESC)")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_pinned ON items(pinned)")
        missing_media = self.c.execute(
            "SELECT uid, source, tags, url FROM items WHERE media = '' OR media IS NULL"
        ).fetchall()
        if missing_media:
            with _DB_WRITE_LOCK:
                self.c.executemany(
                    "UPDATE items SET media=? WHERE uid=?",
                    [
                        (classify_media_channel(r["source"], r["tags"], r["url"]), r["uid"])
                        for r in missing_media
                    ],
                )
        missing_blob = self.c.execute(
            "SELECT uid, title, summary, source, ai_reason, tags, matched, publisher, place, scope, criteria "
            "FROM items WHERE search_blob = '' OR search_blob IS NULL"
        ).fetchall()
        if missing_blob:
            with _DB_WRITE_LOCK:
                self.c.executemany(
                    "UPDATE items SET search_blob=? WHERE uid=?",
                    [
                        (
                            _build_search_blob(
                                r["title"],
                                r["summary"],
                                r["source"],
                                r["ai_reason"],
                                r["tags"],
                                r["matched"],
                                r["publisher"],
                                r["place"],
                                r["scope"],
                                r["criteria"],
                            ),
                            r["uid"],
                        )
                        for r in missing_blob
                    ],
                )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS security_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            ip TEXT,
            method TEXT,
            path TEXT,
            code INTEGER,
            reason TEXT)"""
        )
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_sec_events_ts ON security_events(ts)")
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS suggested_sources(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            normalized_url TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            platform TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'pagina',
            category TEXT NOT NULL DEFAULT 'poblacional',
            municipality TEXT DEFAULT '',
            submitted_by TEXT DEFAULT '',
            submitted_ip TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            rss_url TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendiente',
            created_at TEXT NOT NULL,
            reviewed_at TEXT DEFAULT '')"""
        )
        self.c.execute(
            "CREATE INDEX IF NOT EXISTS idx_suggested_status ON suggested_sources(status, created_at DESC)"
        )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS watch_terms(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            term TEXT NOT NULL,
            normalized_term TEXT NOT NULL UNIQUE,
            notes TEXT DEFAULT '',
            created_by TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL)"""
        )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS source_health(
            source_name TEXT PRIMARY KEY,
            url TEXT DEFAULT '',
            channel TEXT DEFAULT 'web',
            last_checked_at TEXT DEFAULT '',
            last_ok_at TEXT DEFAULT '',
            last_status TEXT DEFAULT 'unknown',
            last_error TEXT DEFAULT '',
            consecutive_errors INTEGER DEFAULT 0,
            last_items_count INTEGER DEFAULT 0,
            total_checks INTEGER DEFAULT 0,
            total_ok INTEGER DEFAULT 0)"""
        )
        self.c.execute(
            """CREATE TABLE IF NOT EXISTS audit_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            uid TEXT DEFAULT '',
            operator TEXT DEFAULT '',
            action TEXT NOT NULL,
            detail TEXT DEFAULT '')"""
        )
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC)")
        self.c.commit()
        with _SCHEMA_INIT_LOCK:
            _SCHEMA_INIT_DONE.add(norm_path)

    def close(self):
        """Close the connection unless this instance is a process-wide shared writer."""
        if not getattr(self, "_shared_writer", False):
            try:
                self.c.close()
            except Exception:
                pass

    def _run_write(self, fn):
        """Serialize SQLite write transaction under _DB_WRITE_LOCK with busy/locked retry backoff."""
        delays = (0.06, 0.14, 0.28, 0.55, 1.0)
        with _DB_WRITE_LOCK:
            for attempt in range(len(delays) + 1):
                try:
                    res = fn()
                    self.c.commit()
                    return res
                except sqlite3.OperationalError as exc:
                    msg = str(exc).lower()
                    try:
                        self.c.rollback()
                    except Exception:
                        pass
                    if ("locked" in msg or "busy" in msg) and attempt < len(delays):
                        time.sleep(delays[attempt])
                        continue
                    raise

    @staticmethod
    def uid(*parts) -> str:
        return hashlib.sha256("|".join(parts).encode()).hexdigest()

    def seen(self, uid) -> bool:
        return (
            self.c.execute("SELECT 1 FROM seen WHERE uid=?", (uid,)).fetchone()
            is not None
        )

    def mark(self, uid, source):
        def _op():
            self.c.execute(
                "INSERT OR IGNORE INTO seen VALUES(?,?,?)",
                (uid, datetime.now(timezone.utc).isoformat(), source),
            )
        self._run_write(_op)

    def get_meta(self, k, default=None):
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def set_meta(self, k, v):
        self._run_write(lambda: self.c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v)))

    _ITEM_UPSERT_SQL = """INSERT INTO items(
        uid, source, title, url, summary, published,
        cvss, cve, ransomware, tags, score, channels, status, created_at,
        image, publisher, axis, place, matched, published_at,
        ai_reason, wa_brief, scope, criteria, content_fp, breakdown, ai_evaluated, media, search_blob
    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(uid) DO UPDATE SET
        title=excluded.title,
        url=excluded.url,
        summary=excluded.summary,
        published=excluded.published,
        published_at=excluded.published_at,
        publisher=excluded.publisher,
        matched=excluded.matched,
        content_fp=excluded.content_fp,
        media=excluded.media,
        search_blob=excluded.search_blob,
        score=CASE
            WHEN items.score >= 85 AND excluded.score >= 45 THEN MAX(items.score, excluded.score)
            WHEN items.ai_evaluated=1 THEN items.score
            ELSE excluded.score
        END,
        axis=CASE
            WHEN items.ai_evaluated=1 THEN items.axis
            ELSE excluded.axis
        END,
        place=CASE
            WHEN items.ai_evaluated=1 THEN items.place
            ELSE excluded.place
        END,
        scope=CASE
            WHEN items.ai_evaluated=1 THEN items.scope
            ELSE excluded.scope
        END,
        criteria=CASE
            WHEN items.ai_evaluated=1 THEN items.criteria
            ELSE excluded.criteria
        END,
        breakdown=CASE
            WHEN items.ai_evaluated=1 THEN items.breakdown
            ELSE excluded.breakdown
        END,
        ai_reason=CASE
            WHEN items.ai_evaluated=1 THEN items.ai_reason
            ELSE excluded.ai_reason
        END,
        wa_brief=CASE
            WHEN items.ai_evaluated=1 THEN items.wa_brief
            ELSE excluded.wa_brief
        END,
        image=CASE
            WHEN excluded.image != '' THEN excluded.image
            ELSE items.image
        END,
        channels=CASE
            WHEN excluded.status='published' THEN excluded.channels
            ELSE items.channels
        END,
        status=CASE
            WHEN items.status IN ('published', 'dispatched', 'reviewed') THEN items.status
            ELSE excluded.status
        END"""

    def _prepare_item_params(self, item, channels=None, status="published", now=None) -> tuple:
        item.title = _clean_html_text(item.title)
        item.summary = _clean_html_text(item.summary)
        now_val = now or datetime.now(timezone.utc).isoformat()
        pub_iso = parse_published_iso(item.published) or now_val
        tags_json = json.dumps([t for t in (item.tags or []) if t], ensure_ascii=False)
        channels_json = json.dumps(channels or [], ensure_ascii=False)
        matched_json = json.dumps([m for m in (getattr(item, "matched", None) or []) if m], ensure_ascii=False)
        criteria_json = json.dumps([c for c in (getattr(item, "criteria", None) or []) if c], ensure_ascii=False)
        scope_val = getattr(item, "scope", "") or ""
        fp = compute_content_fp(item.title, item.summary)
        breakdown_json = json.dumps(getattr(item, "breakdown", None) or {}, ensure_ascii=False)
        media_val = classify_media_channel(
            item.source,
            getattr(item, "tags", None),
            getattr(item, "url", ""),
        )
        search_blob_val = _build_search_blob(
            item.title,
            item.summary,
            item.source,
            getattr(item, "ai_reason", "") or "",
            tags_json,
            matched_json,
            getattr(item, "publisher", "") or "",
            getattr(item, "place", "") or "",
            scope_val,
            criteria_json,
        )
        if len(fp) >= 18:
            existing = self.c.execute(
                "SELECT uid FROM items WHERE source=? AND content_fp=? LIMIT 1",
                (item.source, fp),
            ).fetchone()
            if existing and existing["uid"] != item.uid:
                item.uid = existing["uid"]
        return (
            item.uid,
            item.source,
            item.title,
            item.url,
            item.summary,
            item.published,
            float(item.cvss or 0.0),
            item.cve or "",
            1 if item.ransomware else 0,
            tags_json,
            int(item.score or 0),
            channels_json,
            status,
            now_val,
            getattr(item, "image", "") or "",
            getattr(item, "publisher", "") or "",
            getattr(item, "axis", "") or "",
            getattr(item, "place", "") or "",
            matched_json,
            pub_iso,
            getattr(item, "ai_reason", "") or "",
            getattr(item, "wa_brief", "") or "",
            scope_val,
            criteria_json,
            fp,
            breakdown_json,
            1 if getattr(item, "ai_evaluated", False) else 0,
            media_val,
            search_blob_val,
        )

    def save_item(self, item, channels=None, status="published"):
        def _op():
            params = self._prepare_item_params(item, channels=channels, status=status)
            self.c.execute(self._ITEM_UPSERT_SQL, params)

        self._run_write(_op)

    def save_items_batch(self, items: list, channels=None, status="detected"):
        """Upsert a batch of items inside a single serialized transaction."""
        if not items:
            return
        now_val = datetime.now(timezone.utc).isoformat()

        def _op():
            params_list = [
                self._prepare_item_params(it, channels=channels, status=status, now=now_val)
                for it in items
            ]
            self.c.executemany(self._ITEM_UPSERT_SQL, params_list)

        self._run_write(_op)

    def update_ai_eval(
        self,
        uid: str,
        score: int,
        axis: str,
        place: str,
        reason: str,
        wa_brief: str,
        scope: str = "",
        criteria: list[str] | None = None,
        breakdown: dict | None = None,
        raw_ai_score: int | None = None,
        det_score: int | None = None,
    ):
        raw_val = int(raw_ai_score if raw_ai_score is not None else score)
        det_val = int(det_score) if det_score is not None else None
        criteria_json = json.dumps([c for c in (criteria or []) if c], ensure_ascii=False)
        with _DB_WRITE_LOCK:
            cur_row = self.c.execute(
                "SELECT title, summary, source, tags, matched, publisher FROM items WHERE uid=?",
                (uid,),
            ).fetchone()
            blob_val = _build_search_blob(
                cur_row["title"] if cur_row else "",
                cur_row["summary"] if cur_row else "",
                cur_row["source"] if cur_row else "",
                reason,
                cur_row["tags"] if cur_row else "",
                cur_row["matched"] if cur_row else "",
                cur_row["publisher"] if cur_row else "",
                place,
                scope or "",
                criteria_json,
            )
            if breakdown is not None:
                breakdown_json = json.dumps(breakdown, ensure_ascii=False)
                self.c.execute(
                    """UPDATE items
                    SET score=?, ai_raw_score=?, det_score=COALESCE(?, det_score), axis=?, place=?, ai_reason=?, wa_brief=?, scope=?, criteria=?, breakdown=?, search_blob=?, ai_evaluated=1
                    WHERE uid=?""",
                    (int(score), raw_val, det_val, axis, place, reason, wa_brief, scope or "", criteria_json, breakdown_json, blob_val, uid),
                )
            else:
                self.c.execute(
                    """UPDATE items
                    SET score=?, ai_raw_score=?, det_score=COALESCE(?, det_score), axis=?, place=?, ai_reason=?, wa_brief=?, scope=?, criteria=?, search_blob=?, ai_evaluated=1
                    WHERE uid=?""",
                    (int(score), raw_val, det_val, axis, place, reason, wa_brief, scope or "", criteria_json, blob_val, uid),
                )
            self.c.commit()

    def get_turn_feedback_examples(self, limit: int = 8) -> list[dict]:
        """Return balanced operator-curated items (dispatched/boosted vs dismissed/lowered) for few-shot calibration."""
        lim = max(2, min(14, int(limit)))
        pos_lim = max(1, min(5, lim - 3 if lim >= 5 else (lim + 1) // 2))
        neg_lim = max(1, lim - pos_lim)
        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        pos_rows = self.c.execute(
            f"""SELECT title, score, status, axis, place, criteria, det_score FROM items
            WHERE status = 'dispatched' OR pinned = 1
               OR (criteria LIKE '%Ajuste táctico de guardia%' AND (det_score IS NULL OR score >= det_score))
            ORDER BY datetime({ts_expr}) DESC
            LIMIT ?""",
            (pos_lim,),
        ).fetchall()
        neg_rows = self.c.execute(
            f"""SELECT title, score, status, axis, place, criteria, det_score FROM items
            WHERE status = 'dismissed'
               OR (criteria LIKE '%Ajuste táctico de guardia%' AND det_score IS NOT NULL AND score < det_score)
            ORDER BY datetime({ts_expr}) DESC
            LIMIT ?""",
            (neg_lim,),
        ).fetchall()
        out: list[dict] = []
        seen_t: set[str] = set()
        for r, default_st in [(x, "dispatched") for x in pos_rows] + [(x, "dismissed") for x in neg_rows]:
            title = _clean_html_text(r["title"] or "")
            if not title or title in seen_t:
                continue
            seen_t.add(title)
            st = r["status"] or default_st
            if "Ajuste táctico de guardia" in (r["criteria"] or ""):
                det_s = r["det_score"]
                st = "subido_manual" if (det_s is None or int(r["score"] or 0) >= int(det_s)) else "bajado_manual"
            out.append(
                {
                    "title": title,
                    "score": int(r["score"] or 0),
                    "status": st,
                    "axis": r["axis"] or "Estatal",
                    "place": r["place"] or "COAHUILA",
                }
            )
        return out[:lim]

    def get_adaptive_affinity_profile(self, ttl_sec: float = 60.0) -> dict:
        """Compute Bayesian Laplace-smoothed (K=3.0) source/axis/topic affinity deltas from operator actions."""
        key = os.path.abspath(self._path)
        now = time.monotonic()
        with _INTEL_CACHE_LOCK:
            hit = _AFFINITY_CACHE.get(key)
            if hit and (now - hit[0]) < ttl_sec:
                return hit[1]

        rows = self.c.execute(
            """SELECT source, axis, status, pinned, score, det_score, matched, criteria
            FROM items
            WHERE status IN ('dispatched', 'reviewed', 'dismissed')
               OR pinned = 1
               OR criteria LIKE '%Ajuste táctico de guardia%'"""
        ).fetchall()

        sa_pos: dict[str, float] = {}
        sa_neg: dict[str, float] = {}
        s_pos: dict[str, float] = {}
        s_neg: dict[str, float] = {}
        t_pos: dict[str, float] = {}
        t_neg: dict[str, float] = {}
        curated_total = 0

        for r in rows:
            st = r["status"] or ""
            is_pin = bool(r["pinned"])
            crit = r["criteria"] or ""
            pos_w = 0.0
            neg_w = 0.0
            if st == "dispatched":
                pos_w += 1.0
            elif st == "reviewed":
                pos_w += 0.5
            elif st == "dismissed":
                neg_w += 1.0
            if is_pin:
                pos_w += 0.8
            if "Ajuste táctico de guardia" in crit and r["det_score"] is not None:
                diff = int(r["score"] or 0) - int(r["det_score"] or 0)
                if diff >= 8:
                    pos_w += 0.9
                elif diff <= -8:
                    neg_w += 0.9
            if pos_w <= 0 and neg_w <= 0:
                continue
            curated_total += 1
            src = r["source"] or ""
            ax = r["axis"] or "Estatal"
            sa_k = f"{src}|{ax}"
            sa_pos[sa_k] = sa_pos.get(sa_k, 0.0) + pos_w
            sa_neg[sa_k] = sa_neg.get(sa_k, 0.0) + neg_w
            s_pos[src] = s_pos.get(src, 0.0) + pos_w
            s_neg[src] = s_neg.get(src, 0.0) + neg_w
            try:
                ms = json.loads(r["matched"] or "[]")
            except Exception:
                ms = []
            for m in ms:
                if m:
                    t_pos[m] = t_pos.get(m, 0.0) + pos_w
                    t_neg[m] = t_neg.get(m, 0.0) + neg_w

        # Laplace smoothing with prior=0.55 and strength K=3.0
        prior = 0.55
        k_smooth = 3.0

        def _delta_map(pm: dict[str, float], nm: dict[str, float], scale: float) -> dict[str, float]:
            out: dict[str, float] = {}
            for key_name in set(pm.keys()) | set(nm.keys()):
                p = pm.get(key_name, 0.0)
                n = nm.get(key_name, 0.0)
                prob = (p + prior * k_smooth) / (p + n + k_smooth)
                delta = round((prob - prior) * scale, 2)
                if abs(delta) >= 0.35:
                    out[key_name] = max(-6.0, min(6.0, delta))
            return out

        profile = {
            "by_source_axis": _delta_map(sa_pos, sa_neg, 12.0),
            "by_source": _delta_map(s_pos, s_neg, 10.0),
            "by_topic": _delta_map(t_pos, t_neg, 7.0),
            "curated_total": curated_total,
        }
        with _INTEL_CACHE_LOCK:
            _AFFINITY_CACHE[key] = (now, profile)
        return profile

    def get_recurring_patterns_72h(self, ttl_sec: float = 90.0) -> dict[str, dict]:
        """Detect entities, phone prefixes, fake lenders, domains, modus & zones recurring across distinct 72h incidents."""
        from score import annotate_corroboration, extract_pattern_signatures

        key = os.path.abspath(self._path)
        now = time.monotonic()
        with _INTEL_CACHE_LOCK:
            hit = _PATTERNS_72H_CACHE.get(key)
            if hit and (now - hit[0]) < ttl_sec:
                return hit[1]

        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        rows = self.c.execute(
            f"""SELECT uid, source, title, url, summary, published_at, created_at, place, axis, score, scope, criteria, matched
            FROM items
            WHERE score >= 42
              AND datetime({ts_expr}) >= datetime('now', '-72 hours')
            ORDER BY score DESC, datetime({ts_expr}) DESC
            LIMIT 850"""
        ).fetchall()
        dicts = []
        for r in rows:
            d = dict(r)
            d["title"] = _clean_html_text(d.get("title") or "")
            d["summary"] = _clean_html_text(d.get("summary") or "")[:320]
            for col in ("criteria", "matched"):
                try:
                    d[col] = json.loads(d.get(col) or "[]")
                except Exception:
                    d[col] = []
            dicts.append(d)

        annotated = annotate_corroboration(dicts)
        sig_clusters: dict[str, set[str]] = {}
        sig_sources: dict[str, set[str]] = {}
        sig_labels: dict[str, str] = {}

        for it in annotated:
            cid = it.get("cluster_id") or it["uid"]
            src = it.get("source") or ""
            sigs = extract_pattern_signatures(
                it.get("title") or "",
                it.get("summary") or "",
                it.get("place") or "",
                it.get("matched") or [],
            )
            for s_key, s_label in sigs:
                sig_clusters.setdefault(s_key, set()).add(cid)
                if src:
                    sig_sources.setdefault(s_key, set()).add(src)
                sig_labels.setdefault(s_key, s_label)

        out: dict[str, dict] = {}
        for s_key, cl_set in sig_clusters.items():
            n_cl = len(cl_set)
            n_src = len(sig_sources.get(s_key, set()))
            is_high_signal = s_key.startswith(("tel:", "dom:", "fin:", "alias:"))
            if (is_high_signal and n_cl >= 2) or (not is_high_signal and (n_cl >= 3 or (n_cl >= 2 and n_src >= 3))):
                bonus = min(12, 6 + 2 * n_cl) if is_high_signal else min(9, 3 + 2 * n_cl)
                out[s_key] = {
                    "label": sig_labels[s_key],
                    "clusters": n_cl,
                    "sources": n_src,
                    "bonus": bonus,
                }

        with _INTEL_CACHE_LOCK:
            _PATTERNS_72H_CACHE[key] = (now, out)
        return out

    def reconcile_cluster_context(self, hours: int = 96) -> int:
        """Persist inherited verified Coahuila municipality & matched topics onto short/vague sibling posts."""
        from score import COAHUILA_MUNICIPALITIES, annotate_corroboration

        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        rows = self.c.execute(
            f"""SELECT uid, source, title, url, summary, published_at, created_at, place, axis, score, scope, criteria, matched, tags, publisher, ai_reason
            FROM items
            WHERE score >= 22
              AND datetime({ts_expr}) >= datetime('now', ?)
            ORDER BY datetime({ts_expr}) DESC
            LIMIT 1600""",
            (f"-{int(hours)} hours",),
        ).fetchall()
        if not rows:
            return 0
        dicts = []
        orig_map = {}
        for r in rows:
            d = dict(r)
            d["title"] = _clean_html_text(d.get("title") or "")
            d["summary"] = _clean_html_text(d.get("summary") or "")[:320]
            for col in ("criteria", "matched", "tags"):
                try:
                    d[col] = json.loads(d.get(col) or "[]")
                except Exception:
                    d[col] = []
            orig_map[d["uid"]] = (d.get("place") or "", json.dumps(d["matched"], ensure_ascii=False), json.dumps(d["criteria"], ensure_ascii=False))
            dicts.append(d)

        annotated = annotate_corroboration(dicts)
        updates = []
        for it in annotated:
            uid = it["uid"]
            old_p, old_m, old_c = orig_map[uid]
            new_p = it.get("place") or old_p
            if not it.get("inherited_place") or new_p not in COAHUILA_MUNICIPALITIES:
                continue
            new_m = json.dumps(it.get("matched") or [], ensure_ascii=False)
            new_c = json.dumps(it.get("criteria") or [], ensure_ascii=False)
            if new_p != old_p or new_m != old_m or new_c != old_c:
                blob = _build_search_blob(
                    it.get("title") or "",
                    it.get("summary") or "",
                    it.get("source") or "",
                    it.get("ai_reason") or "",
                    json.dumps(it.get("tags") or [], ensure_ascii=False),
                    new_m,
                    it.get("publisher") or "",
                    new_p,
                    it.get("scope") or "",
                    new_c,
                )
                updates.append((new_p, new_m, new_c, blob, uid))
        if updates:
            self._run_write(
                lambda: self.c.executemany(
                    "UPDATE items SET place=?, matched=?, criteria=?, search_blob=? WHERE uid=?",
                    updates,
                )
            )
            invalidate_learning_caches(self._path)
        return len(updates)

    def update_item_status(self, uid: str, status: str, operator: str = "") -> bool:
        """Persist patrol workflow state ('detected', 'reviewed', 'dispatched', 'published', 'dismissed')."""
        if status not in ("detected", "reviewed", "dispatched", "published", "dismissed"):
            return False
        op = (operator or "").strip()[:40]
        def _op():
            if op:
                cur = self.c.execute(
                    "UPDATE items SET status=?, handled_by=? WHERE uid=?",
                    (status, op, uid),
                )
            else:
                cur = self.c.execute("UPDATE items SET status=? WHERE uid=?", (status, uid))
            return cur.rowcount > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def set_item_note(self, uid: str, note: str, operator: str = "") -> bool:
        """Persist internal shift operator note for an item dossier."""
        op = (operator or "").strip()[:40]
        def _op():
            if op:
                cur = self.c.execute(
                    "UPDATE items SET operator_note=?, handled_by=? WHERE uid=?",
                    (note, op, uid),
                )
            else:
                cur = self.c.execute(
                    "UPDATE items SET operator_note=? WHERE uid=?",
                    (note, uid),
                )
            return cur.rowcount > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def set_item_pinned(self, uid: str, pinned: bool, operator: str = "") -> bool:
        """Persist shift follow-up pin flag on an item without altering score/status."""
        val = 1 if pinned else 0
        op = (operator or "").strip()[:40]
        def _op():
            if op:
                cur = self.c.execute(
                    "UPDATE items SET pinned=?, handled_by=? WHERE uid=?",
                    (val, op, uid),
                )
            else:
                cur = self.c.execute("UPDATE items SET pinned=? WHERE uid=?", (val, uid))
            return cur.rowcount > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def set_item_handled_by(self, uid: str, operator: str) -> bool:
        """Record which LAN operator last handled an item."""
        op = (operator or "").strip()[:40]
        if not op:
            return False
        def _op():
            cur = self.c.execute("UPDATE items SET handled_by=? WHERE uid=?", (op, uid))
            return cur.rowcount > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def set_item_manual_score(
        self,
        uid: str,
        score: int,
        breakdown: dict,
        criteria: list[str],
        operator: str = "",
    ) -> bool:
        """Persist tactical operator priority adjustment and updated breakdown/criteria."""
        s_val = max(0, min(100, int(score)))
        bd_json = json.dumps(breakdown or {}, ensure_ascii=False)
        crit_json = json.dumps([c for c in (criteria or []) if c], ensure_ascii=False)
        op = (operator or "").strip()[:40]
        def _op():
            cur_row = self.c.execute(
                "SELECT title, summary, source, ai_reason, tags, matched, publisher, place, scope FROM items WHERE uid=?",
                (uid,),
            ).fetchone()
            if not cur_row:
                return False
            blob_val = _build_search_blob(
                cur_row["title"],
                cur_row["summary"],
                cur_row["source"],
                cur_row["ai_reason"],
                cur_row["tags"],
                cur_row["matched"],
                cur_row["publisher"],
                cur_row["place"],
                cur_row["scope"],
                crit_json,
            )
            if op:
                cur = self.c.execute(
                    """UPDATE items
                    SET score=?, ai_raw_score=?, breakdown=?, criteria=?, search_blob=?, ai_evaluated=1, handled_by=?
                    WHERE uid=?""",
                    (s_val, s_val, bd_json, crit_json, blob_val, op, uid),
                )
            else:
                cur = self.c.execute(
                    """UPDATE items
                    SET score=?, ai_raw_score=?, breakdown=?, criteria=?, search_blob=?, ai_evaluated=1
                    WHERE uid=?""",
                    (s_val, s_val, bd_json, crit_json, blob_val, uid),
                )
            return cur.rowcount > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def log_audit_event(
        self,
        uid: str,
        operator: str,
        action: str,
        detail: str = "",
        max_rows: int = 500,
    ):
        """Record a shift operational action in audit_log and keep only newest max_rows."""
        now_iso = datetime.now(timezone.utc).isoformat()
        op = (operator or "Guardia LAN").strip()[:40]
        act = (action or "accion").strip()[:40]
        det = (detail or "").strip()[:240]
        uid_val = (uid or "").strip()[:64]
        def _op():
            self.c.execute(
                "INSERT INTO audit_log(ts, uid, operator, action, detail) VALUES(?,?,?,?,?)",
                (now_iso, uid_val, op, act, det),
            )
            self.c.execute(
                """DELETE FROM audit_log
                WHERE id NOT IN (SELECT id FROM audit_log ORDER BY id DESC LIMIT ?)""",
                (max(50, int(max_rows)),),
            )
        self._run_write(_op)

    def list_audit_log(self, limit: int = 120) -> list[dict]:
        """Return newest shift audit entries."""
        lim = max(1, min(500, int(limit)))
        rows = self.c.execute(
            "SELECT id, ts, uid, operator, action, detail FROM audit_log ORDER BY ts DESC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _serialize_item_row(r) -> dict:
        d = dict(r)
        d.pop("search_blob", None)
        d["title"] = _clean_html_text(d.get("title") or "")
        summ = _clean_html_text(d.get("summary") or "")
        if len(summ) > 600:
            summ = summ[:600]
        d["summary"] = summ
        d["ransomware"] = bool(d.get("ransomware"))
        d["pinned"] = bool(d.get("pinned"))
        d["tags"] = json.loads(d.get("tags") or "[]")
        d["channels"] = json.loads(d.get("channels") or "[]")
        d["matched"] = json.loads(d.get("matched") or "[]")
        d["scope"] = d.get("scope") or ""
        d["criteria"] = json.loads(d.get("criteria") or "[]")
        try:
            d["breakdown"] = json.loads(d.get("breakdown") or "{}")
        except Exception:
            d["breakdown"] = {}
        d["ai_evaluated"] = bool(d.get("ai_evaluated"))
        d["media"] = d.get("media") or classify_media_channel(
            d.get("source"), d.get("tags"), d.get("url")
        )
        ax_val = d.get("axis")
        d["category"] = (
            "ciberneticas_mx"
            if ax_val == "Cibernéticas MX"
            else "ciberseguridad"
            if ax_val == "Ciberseguridad"
            else "poblacional"
        )
        return d

    def get_item(self, uid: str) -> Optional[dict]:
        """Fetch and serialize a single item by UID."""
        row = self.c.execute("SELECT * FROM items WHERE uid=?", (uid,)).fetchone()
        return self._serialize_item_row(row) if row else None

    def deduplicate_and_repair(self, recent_only: bool = False) -> dict:
        """Clean SEO footers, repair stub/hashtag headlines, backfill content_fp, and remove pfbid duplicates."""
        where_sql = (
            "WHERE datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) >= datetime('now', '-36 hours') "
            "OR content_fp = '' OR content_fp IS NULL"
            if recent_only
            else ""
        )
        rows = self.c.execute(
            f"SELECT uid, source, title, summary, status, ai_evaluated, score, published_at, content_fp FROM items {where_sql}"
        ).fetchall()
        repair_params: list[tuple] = []
        groups: dict[tuple[str, str], list[dict]] = {}
        for r in rows:
            d = dict(r)
            old_t = d.get("title") or ""
            old_s = d.get("summary") or ""
            new_s = clean_seo_noise(old_s)
            new_t = repair_patrol_headline(old_t, new_s)
            if new_s.lower() == new_t.lower():
                new_s = ""
            fp = compute_content_fp(new_t, new_s)
            if new_t != old_t or new_s != old_s or fp != (d.get("content_fp") or ""):
                repair_params.append((new_t, new_s, fp, d["uid"]))
            d["content_fp"] = fp
            if len(fp) >= 18:
                groups.setdefault((d["source"], fp), []).append(d)

        removed_uids: list[str] = []
        for _, grp in groups.items():
            if len(grp) <= 1:
                continue
            grp.sort(
                key=lambda x: (
                    1 if x.get("status") in ("dispatched", "reviewed", "published") else 0,
                    1 if x.get("ai_evaluated") else 0,
                    int(x.get("score") or 0),
                    x.get("published_at") or "",
                ),
                reverse=True,
            )
            for loser in grp[1:]:
                removed_uids.append(loser["uid"])

        if repair_params or removed_uids:
            def _op():
                if repair_params:
                    self.c.executemany(
                        "UPDATE items SET title=?, summary=?, content_fp=? WHERE uid=?",
                        repair_params,
                    )
                if removed_uids:
                    self.c.executemany(
                        "DELETE FROM items WHERE uid=?",
                        [(u,) for u in removed_uids],
                    )
            self._run_write(_op)
        return {"repaired": len(repair_params), "removed_uids": removed_uids}

    def list_items(
        self,
        limit=100,
        source=None,
        min_score=0,
        max_score=100,
        q=None,
        status=None,
        axis=None,
        place=None,
        places=None,
        scope=None,
        has_image=False,
        sort="recent_relevant",
        hours=0,
        only_matched=False,
        category=None,
        media=None,
        only_pinned=False,
        only_reputational=False,
    ):
        clauses = ["score >= ?"]
        params = [int(min_score)]
        if int(max_score) < 100:
            clauses.append("score <= ?")
            params.append(int(max_score))
        if source:
            clauses.append("source = ?")
            params.append(source)
        if status == "pending":
            clauses.append("status NOT IN ('dispatched', 'reviewed', 'published', 'dismissed')")
        elif status:
            clauses.append("status = ?")
            params.append(status)
        if category == "poblacional":
            clauses.append("(axis NOT IN ('Ciberseguridad', 'Cibernéticas MX') OR axis IS NULL)")
        elif category == "ciberseguridad":
            clauses.append("axis = 'Ciberseguridad'")
        elif category == "ciberneticas_mx":
            clauses.append("axis = 'Cibernéticas MX'")
        if axis:
            clauses.append("axis = ?")
            params.append(axis)
        if media == "social":
            clauses.append("media IN ('facebook', 'instagram', 'x', 'tiktok', 'telegram', 'youtube', 'reddit')")
        elif media in ("facebook", "instagram", "x", "tiktok", "telegram", "youtube", "reddit", "web"):
            clauses.append("media = ?")
            params.append(media)
        if place:
            clauses.append("place = ?")
            params.append(place)
        elif places:
            placeholders = ", ".join("?" for _ in places)
            clauses.append(f"place IN ({placeholders})")
            params.extend(places)
        if scope == "colectivo_masivo":
            clauses.append("scope IN ('Masivo', 'Colectivo', 'Múltiple')")
        elif scope:
            clauses.append("scope = ?")
            params.append(scope)
        if has_image:
            clauses.append("image != '' AND image IS NOT NULL")
        if only_pinned:
            clauses.append("pinned = 1")
        if only_reputational:
            clauses.append("criteria LIKE '%Alerta Reputacional%'")
        if only_matched:
            clauses.append(
                "((matched != '[]' AND matched != '' AND matched IS NOT NULL) OR score >= 45)"
            )
        if hours and int(hours) > 0:
            clauses.append(
                "datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) >= datetime('now', ?)"
            )
            params.append(f"-{int(hours)} hours")
        if q and q.strip():
            tokens = [tok.lstrip("#") for tok in _sql_norm(q.strip()).split() if tok.lstrip("#")][:5]
            for tok in tokens:
                clauses.append("search_blob LIKE ?")
                params.append(f"%{tok}%")
        where = " AND ".join(clauses)
        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        if sort == "recent":
            order_by = f"{ts_expr} DESC, score DESC"
        elif sort == "impact":
            order_by = f"score DESC, {ts_expr} DESC"
        elif sort == "oldest":
            order_by = f"{ts_expr} ASC, score DESC"
        elif sort == "source":
            order_by = f"source ASC, {ts_expr} DESC"
        else:
            order_by = (
                f"CASE WHEN score >= 100 AND status NOT IN ('dispatched', 'dismissed') THEN 1 ELSE 0 END DESC, "
                f"substr({ts_expr}, 1, 10) DESC, score DESC, {ts_expr} DESC"
            )
        params.append(int(limit))
        rows = self.c.execute(
            f"SELECT * FROM items WHERE {where} ORDER BY {order_by} LIMIT ?",
            params,
        ).fetchall()
        return [self._serialize_item_row(r) for r in rows]

    def stats(self):
        row = self.c.execute(
            """SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status='published' THEN 1 ELSE 0 END) AS published,
                SUM(CASE WHEN status='dispatched' THEN 1 ELSE 0 END) AS dispatched_count,
                SUM(CASE WHEN status IN ('reviewed', 'dispatched') THEN 1 ELSE 0 END) AS reviewed_count,
                SUM(CASE WHEN pinned=1 THEN 1 ELSE 0 END) AS pinned_count,
                SUM(CASE WHEN image != '' AND image IS NOT NULL THEN 1 ELSE 0 END) AS with_image,
                SUM(CASE WHEN score >= 85 THEN 1 ELSE 0 END) AS critical_count,
                SUM(CASE WHEN score >= 68 THEN 1 ELSE 0 END) AS high_impact,
                SUM(CASE WHEN score >= 68 AND score < 85 THEN 1 ELSE 0 END) AS tier_alto,
                SUM(CASE WHEN score >= 45 AND score < 68 THEN 1 ELSE 0 END) AS tier_medio,
                SUM(CASE WHEN score >= 22 AND score < 45 THEN 1 ELSE 0 END) AS tier_bajo,
                SUM(CASE WHEN score < 22 THEN 1 ELSE 0 END) AS tier_minimo,
                SUM(CASE WHEN scope IN ('Masivo', 'Colectivo') THEN 1 ELSE 0 END) AS collective_count,
                SUM(CASE WHEN criteria LIKE '%Alerta Reputacional%' THEN 1 ELSE 0 END) AS reputational_count,
                SUM(CASE WHEN ai_evaluated=1 THEN 1 ELSE 0 END) AS ai_evaluated_count,
                ROUND(COALESCE(AVG(score), 0), 1) AS avg_score
            FROM items"""
        ).fetchone()
        by_source_rows = self.c.execute(
            "SELECT source, COUNT(*) AS count FROM items GROUP BY source ORDER BY count DESC"
        ).fetchall()
        by_axis_rows = self.c.execute(
            "SELECT axis, COUNT(*) AS count FROM items WHERE axis != '' GROUP BY axis ORDER BY count DESC"
        ).fetchall()
        by_place_rows = self.c.execute(
            "SELECT place, COUNT(*) AS count FROM items WHERE place != '' GROUP BY place ORDER BY count DESC"
        ).fetchall()
        by_scope_rows = self.c.execute(
            "SELECT scope, COUNT(*) AS count FROM items WHERE scope != '' GROUP BY scope ORDER BY count DESC"
        ).fetchall()

        topic_counts = Counter()
        for r in self.c.execute(
            "SELECT matched FROM items WHERE matched != '[]' AND matched != '' AND matched IS NOT NULL"
        ):
            for m in json.loads(r["matched"] or "[]"):
                if m:
                    topic_counts[m] += 1

        def _empty_med():
            return {"all": 0, "social": 0, "facebook": 0, "instagram": 0, "x": 0, "tiktok": 0, "telegram": 0, "youtube": 0, "reddit": 0, "web": 0}

        by_cat_med = {
            "all": _empty_med(),
            "poblacional": _empty_med(),
            "ciberseguridad": _empty_med(),
            "ciberneticas_mx": _empty_med(),
        }
        cat_crit = {"poblacional": 0, "ciberseguridad": 0, "ciberneticas_mx": 0}
        cat_rows = self.c.execute(
            """SELECT
                CASE
                    WHEN axis='Cibernéticas MX' THEN 'ciberneticas_mx'
                    WHEN axis='Ciberseguridad' THEN 'ciberseguridad'
                    ELSE 'poblacional'
                END AS cat,
                CASE WHEN media IN ('facebook','instagram','x','tiktok','telegram','youtube','reddit','web') THEN media ELSE 'web' END AS med,
                COUNT(*) AS cnt,
                SUM(CASE WHEN score >= 85 THEN 1 ELSE 0 END) AS crit
            FROM items
            WHERE image != '' AND image IS NOT NULL
            GROUP BY cat, med"""
        ).fetchall()
        for cr in cat_rows:
            c_key = cr["cat"]
            m_key = cr["med"]
            cnt = int(cr["cnt"] or 0)
            crit_val = int(cr["crit"] or 0)
            cat_crit[c_key] += crit_val
            by_cat_med[c_key][m_key] += cnt
            by_cat_med[c_key]["all"] += cnt
            by_cat_med["all"][m_key] += cnt
            by_cat_med["all"]["all"] += cnt
            if m_key in ("facebook", "instagram", "x", "tiktok", "telegram", "youtube", "reddit"):
                by_cat_med[c_key]["social"] += cnt
                by_cat_med["all"]["social"] += cnt

        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        hourly_rows = self.c.execute(
            f"""SELECT
                strftime('%Y-%m-%d %H', datetime({ts_expr}), 'localtime') AS bucket,
                COUNT(*) AS total,
                SUM(CASE WHEN score >= 68 THEN 1 ELSE 0 END) AS high,
                SUM(CASE WHEN score >= 85 THEN 1 ELSE 0 END) AS critical
            FROM items
            WHERE datetime({ts_expr}) >= datetime('now', '-25 hours')
              AND image != '' AND image IS NOT NULL
            GROUP BY bucket"""
        ).fetchall()
        hourly_map = {r["bucket"]: r for r in hourly_rows if r["bucket"]}
        now_local_hr = datetime.now().replace(minute=0, second=0, microsecond=0)
        hourly_24h = []
        for offset_h in range(23, -1, -1):
            slot = now_local_hr - timedelta(hours=offset_h)
            b_key = slot.strftime("%Y-%m-%d %H")
            hr_row = hourly_map.get(b_key)
            hourly_24h.append(
                {
                    "hour": f"{slot.strftime('%H')}:00",
                    "total": int((hr_row["total"] or 0) if hr_row else 0),
                    "high": int((hr_row["high"] or 0) if hr_row else 0),
                    "critical": int((hr_row["critical"] or 0) if hr_row else 0),
                }
            )

        topic_counts_24h = Counter()
        for r in self.c.execute(
            f"""SELECT matched FROM items
            WHERE matched != '[]' AND matched != '' AND matched IS NOT NULL
              AND datetime({ts_expr}) >= datetime('now', '-24 hours')
              AND image != '' AND image IS NOT NULL"""
        ):
            for m in json.loads(r["matched"] or "[]"):
                if m:
                    topic_counts_24h[m] += 1

        crit_cnt = row["critical_count"] or 0
        return {
            "total": row["total"] or 0,
            "published": row["published"] or 0,
            "dispatched_count": row["dispatched_count"] or 0,
            "reviewed_count": row["reviewed_count"] or 0,
            "pinned_count": int(row["pinned_count"] or 0),
            "with_image": row["with_image"] or 0,
            "critical_count": crit_cnt,
            "high_impact": row["high_impact"] or 0,
            "collective_count": row["collective_count"] or 0,
            "reputational_count": row["reputational_count"] or 0,
            "tier_counts": {
                "critico": crit_cnt,
                "alto": row["tier_alto"] or 0,
                "medio": row["tier_medio"] or 0,
                "bajo": row["tier_bajo"] or 0,
                "minimo": row["tier_minimo"] or 0,
            },
            "by_category": {
                "poblacional": by_cat_med["poblacional"]["all"],
                "ciberseguridad": by_cat_med["ciberseguridad"]["all"],
                "ciberneticas_mx": by_cat_med["ciberneticas_mx"]["all"],
            },
            "category_critical": cat_crit,
            "by_media": by_cat_med["all"],
            "by_category_media": by_cat_med,
            "ai_evaluated_count": row["ai_evaluated_count"] or 0,
            "avg_score": float(row["avg_score"] or 0.0),
            "by_source": [{"source": r["source"], "count": r["count"]} for r in by_source_rows],
            "by_axis": [{"axis": r["axis"], "count": r["count"]} for r in by_axis_rows],
            "by_place": [{"place": r["place"], "count": r["count"]} for r in by_place_rows],
            "by_scope": [{"scope": r["scope"], "count": r["count"]} for r in by_scope_rows],
            "top_topics": [
                {"topic": k, "count": v} for k, v in topic_counts.most_common(16)
            ],
            "top_topics_24h": [
                {"topic": k, "count": v} for k, v in topic_counts_24h.most_common(10)
            ],
            "hourly_24h": hourly_24h,
        }

    def detect_spikes(self, min_count: int = 4, min_ratio: float = 2.0) -> list[dict]:
        """Detect municipality or topic surges in the last 2h vs the previous 22h hourly baseline."""
        from score import COAHUILA_MUNICIPALITIES

        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        rows = self.c.execute(
            f"""SELECT place, matched,
                CASE WHEN datetime({ts_expr}) >= datetime('now', '-2 hours') THEN 1 ELSE 0 END AS is_recent
            FROM items
            WHERE datetime({ts_expr}) >= datetime('now', '-24 hours')
              AND image != '' AND image IS NOT NULL"""
        ).fetchall()
        place_2h: Counter = Counter()
        place_prev: Counter = Counter()
        topic_2h: Counter = Counter()
        topic_prev: Counter = Counter()
        for r in rows:
            is_rec = bool(r["is_recent"])
            pl = (r["place"] or "").strip().upper()
            if pl in COAHUILA_MUNICIPALITIES:
                if is_rec:
                    place_2h[pl] += 1
                else:
                    place_prev[pl] += 1
            try:
                ms = json.loads(r["matched"] or "[]")
            except Exception:
                ms = []
            for m in ms:
                if not m:
                    continue
                if is_rec:
                    topic_2h[m] += 1
                else:
                    topic_prev[m] += 1

        anomalies: list[dict] = []
        for kind, c_rec, c_prev in (("municipio", place_2h, place_prev), ("tema", topic_2h, topic_prev)):
            for label, n2 in c_rec.items():
                if n2 < min_count:
                    continue
                # Baseline expected in a 2-hour window from the preceding 22h (floor 1.0 to avoid div/0)
                base_2h = max(1.0, (c_prev.get(label, 0) / 22.0) * 2.0)
                ratio = round(n2 / base_2h, 1)
                if ratio >= min_ratio:
                    anomalies.append(
                        {
                            "kind": kind,
                            "label": label,
                            "count_2h": int(n2),
                            "baseline_2h": round(base_2h, 1),
                            "ratio": ratio,
                        }
                    )
        anomalies.sort(key=lambda a: (a["ratio"] * a["count_2h"], a["count_2h"]), reverse=True)
        return anomalies[:8]

    def get_operator_pin_config(self) -> dict:
        raw = self.get_meta("lan_operator_pin_v1", "")
        if not raw:
            return {"enabled": False, "salt": "", "hash": ""}
        try:
            data = json.loads(raw)
            return {
                "enabled": bool(data.get("enabled") and data.get("hash") and data.get("salt")),
                "salt": str(data.get("salt") or ""),
                "hash": str(data.get("hash") or ""),
            }
        except Exception:
            return {"enabled": False, "salt": "", "hash": ""}

    def set_operator_pin(self, pin: str) -> bool:
        """Store salted PBKDF2-SHA256 hash of optional LAN operator PIN (empty clears/disables)."""
        import secrets

        clean = str(pin or "").strip()
        if not clean:
            self.set_meta("lan_operator_pin_v1", json.dumps({"enabled": False, "salt": "", "hash": ""}))
            return False
        salt = secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", clean.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        self.set_meta(
            "lan_operator_pin_v1",
            json.dumps({"enabled": True, "salt": salt, "hash": dk}),
        )
        return True

    def verify_operator_pin(self, pin: str) -> bool:
        import hmac

        cfg = self.get_operator_pin_config()
        if not cfg["enabled"]:
            return True
        clean = str(pin or "").strip()
        if not clean:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", clean.encode("utf-8"), cfg["salt"].encode("utf-8"), 120_000
        ).hex()
        return hmac.compare_digest(dk, cfg["hash"])

    def get_shift_handover_data(self, hours: int = 12) -> dict:
        """Gather pinned, dispatched, critical active items, spikes, and audit events for shift handover."""
        hrs = max(2, min(72, int(hours)))
        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        pinned = [
            self._serialize_item_row(r)
            for r in self.c.execute(
                f"SELECT * FROM items WHERE pinned=1 ORDER BY score DESC, datetime({ts_expr}) DESC LIMIT 40"
            ).fetchall()
        ]
        dispatched = [
            self._serialize_item_row(r)
            for r in self.c.execute(
                f"""SELECT * FROM items
                WHERE status='dispatched'
                  AND datetime({ts_expr}) >= datetime('now', ?)
                ORDER BY datetime({ts_expr}) DESC, score DESC LIMIT 50""",
                (f"-{hrs} hours",),
            ).fetchall()
        ]
        critical = [
            self._serialize_item_row(r)
            for r in self.c.execute(
                f"""SELECT * FROM items
                WHERE score >= 85
                  AND status NOT IN ('dismissed')
                  AND datetime({ts_expr}) >= datetime('now', ?)
                ORDER BY score DESC, datetime({ts_expr}) DESC LIMIT 50""",
                (f"-{hrs} hours",),
            ).fetchall()
        ]
        return {
            "hours": hrs,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "pinned": pinned,
            "dispatched": dispatched,
            "critical": critical,
            "spikes": self.detect_spikes(),
            "audit_log": self.list_audit_log(80),
        }

    def intelligence(self) -> dict:
        """Compute lightweight real-time tactical intelligence: 24h Coahuila hotspots, multi-state cyber campaigns, urgent pending, and 2h velocity."""
        from score import COAHUILA_MUNICIPALITIES, annotate_corroboration

        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        mun_list = sorted(COAHUILA_MUNICIPALITIES)
        placeholders = ", ".join("?" for _ in mun_list)

        hot_rows = self.c.execute(
            f"""SELECT place, COUNT(*) AS cnt, MAX(score) AS max_score,
                (SELECT title FROM items i2 WHERE i2.place = items.place AND i2.image != '' AND datetime({ts_expr}) >= datetime('now', '-24 hours') ORDER BY i2.score DESC LIMIT 1) AS top_title
            FROM items
            WHERE place IN ({placeholders})
              AND score >= 68
              AND (axis IS NULL OR axis != 'Cibernéticas MX')
              AND image != '' AND image IS NOT NULL
              AND datetime({ts_expr}) >= datetime('now', '-24 hours')
            GROUP BY place
            ORDER BY cnt DESC, max_score DESC
            LIMIT 5""",
            mun_list,
        ).fetchall()
        hotspots_24h = [
            {
                "place": r["place"],
                "count": int(r["cnt"] or 0),
                "max_score": int(r["max_score"] or 0),
                "top_title": _clean_html_text(r["top_title"] or "")[:95],
            }
            for r in hot_rows
        ]

        camp_rows = self.c.execute(
            f"""SELECT uid, source, title, url, summary, published, published_at, created_at,
                       place, axis, score, scope, criteria, matched, tags, media
            FROM items
            WHERE axis IN ('Cibernéticas MX', 'Ciberseguridad')
              AND score >= 60
              AND image != '' AND image IS NOT NULL
              AND datetime({ts_expr}) >= datetime('now', '-72 hours')
            ORDER BY score DESC
            LIMIT 160"""
        ).fetchall()
        camp_dicts = []
        for r in camp_rows:
            d = dict(r)
            d["title"] = _clean_html_text(d.get("title") or "")
            d["summary"] = _clean_html_text(d.get("summary") or "")[:300]
            for jcol in ("tags", "criteria", "matched"):
                try:
                    d[jcol] = json.loads(d.get(jcol) or "[]")
                except Exception:
                    d[jcol] = []
            camp_dicts.append(d)

        annotated = annotate_corroboration(camp_dicts)
        by_cid = {}
        for it in annotated:
            cid = it.get("cluster_id") or it["uid"]
            by_cid.setdefault(cid, []).append(it)

        stop_q = {"policia", "cibernetica", "alerta", "sobre", "riesgos", "nuevos", "estatal", "mexico", "ciudad", "contra", "ciber", "pueden", "advierte"}
        campaigns = []
        for cid, grp in by_cid.items():
            grp.sort(key=lambda x: (int(x.get("score") or 0), x.get("axis") == "Cibernéticas MX"), reverse=True)
            lead = grp[0]
            states = list(lead.get("corroborated_states") or [])
            distinct_sources = len({x.get("source") for x in grp if x.get("source")})
            if len(states) >= 2 or distinct_sources >= 3:
                raw_t = lead.get("title") or ""
                words = [w.strip(".,:;!?¿¡\"'()#") for w in raw_t.split()]
                q_words = [w for w in words if len(w) >= 4 and w.lower() not in stop_q][:3]
                query_str = " ".join(q_words) if q_words else raw_t[:36]
                campaigns.append(
                    {
                        "label": raw_t[:68],
                        "query": query_str,
                        "states": states,
                        "count": len(grp),
                        "sources": distinct_sources,
                        "max_score": int(lead.get("score") or 0),
                        "early_warning": len(states) >= 2,
                    }
                )
        campaigns.sort(key=lambda c: (len(c["states"]), c["max_score"], c["count"]), reverse=True)
        national_cyber_campaigns = campaigns[:4]

        urg_cnt_row = self.c.execute(
            """SELECT COUNT(*) AS cnt FROM items
            WHERE score >= 85
              AND status NOT IN ('dispatched', 'published')
              AND image != '' AND image IS NOT NULL"""
        ).fetchone()
        urg_rows = self.c.execute(
            f"""SELECT uid, place, score, axis, title FROM items
            WHERE score >= 85
              AND status NOT IN ('dispatched', 'published')
              AND image != '' AND image IS NOT NULL
            ORDER BY score DESC, datetime({ts_expr}) DESC
            LIMIT 3"""
        ).fetchall()
        urgent_pending = {
            "count": int((urg_cnt_row["cnt"] if urg_cnt_row else 0) or 0),
            "items": [
                {
                    "uid": r["uid"],
                    "place": r["place"] or "COAHUILA",
                    "score": int(r["score"] or 0),
                    "axis": r["axis"] or "Estatal",
                    "title": _clean_html_text(r["title"] or "")[:85],
                }
                for r in urg_rows
            ],
        }

        v_row = self.c.execute(
            f"""SELECT
                SUM(CASE WHEN datetime({ts_expr}) >= datetime('now', '-2 hours') THEN 1 ELSE 0 END) AS c2,
                COUNT(*) AS c24
            FROM items
            WHERE score >= 68
              AND image != '' AND image IS NOT NULL
              AND datetime({ts_expr}) >= datetime('now', '-24 hours')"""
        ).fetchone()
        count_2h = int((v_row["c2"] if v_row else 0) or 0)
        count_24h = int((v_row["c24"] if v_row else 0) or 0)
        baseline_2h = round(count_24h / 12.0, 1)
        velocity_2h = {
            "count_2h": count_2h,
            "baseline_2h": baseline_2h,
            "surge": count_2h >= max(4, baseline_2h * 1.8),
        }

        red_cnt_row = self.c.execute(
            f"""SELECT COUNT(*) AS cnt FROM items
            WHERE score >= 100
              AND status NOT IN ('dispatched', 'dismissed')
              AND datetime({ts_expr}) >= datetime('now', '-7 days')"""
        ).fetchone()
        red_rows = self.c.execute(
            f"""SELECT uid, place, score, axis, source, title, url, published_at, criteria, matched, summary, status
            FROM items
            WHERE score >= 100
              AND status NOT IN ('dispatched', 'dismissed')
              AND datetime({ts_expr}) >= datetime('now', '-7 days')
            ORDER BY datetime({ts_expr}) DESC
            LIMIT 5"""
        ).fetchall()
        red_alerts = {
            "count": int((red_cnt_row["cnt"] if red_cnt_row else 0) or 0),
            "items": [
                {
                    "uid": r["uid"],
                    "place": r["place"] or "COAHUILA",
                    "score": int(r["score"] or 100),
                    "axis": r["axis"] or "Estatal",
                    "source": r["source"] or "",
                    "title": _clean_html_text(r["title"] or ""),
                    "url": r["url"] or "",
                    "published_at": r["published_at"] or "",
                    "criteria": json.loads(r["criteria"] or "[]"),
                    "matched": json.loads(r["matched"] or "[]"),
                    "summary": _clean_html_text(r["summary"] or "")[:400],
                    "status": r["status"] or "detected",
                }
                for r in red_rows
            ],
        }

        try:
            pat_map = self.get_recurring_patterns_72h()
            recurring_top = sorted(
                (
                    {"key": k, **v}
                    for k, v in pat_map.items()
                ),
                key=lambda x: (x["bonus"], x["clusters"], x["sources"]),
                reverse=True,
            )[:6]
        except Exception:
            recurring_top = []

        return {
            "hotspots_24h": hotspots_24h,
            "national_cyber_campaigns": national_cyber_campaigns,
            "urgent_pending": urgent_pending,
            "red_alerts": red_alerts,
            "velocity_2h": velocity_2h,
            "spikes": self.detect_spikes(),
            "recurring_patterns_72h": recurring_top,
        }

    def prune(self, keep_days=10):
        self._run_write(
            lambda: self.c.execute(
                "DELETE FROM seen WHERE first_seen < datetime('now', ?)",
                (f"-{keep_days} days",),
            )
        )

    def prune_items(self, max_age_days=10) -> list[str]:
        """Delete items older than max_age_days and return their UIDs."""
        offset = f"-{int(max_age_days)} days"
        def _op():
            rows = self.c.execute(
                """SELECT uid FROM items
                WHERE datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) < datetime('now', ?)""",
                (offset,),
            ).fetchall()
            uids = [r["uid"] for r in rows]
            if uids:
                self.c.execute(
                    """DELETE FROM items
                    WHERE datetime(CASE WHEN published_at != '' THEN published_at ELSE created_at END) < datetime('now', ?)""",
                    (offset,),
                )
            return uids
        return self._run_write(_op) or []

    def log_security_event(self, ip: str, method: str, path: str, code: int, reason: str):
        """Record a blocked/suspicious HTTP event and retain the newest 300 entries."""
        ts = datetime.now(timezone.utc).isoformat()
        with _DB_WRITE_LOCK:
            self.c.execute(
                "INSERT INTO security_events(ts, ip, method, path, code, reason) VALUES(?,?,?,?,?,?)",
                (
                    ts,
                    str(ip or "")[:64],
                    str(method or "")[:12],
                    str(path or "")[:160],
                    int(code),
                    str(reason or "")[:180],
                ),
            )
            self.c.execute(
                "DELETE FROM security_events WHERE id NOT IN (SELECT id FROM security_events ORDER BY id DESC LIMIT 300)"
            )
            self.c.commit()

    def list_security_events(self, limit: int = 40) -> list[dict]:
        rows = self.c.execute(
            "SELECT id, ts, ip, method, path, code, reason FROM security_events ORDER BY id DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
        return [dict(r) for r in rows]

    def security_summary(self) -> dict:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        row = self.c.execute(
            """SELECT
                COUNT(*) AS total_events,
                SUM(CASE WHEN code IN (401, 403, 413, 414, 429) AND ts >= ? THEN 1 ELSE 0 END) AS blocked_24h,
                MAX(ts) AS last_event_at
            FROM security_events""",
            (cutoff,),
        ).fetchone()
        return {
            "total_events": int((row["total_events"] or 0) if row else 0),
            "blocked_24h": int((row["blocked_24h"] or 0) if row else 0),
            "last_event_at": (row["last_event_at"] if row else None),
        }

    def add_suggested_source(
        self,
        url: str,
        normalized_url: str,
        name: str,
        platform: str,
        source_type: str = "pagina",
        category: str = "poblacional",
        municipality: str = "",
        submitted_by: str = "",
        submitted_ip: str = "",
        notes: str = "",
        rss_url: str = "",
    ) -> tuple[dict, bool]:
        """Insert a suggested source from a teammate; returns (row_dict, created)."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with _DB_WRITE_LOCK:
            try:
                cur = self.c.execute(
                    """INSERT INTO suggested_sources(
                        url, normalized_url, name, platform, source_type, category,
                        municipality, submitted_by, submitted_ip, notes, rss_url, status, created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?, 'pendiente', ?)""",
                    (
                        url,
                        normalized_url,
                        name,
                        platform,
                        source_type,
                        category,
                        municipality,
                        submitted_by,
                        submitted_ip,
                        notes,
                        rss_url,
                        now_iso,
                    ),
                )
                self.c.commit()
                row = self.c.execute(
                    "SELECT * FROM suggested_sources WHERE id=?",
                    (cur.lastrowid,),
                ).fetchone()
                return (dict(row) if row else {}), True
            except sqlite3.IntegrityError:
                row = self.c.execute(
                    "SELECT * FROM suggested_sources WHERE normalized_url=?",
                    (normalized_url,),
                ).fetchone()
                return (dict(row) if row else {}), False

    def list_suggested_sources(
        self, status: Optional[str] = None, limit: int = 200
    ) -> list[dict]:
        lim = max(1, min(int(limit), 500))
        if status and status in ("pendiente", "agregada", "descartada"):
            rows = self.c.execute(
                "SELECT * FROM suggested_sources WHERE status=? ORDER BY created_at DESC, id DESC LIMIT ?",
                (status, lim),
            ).fetchall()
        else:
            rows = self.c.execute(
                "SELECT * FROM suggested_sources ORDER BY CASE status WHEN 'pendiente' THEN 0 WHEN 'agregada' THEN 1 ELSE 2 END, created_at DESC, id DESC LIMIT ?",
                (lim,),
            ).fetchall()
        return [dict(r) for r in rows]

    def suggested_sources_counts(self) -> dict:
        rows = self.c.execute(
            "SELECT status, COUNT(*) AS c FROM suggested_sources GROUP BY status"
        ).fetchall()
        counts = {"pendiente": 0, "agregada": 0, "descartada": 0, "total": 0}
        for r in rows:
            st = (r["status"] or "").strip()
            cnt = int(r["c"] or 0)
            if st in counts:
                counts[st] = cnt
            counts["total"] += cnt
        return counts

    def count_pending_suggested_sources(self) -> int:
        row = self.c.execute(
            "SELECT COUNT(*) AS c FROM suggested_sources WHERE status='pendiente'"
        ).fetchone()
        return int((row["c"] or 0) if row else 0)

    def get_suggested_source(self, sug_id: int) -> Optional[dict]:
        row = self.c.execute(
            "SELECT * FROM suggested_sources WHERE id=?",
            (int(sug_id),),
        ).fetchone()
        return dict(row) if row else None

    def update_suggested_source_status(
        self, sug_id: int, status: str
    ) -> Optional[dict]:
        if status not in ("pendiente", "agregada", "descartada"):
            return None
        now_iso = datetime.now(timezone.utc).isoformat()
        with _DB_WRITE_LOCK:
            self.c.execute(
                "UPDATE suggested_sources SET status=?, reviewed_at=? WHERE id=?",
                (status, now_iso, int(sug_id)),
            )
            self.c.commit()
            row = self.c.execute(
                "SELECT * FROM suggested_sources WHERE id=?",
                (int(sug_id),),
            ).fetchone()
            return dict(row) if row else None

    def delete_suggested_source(self, sug_id: int) -> bool:
        with _DB_WRITE_LOCK:
            cur = self.c.execute(
                "DELETE FROM suggested_sources WHERE id=?",
                (int(sug_id),),
            )
            self.c.commit()
            return (cur.rowcount or 0) > 0

    def add_watch_term(
        self, term: str, notes: str = "", created_by: str = ""
    ) -> tuple[dict, bool]:
        """Insert a special shift watch term; returns (row_dict, created)."""
        clean_term = (term or "").strip()
        norm = _sql_norm(clean_term).strip()
        now_iso = datetime.now(timezone.utc).isoformat()
        with _DB_WRITE_LOCK:
            try:
                cur = self.c.execute(
                    """INSERT INTO watch_terms(
                        term, normalized_term, notes, created_by, active, created_at
                    ) VALUES(?,?,?,?,1,?)""",
                    (clean_term, norm, notes, created_by, now_iso),
                )
                self.c.commit()
                row = self.c.execute(
                    "SELECT * FROM watch_terms WHERE id=?",
                    (cur.lastrowid,),
                ).fetchone()
                return (dict(row) if row else {}), True
            except sqlite3.IntegrityError:
                row = self.c.execute(
                    "SELECT * FROM watch_terms WHERE normalized_term=?",
                    (norm,),
                ).fetchone()
                return (dict(row) if row else {}), False

    def list_watch_terms(self, only_active: bool = False) -> list[dict]:
        if only_active:
            rows = self.c.execute(
                "SELECT * FROM watch_terms WHERE active=1 ORDER BY id DESC"
            ).fetchall()
        else:
            rows = self.c.execute(
                "SELECT * FROM watch_terms ORDER BY active DESC, id DESC"
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["active"] = bool(d.get("active"))
            out.append(d)
        return out

    def count_active_watch_terms(self) -> int:
        row = self.c.execute(
            "SELECT COUNT(*) AS c FROM watch_terms WHERE active=1"
        ).fetchone()
        return int((row["c"] or 0) if row else 0)

    def toggle_watch_term(self, term_id: int) -> Optional[dict]:
        with _DB_WRITE_LOCK:
            row = self.c.execute(
                "SELECT active FROM watch_terms WHERE id=?",
                (int(term_id),),
            ).fetchone()
            if not row:
                return None
            next_val = 0 if int(row["active"] or 0) else 1
            self.c.execute(
                "UPDATE watch_terms SET active=? WHERE id=?",
                (next_val, int(term_id)),
            )
            self.c.commit()
            updated = self.c.execute(
                "SELECT * FROM watch_terms WHERE id=?",
                (int(term_id),),
            ).fetchone()
            if not updated:
                return None
            d = dict(updated)
            d["active"] = bool(d.get("active"))
            return d

    def delete_watch_term(self, term_id: int) -> bool:
        def _op():
            cur = self.c.execute(
                "DELETE FROM watch_terms WHERE id=?",
                (int(term_id),),
            )
            return (cur.rowcount or 0) > 0
        ok = bool(self._run_write(_op))
        if ok:
            invalidate_learning_caches(self._path)
        return ok

    def record_source_health_batch(self, records: list[dict]):
        """Upsert batch of live feed fetch telemetry into source_health."""
        if not records:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        params_list = []
        for rec in records:
            name = str(rec.get("source_name") or "").strip()
            if not name:
                continue
            url = str(rec.get("url") or "")[:400]
            ch = str(rec.get("channel") or "web")[:24]
            st = str(rec.get("status") or "error")[:16]
            err = str(rec.get("error") or "")[:160]
            cnt = int(rec.get("items_count") or 0)
            is_ok = st in ("ok", "empty")
            ok_flag = 1 if is_ok else 0
            params_list.append(
                (
                    name,
                    url,
                    ch,
                    now_iso,
                    now_iso if is_ok else "",
                    st,
                    "" if is_ok else err,
                    0 if is_ok else 1,
                    cnt,
                    ok_flag,
                    ok_flag,
                    ok_flag,
                    ok_flag,
                    ok_flag,
                )
            )
        if not params_list:
            return

        def _op():
            self.c.executemany(
                """INSERT INTO source_health(
                    source_name, url, channel, last_checked_at, last_ok_at,
                    last_status, last_error, consecutive_errors, last_items_count,
                    total_checks, total_ok
                ) VALUES(?,?,?,?,?,?,?,?,?,1,?)
                ON CONFLICT(source_name) DO UPDATE SET
                    url=excluded.url,
                    channel=excluded.channel,
                    last_checked_at=excluded.last_checked_at,
                    last_ok_at=CASE WHEN ? THEN excluded.last_checked_at ELSE source_health.last_ok_at END,
                    last_status=excluded.last_status,
                    last_error=CASE WHEN ? THEN '' ELSE excluded.last_error END,
                    consecutive_errors=CASE WHEN ? THEN 0 ELSE source_health.consecutive_errors + 1 END,
                    last_items_count=excluded.last_items_count,
                    total_checks=source_health.total_checks + 1,
                    total_ok=source_health.total_ok + CASE WHEN ? THEN 1 ELSE 0 END""",
                params_list,
            )

        self._run_write(_op)

    def list_source_health(self) -> dict[str, dict]:
        rows = self.c.execute("SELECT * FROM source_health").fetchall()
        return {r["source_name"]: dict(r) for r in rows}

    def source_item_activity(self) -> dict[str, dict]:
        ts_expr = "CASE WHEN published_at != '' THEN published_at ELSE created_at END"
        rows = self.c.execute(
            f"""SELECT
                source,
                COUNT(*) AS total_items,
                SUM(CASE WHEN datetime({ts_expr}) >= datetime('now', '-24 hours') THEN 1 ELSE 0 END) AS items_24h,
                MAX({ts_expr}) AS last_item_at
            FROM items
            GROUP BY source"""
        ).fetchall()
        return {
            r["source"]: {
                "total_items": int(r["total_items"] or 0),
                "items_24h": int(r["items_24h"] or 0),
                "last_item_at": r["last_item_at"] or "",
            }
            for r in rows
        }
