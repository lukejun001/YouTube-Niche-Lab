"""Small anonymous live probe; no caption text persisted or printed."""

import json, time, urllib.request, urllib.parse, urllib.error

BASE = "https://api.freetranscriptapi.com/v1"
IDS = ("ICH2enMhwf0", "H233CxyjBi0", "dQw4w9WgXcQ", "0nHo9NSn8pA", "IUw5MjP59eY")


def probe(path, video=None):
    url = BASE + path
    if video:
        url += "?" + urllib.parse.urlencode({"video_url": video, "lang": "en"})
    start = time.monotonic()
    out = {"endpoint": path, "video": video}
    try:
        with urllib.request.urlopen(
            urllib.request.Request(
                url, headers={"Accept": "application/json", "User-Agent": "NicheLab/0.3 (API evaluation)"}
            ),
            timeout=15,
        ) as r:
            out["http"] = r.status
            out["limits"] = {
                k: r.headers.get(k)
                for k in ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
                if r.headers.get(k) is not None
            }
            data = json.load(r)
            if video:
                rows = data.get("transcript")
                if (
                    isinstance(rows, list)
                    and rows
                    and all(
                        isinstance(x, dict)
                        and isinstance(x.get("text"), str)
                        and isinstance(x.get("start"), (int, float))
                        and isinstance(x.get("duration"), (int, float))
                        for x in rows
                    )
                ):
                    out.update(
                        valid=True,
                        language=data.get("language"),
                        segments=len(rows),
                        characters=sum(len(x["text"]) for x in rows),
                        last_caption_seconds=round(max(x["start"] + x["duration"] for x in rows), 2),
                    )
                else:
                    out.update(valid=False, shape=list(data)[:12])
            else:
                out["service_status"] = data.get("status")
    except urllib.error.HTTPError as e:
        out["http"] = e.code
        try:
            out["error_code"] = json.load(e).get("error", {}).get("code")
        except (ValueError, AttributeError):
            pass
    except (OSError, ValueError) as e:
        out["error_type"] = type(e).__name__
    out["elapsed_seconds"] = round(time.monotonic() - start, 2)
    print("FTA_PROBE " + json.dumps(out), flush=True)
    return out


def main():
    probe("/health")
    results = []
    for video in IDS:
        result = probe("/transcript", video)
        results.append(result)
        if result.get("http") in (401, 402, 429):
            break
        time.sleep(1)
    print(
        "FTA_SUMMARY " + json.dumps({"attempted": len(results), "valid": sum(r.get("valid", False) for r in results)})
    )


if __name__ == "__main__":
    main()
