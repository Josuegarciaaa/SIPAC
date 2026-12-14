import hashlib
import json
import sqlite3
import threading
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from sources import clean_seo_noise, compute_content_fp, repair_patrol_headline


def _sql_norm(text) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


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


class Store:
    """SQLite persistence layer for deduplication, state, and collected patrol items."""

    def __init__(self, path="state.db"):
        self.c = sqlite3.connect(path, timeout=20.0, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        try:
            self.c.execute("PRAGMA busy_timeout=20000;")
        except sqlite3.OperationalError:
            pass
        self.c.create_function("norm_fold", 1, _sql_norm)
        norm_path = str(path)
        with _SCHEMA_INIT_LOCK:
            already_init = norm_path in _SCHEMA_INIT_DONE
        if already_init:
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
            ai_raw_score INTEGER DEFAULT NULL)"""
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
        ):
            try:
                self.c.execute(f"ALTER TABLE items ADD COLUMN {col_def}")
            except sqlite3.OperationalError:
                pass
        self.c.execute("UPDATE items SET ai_raw_score=score WHERE ai_evaluated=1 AND ai_raw_score IS NULL")
        self.c.execute("CREATE INDEX IF NOT EXISTS idx_items_source_fp ON items(source, content_fp)")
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
        self.c.commit()
        with _SCHEMA_INIT_LOCK:
            _SCHEMA_INIT_DONE.add(norm_path)

    @staticmethod
    def uid(*parts) -> str:
        return hashlib.sha256("|".join(parts).encode()).hexdigest()

    def seen(self, uid) -> bool:
        return (
            self.c.execute("SELECT 1 FROM seen WHERE uid=?", (uid,)).fetchone()
            is not None
        )

    def mark(self, uid, source):
        self.c.execute(
            "INSERT OR IGNORE INTO seen VALUES(?,?,?)",
            (uid, datetime.now(timezone.utc).isoformat(), source),
        )
        self.c.commit()

    def get_meta(self, k, default=None):
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def set_meta(self, k, v):
        self.c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
        self.c.commit()

    def save_item(self, item, channels=None, status="published"):
        now = datetime.now(timezone.utc).isoformat()
        pub_iso = parse_published_iso(item.published) or now
        tags_json = json.dumps([t for t in (item.tags or []) if t], ensure_ascii=False)
        channels_json = json.dumps(channels or [], ensure_ascii=False)
        matched_json = json.dumps([m for m in (getattr(item, "matched", None) or []) if m], ensure_ascii=False)
        criteria_json = json.dumps([c for c in (getattr(item, "criteria", None) or []) if c], ensure_ascii=False)
        scope_val = getattr(item, "scope", "") or ""
        fp = compute_content_fp(item.title, item.summary)
        breakdown_json = json.dumps(getattr(item, "breakdown", None) or {}, ensure_ascii=False)
        if len(fp) >= 18:
            existing = self.c.execute(
                "SELECT uid FROM items WHERE source=? AND content_fp=? LIMIT 1",
                (item.source, fp),
            ).fetchone()
            if existing and existing["uid"] != item.uid:
                item.uid = existing["uid"]
        self.c.execute(
            """INSERT INTO items(
                uid, source, title, url, summary, published,
                cvss, cve, ransomware, tags, score, channels, status, created_at,
                image, publisher, axis, place, matched, published_at,
                ai_reason, wa_brief, scope, criteria, content_fp, breakdown, ai_evaluated
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(uid) DO UPDATE SET
                title=excluded.title,
                url=excluded.url,
                summary=excluded.summary,
                published=excluded.published,
                published_at=excluded.published_at,
                publisher=excluded.publisher,
                matched=excluded.matched,
                content_fp=excluded.content_fp,
                score=CASE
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
                END""",
            (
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
                now,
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
            ),
        )
        self.c.commit()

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
    ):
        raw_val = int(raw_ai_score if raw_ai_score is not None else score)
        criteria_json = json.dumps([c for c in (criteria or []) if c], ensure_ascii=False)
        if breakdown is not None:
            breakdown_json = json.dumps(breakdown, ensure_ascii=False)
            self.c.execute(
                """UPDATE items
                SET score=?, ai_raw_score=?, axis=?, place=?, ai_reason=?, wa_brief=?, scope=?, criteria=?, breakdown=?, ai_evaluated=1
                WHERE uid=?""",
                (int(score), raw_val, axis, place, reason, wa_brief, scope or "", criteria_json, breakdown_json, uid),
            )
        else:
            self.c.execute(
                """UPDATE items
                SET score=?, ai_raw_score=?, axis=?, place=?, ai_reason=?, wa_brief=?, scope=?, criteria=?, ai_evaluated=1
                WHERE uid=?""",
                (int(score), raw_val, axis, place, reason, wa_brief, scope or "", criteria_json, uid),
            )
        self.c.commit()

    def update_item_status(self, uid: str, status: str) -> bool:
        """Persist patrol workflow state ('detected', 'reviewed', 'dispatched', 'published')."""
        if status not in ("detected", "reviewed", "dispatched", "published"):
            return False
        cur = self.c.execute("UPDATE items SET status=? WHERE uid=?", (status, uid))
        self.c.commit()
        return cur.rowcount > 0

    def deduplicate_and_repair(self) -> dict:
        """Clean SEO footers, repair stub/hashtag headlines, backfill content_fp, and remove pfbid duplicates."""
        rows = self.c.execute(
            "SELECT uid, source, title, summary, status, ai_evaluated, score, published_at, content_fp FROM items"
        ).fetchall()
        repaired = 0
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
                self.c.execute(
                    "UPDATE items SET title=?, summary=?, content_fp=? WHERE uid=?",
                    (new_t, new_s, fp, d["uid"]),
                )
                repaired += 1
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
                self.c.execute("DELETE FROM items WHERE uid=?", (loser["uid"],))

        if repaired or removed_uids:
            self.c.commit()
        return {"repaired": repaired, "removed_uids": removed_uids}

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
            clauses.append("status NOT IN ('dispatched', 'reviewed', 'published')")
        elif status:
            clauses.append("status = ?")
            params.append(status)
        if axis:
            clauses.append("axis = ?")
            params.append(axis)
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
            like = f"%{_sql_norm(q.strip())}%"
            clauses.append(
                "(norm_fold(title) LIKE ? OR norm_fold(summary) LIKE ? OR norm_fold(source) LIKE ? "
                "OR norm_fold(ai_reason) LIKE ? OR norm_fold(tags) LIKE ? OR norm_fold(matched) LIKE ? "
                "OR norm_fold(publisher) LIKE ? OR norm_fold(place) LIKE ? "
                "OR norm_fold(scope) LIKE ? OR norm_fold(criteria) LIKE ?)"
            )
            params.extend([like] * 10)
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
            order_by = f"substr({ts_expr}, 1, 10) DESC, score DESC, {ts_expr} DESC"
        params.append(int(limit))
        rows = self.c.execute(
            f"SELECT * FROM items WHERE {where} ORDER BY {order_by} LIMIT ?",
            params,
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["ransomware"] = bool(d["ransomware"])
            d["tags"] = json.loads(d["tags"] or "[]")
            d["channels"] = json.loads(d["channels"] or "[]")
            d["matched"] = json.loads(d.get("matched") or "[]")
            d["scope"] = d.get("scope") or ""
            d["criteria"] = json.loads(d.get("criteria") or "[]")
            try:
                d["breakdown"] = json.loads(d.get("breakdown") or "{}")
            except Exception:
                d["breakdown"] = {}
            d["ai_evaluated"] = bool(d.get("ai_evaluated"))
            out.append(d)
        return out

    def stats(self):
        row = self.c.execute(
            """SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status='published' THEN 1 ELSE 0 END) AS published,
                SUM(CASE WHEN status='dispatched' THEN 1 ELSE 0 END) AS dispatched_count,
                SUM(CASE WHEN status IN ('reviewed', 'dispatched') THEN 1 ELSE 0 END) AS reviewed_count,
                SUM(CASE WHEN image != '' AND image IS NOT NULL THEN 1 ELSE 0 END) AS with_image,
                SUM(CASE WHEN score >= 85 THEN 1 ELSE 0 END) AS critical_count,
                SUM(CASE WHEN score >= 68 THEN 1 ELSE 0 END) AS high_impact,
                SUM(CASE WHEN score >= 68 AND score < 85 THEN 1 ELSE 0 END) AS tier_alto,
                SUM(CASE WHEN score >= 45 AND score < 68 THEN 1 ELSE 0 END) AS tier_medio,
                SUM(CASE WHEN score >= 22 AND score < 45 THEN 1 ELSE 0 END) AS tier_bajo,
                SUM(CASE WHEN score < 22 THEN 1 ELSE 0 END) AS tier_minimo,
                SUM(CASE WHEN scope IN ('Masivo', 'Colectivo') THEN 1 ELSE 0 END) AS collective_count,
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
        for r in self.c.execute("SELECT matched FROM items"):
            for m in json.loads(r["matched"] or "[]"):
                if m:
                    topic_counts[m] += 1

        crit_cnt = row["critical_count"] or 0
        return {
            "total": row["total"] or 0,
            "published": row["published"] or 0,
            "dispatched_count": row["dispatched_count"] or 0,
            "reviewed_count": row["reviewed_count"] or 0,
            "with_image": row["with_image"] or 0,
            "critical_count": crit_cnt,
            "high_impact": row["high_impact"] or 0,
            "collective_count": row["collective_count"] or 0,
            "tier_counts": {
                "critico": crit_cnt,
                "alto": row["tier_alto"] or 0,
                "medio": row["tier_medio"] or 0,
                "bajo": row["tier_bajo"] or 0,
                "minimo": row["tier_minimo"] or 0,
            },
            "ai_evaluated_count": row["ai_evaluated_count"] or 0,
            "avg_score": float(row["avg_score"] or 0.0),
            "by_source": [{"source": r["source"], "count": r["count"]} for r in by_source_rows],
            "by_axis": [{"axis": r["axis"], "count": r["count"]} for r in by_axis_rows],
            "by_place": [{"place": r["place"], "count": r["count"]} for r in by_place_rows],
            "by_scope": [{"scope": r["scope"], "count": r["count"]} for r in by_scope_rows],
            "top_topics": [
                {"topic": k, "count": v} for k, v in topic_counts.most_common(16)
            ],
        }

    def prune(self, keep_days=10):
        self.c.execute(
            "DELETE FROM seen WHERE first_seen < datetime('now', ?)",
            (f"-{keep_days} days",),
        )
        self.c.commit()

    def prune_items(self, max_age_days=10) -> list[str]:
        """Delete items older than max_age_days and return their UIDs."""
        offset = f"-{int(max_age_days)} days"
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
            self.c.commit()
        return uids

    def log_security_event(self, ip: str, method: str, path: str, code: int, reason: str):
        """Record a blocked/suspicious HTTP event and retain the newest 300 entries."""
        ts = datetime.now(timezone.utc).isoformat()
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
