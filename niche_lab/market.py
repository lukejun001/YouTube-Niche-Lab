"""Official public metadata collection, with bounded pagination and raw evidence only."""

from datetime import datetime, timezone
from .sources import YouTube, SourceError
import re


def valid_ids(ids, pattern):
    ids = list(dict.fromkeys(ids))
    if not ids or any(not re.fullmatch(pattern, x) for x in ids):
        raise ValueError("Invalid IDs")
    return ids


def chunks(ids):
    for i in range(0, len(ids), 50):
        yield ids[i : i + 50]


class Market(YouTube):
    def __init__(self, key, transport=None, budget=100, unit_budget=300):
        super().__init__(key, **({"transport": transport} if transport else {}), budget=budget)
        self.units = 0
        self.unit_budget = unit_budget

    def call(self, endpoint, params):
        if endpoint != "search":
            if self.units >= self.unit_budget:
                raise SourceError("Non-search request budget exhausted")
            self.units += 1
        return super().call(endpoint, params)

    def channel_history(self, ids, pages=2):
        ids = valid_ids(ids, r"UC[A-Za-z0-9_-]{22}")
        if not 1 <= pages <= 100 or len(ids) > 100:
            raise ValueError("Invalid history bounds")
        channels = []
        errors = []
        video_ids = []
        for batch in chunks(ids):
            channels.extend(
                self.call("channels", {"part": "snippet,statistics,contentDetails", "id": ",".join(batch)}).get(
                    "items", []
                )
            )
        for ch in channels:
            playlist = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            ch["sample_upload_ids"] = []
            ch["sample_truncated"] = False
            if not playlist:
                errors.append({"channel": ch["id"], "error": "No uploads playlist"})
                continue
            token = None
            try:
                for _ in range(pages):
                    params = {"part": "contentDetails", "playlistId": playlist, "maxResults": 50}
                    if token:
                        params["pageToken"] = token
                    r = self.call("playlistItems", params)
                    found = [x.get("contentDetails", {}).get("videoId") for x in r.get("items", [])]
                    found = [v for v in found if v]
                    ch["sample_upload_ids"].extend(found)
                    video_ids.extend(found)
                    token = r.get("nextPageToken")
                    if not token:
                        break
                ch["sample_truncated"] = bool(token)
            except SourceError as e:
                errors.append({"channel": ch["id"], "error": str(e)})
                ch["sample_truncated"] = True
        videos = []
        for batch in chunks(list(dict.fromkeys(video_ids))):
            try:
                videos.extend(
                    self.call(
                        "videos",
                        {"part": "snippet,statistics,contentDetails,status,topicDetails", "id": ",".join(batch)},
                    ).get("items", [])
                )
            except SourceError as e:
                errors.append({"endpoint": "videos", "error": str(e)})
                break
        return {
            "as_of": datetime.now(timezone.utc).isoformat(),
            "requested_channels": ids,
            "channels": channels,
            "videos": videos,
            "errors": errors,
            "units": self.units,
            "scope": "raw public data; upload sample bounded per channel; missing is unknown",
        }

    def comments(self, video, pages=1, order="relevance"):
        valid_ids([video], r"[A-Za-z0-9_-]{11}")
        if not 1 <= pages <= 10 or order not in ("time", "relevance"):
            raise ValueError("Invalid comment bounds")
        rows = []
        token = None
        for _ in range(pages):
            params = {"part": "snippet", "videoId": video, "maxResults": 100, "textFormat": "plainText", "order": order}
            if token:
                params["pageToken"] = token
            r = self.call("commentThreads", params)
            for item in r.get("items", []):
                sn = item.get("snippet", {})
                top = sn.get("topLevelComment", {}).get("snippet", {})
                rows.append(
                    {
                        k: top[k]
                        for k in ("textOriginal", "textDisplay", "likeCount", "publishedAt", "updatedAt")
                        if k in top
                    }
                    | {"reply_count": sn.get("totalReplyCount")}
                )
            token = r.get("nextPageToken")
            if not token:
                break
        return {
            "video": video,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "comments": rows,
            "more_results": bool(token),
            "order": order,
        }
