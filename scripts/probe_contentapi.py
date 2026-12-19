"""Bounded ContentAPI live benchmark; never log secrets or caption text."""

import json, os, time, urllib.request, urllib.parse, urllib.error

IDS = ("ICH2enMhwf0", "H233CxyjBi0", "dQw4w9WgXcQ", "0nHo9NSn8pA", "IUw5MjP59eY")
KEY = os.environ.get("CONTENTAPI", "")


def summary(data):
    # Handle either nested response or direct transcript payload.
    if not isinstance(data, dict):
        return {"valid": False, "shape": type(data).__name__}
    candidates = [data]
    for field in ("data", "result", "content"):
        if isinstance(data.get(field), dict):
            candidates.append(data[field])
    for obj in candidates:
        for field in ("transcript", "segments", "captions"):
            value = obj.get(field)
            if isinstance(value, dict):
                value = value.get("segments", value.get("text"))
            if isinstance(value, list) and value:
                texts = [s.get("text", "") for s in value if isinstance(s, dict)]
                if texts and all(isinstance(t, str) for t in texts):
                    return {
                        "valid": any(t.strip() for t in texts),
                        "segments": len(value),
                        "characters": sum(map(len, texts)),
                        "language": obj.get("language"),
                        "segment_fields": list(value[0]) if isinstance(value[0], dict) else [],
                        "timestamped": all(
                            isinstance(s, dict)
                            and any(k in s for k in ("start", "start_time", "startTime", "offset", "timestamp"))
                            for s in value
                        ),
                    }
            if isinstance(value, str) and value.strip():
                return {"valid": True, "characters": len(value), "timestamped": False, "language": obj.get("language")}
    return {
        "valid": False,
        "shape": {k: type(v).__name__ for k, v in data.items()},
        "nested_shapes": {k: list(v) for k, v in data.items() if isinstance(v, dict)},
    }


def probe(video):
    out = {"video": video}
    url = "https://api.getcontentapi.com/api/v1/youtube/transcript?" + urllib.parse.urlencode(
        {"url": "https://www.youtube.com/watch?v=" + video}
    )
    start = time.monotonic()
    try:
        # Do not follow redirects with a private API key.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(
            url, headers={"X-API-Key": KEY, "Accept": "application/json", "User-Agent": "NicheLab/0.3"}
        )
        with opener.open(req, timeout=25) as r:
            out["http"] = r.status
            out["limits"] = {
                k: v
                for k, v in r.headers.items()
                if ("ratelimit" in k.lower() or "quota" in k.lower() or "remaining" in k.lower()) and len(v) < 80
            }
            out.update(summary(json.load(r)))
    except urllib.error.HTTPError as e:
        out["http"] = e.code
        try:
            data = json.load(e)
            err = data.get("error", {})
            code = err.get("code") if isinstance(err, dict) else data.get("code")
            if isinstance(code, str) and code.replace("_", "").replace("-", "").isalnum() and len(code) < 80:
                out["error_code"] = code
            out["error_fields"] = list(data) if isinstance(data, dict) else []
        except (ValueError, AttributeError):
            pass
    except (OSError, ValueError) as e:
        out["error_type"] = type(e).__name__
    out["elapsed_seconds"] = round(time.monotonic() - start, 2)
    print("CONTENT_PROBE " + json.dumps(out), flush=True)
    return out


if __name__ == "__main__":
    if not KEY:
        raise SystemExit("CONTENTAPI secret missing")
    rows = []
    for i, video in enumerate(IDS):
        if i:
            time.sleep(7)
        row = probe(video)
        rows.append(row)
        if row.get("http") in (401, 402, 403, 429) or row.get("error_type"):
            break
    print(
        "CONTENT_SUMMARY "
        + json.dumps(
            {
                "attempted": len(rows),
                "valid": sum(r.get("valid", False) for r in rows),
                "average_seconds": round(sum(r["elapsed_seconds"] for r in rows) / len(rows), 2),
            }
        )
    )
