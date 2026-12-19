"""Rate-aware, account-free primary transcript route plus optional existing free-plan fallback.
No raw captions are logged or stored unless explicitly requested for authorized use.
A persistent ledger counts attempts BEFORE sending; never rotate IPs or bypass throttles.
"""

import sqlite3, time, json, re, os, urllib.request, urllib.parse, urllib.error, math
from pathlib import Path

SPECS = {"fta": (20, 3600), "apitc": (20, 86400), "content": (500, 86400)}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, params, headers=None):
    req = urllib.request.Request(
        url + "?" + urllib.parse.urlencode(params),
        headers={"Accept": "application/json", "User-Agent": "NicheLab/0.4", **(headers or {})},
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=25) as r:
            return r.status, dict(r.headers), json.load(r)
    except urllib.error.HTTPError as e:
        try:
            body = json.load(e)
        except (ValueError, OSError):
            body = {}
        return e.code, dict(e.headers or {}), body
    except (OSError, ValueError):
        return 0, {}, {}


def normalize(data):
    if not isinstance(data, dict):
        return None
    candidates = [data] + [data[k] for k in ("data", "result", "content") if isinstance(data.get(k), dict)]
    for obj in candidates:
        for k in ("transcript", "segments", "captions", "text"):
            val = obj.get(k)
            if isinstance(val, dict):
                val = val.get("segments", val.get("text"))
            if (
                isinstance(val, list)
                and val
                and all(isinstance(s, dict) and isinstance(s.get("text"), str) for s in val)
            ):
                rows = []
                for s in val:
                    start = s.get("start", s.get("start_time", s.get("startTime")))
                    dur = s.get("duration")
                    if (
                        not isinstance(start, (int, float))
                        or isinstance(start, bool)
                        or not math.isfinite(start)
                        or start < 0
                        or not isinstance(dur, (int, float))
                        or isinstance(dur, bool)
                        or not math.isfinite(dur)
                        or dur < 0
                    ):
                        break
                    rows.append({"text": s["text"], "start": start, "duration": dur})
                else:
                    if any(s["text"].strip() for s in rows):
                        return {"language": obj.get("language", data.get("language")), "segments": rows}
            if isinstance(val, str) and val.strip():
                # Preserve provider's timestamped text rather than invent durations.
                stamps = re.findall(r"(?m)^\s*\[?(\d{1,3}:\d{2}(?::\d{2})?)\]?(?:\s|$)", val)
                return {
                    "language": obj.get("language", data.get("language")),
                    "text": val,
                    "timestamp_lines": len(stamps),
                }
    return None


class Ledger:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=20)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS attempts(provider TEXT, ts REAL); CREATE TABLE IF NOT EXISTS blocks(provider TEXT PRIMARY KEY, until REAL); CREATE TABLE IF NOT EXISTS queue(video TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'pending', checked REAL, provider TEXT, detail TEXT);"
        )

    def reserve(self, p, now=None):
        now = time.time() if now is None else now
        cap, window = SPECS[p]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            block = self.db.execute("SELECT until FROM blocks WHERE provider=?", (p,)).fetchone()
            if block and block[0] > now:
                return False
            self.db.execute("DELETE FROM attempts WHERE ts<?", (now - 31 * 86400,))
            count = self.db.execute(
                "SELECT count(*) FROM attempts WHERE provider=? AND ts>?", (p, now - window)
            ).fetchone()[0]
            if count >= cap:
                return False
            if p == "content":
                recent = self.db.execute(
                    "SELECT count(*) FROM attempts WHERE provider=? AND ts>?", (p, now - 60)
                ).fetchone()[0]
                if recent >= 10:
                    return False
                monthly = self.db.execute(
                    "SELECT count(*) FROM attempts WHERE provider=? AND ts>?", (p, now - 31 * 86400)
                ).fetchone()[0]
                if monthly >= 5000:
                    return False
            self.db.execute("INSERT INTO attempts VALUES (?,?)", (p, now))
            return True
        finally:
            self.db.commit()

    def block(self, p, until):
        with self.db:
            self.db.execute(
                "INSERT INTO blocks VALUES (?,?) ON CONFLICT(provider) DO UPDATE SET until=max(until,excluded.until)",
                (p, until),
            )

    def add(self, ids):
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{11}", x) for x in ids):
            raise ValueError("Invalid video ID")
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO queue(video) VALUES (?)", [(v,) for v in ids])

    def pending(self, limit):
        return [
            r[0]
            for r in self.db.execute("SELECT video FROM queue WHERE state='pending' ORDER BY rowid LIMIT ?", (limit,))
        ]

    def mark(self, v, state, p, detail):
        with self.db:
            self.db.execute(
                "UPDATE queue SET state=?,checked=?,provider=?,detail=? WHERE video=?",
                (state, time.time(), p, detail, v),
            )

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def fetch(provider, video, key="", transport=request):
    if provider == "fta":
        url = "https://api.freetranscriptapi.com/v1/transcript"
        params = {"video_url": video, "lang": "en"}
        headers = {}
    elif provider == "apitc":
        url = "https://apitoolcalls.com/api/transcript"
        params = {"url": video, "lang": "en"}
        headers = {}
    elif provider == "content":
        if not key:
            raise ValueError("CONTENTAPI missing")
        url = "https://api.getcontentapi.com/api/v1/youtube/transcript"
        params = {"url": "https://www.youtube.com/watch?v=" + video}
        headers = {"X-API-Key": key}
    else:
        raise ValueError("Unknown provider")
    code, headers, data = transport(url, params, headers)
    result = normalize(data) if code == 200 else None
    return code, {k.lower(): v for k, v in headers.items()}, result


def collect(ledger, ids, limit=20, providers=("fta", "apitc"), key="", transport=request, output=None):
    if not 1 <= limit <= 500 or not providers or any(p not in SPECS for p in providers):
        raise ValueError("Invalid collection bounds")
    ledger.add(ids)
    reports = []
    disabled = set()
    for video in ledger.pending(limit):
        attempts = []
        result = None
        chosen = None
        last = None
        for p in providers:
            if p in disabled or (p == "content" and not key):
                continue
            if not ledger.reserve(p):
                continue
            code, h, result = fetch(p, video, key, transport)
            attempts.append({"provider": p, "http": code, "valid": result is not None})
            last = code
            if code in (401, 402, 403, 429):
                disabled.add(p)
                now = time.time()
                try:
                    reset = float(h.get("x-ratelimit-reset", "0"))
                except ValueError:
                    reset = 0
                ledger.block(p, max(now + (3600 if p == "fta" else 86400), reset if now < reset < now + 172800 else 0))
            if result is not None:
                chosen = p
                break
        if result is not None:
            # Retain metadata about the retrieval; authorized optional content export only.
            seg = result.get("segments", [])
            info = {
                "video": video,
                "provider": chosen,
                "language": result.get("language"),
                "timestamped_segments": len(seg),
                "timestamp_lines": result.get("timestamp_lines"),
                "characters": sum(len(s["text"]) for s in seg) if seg else len(result.get("text", "")),
                "attempts": attempts,
            }
            if output is not None:
                output = Path(output)
                output.mkdir(parents=True, exist_ok=True)
                (output / (video + ".json")).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            ledger.mark(video, "complete", chosen, "retrieved")
            reports.append(info)
        else:
            reports.append({"video": video, "attempts": attempts, "status": "pending; retry only after allowed window"})
            if not attempts:
                break
    return reports
