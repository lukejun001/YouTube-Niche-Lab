"""Official public metadata collection, with bounded pagination and raw evidence only."""
from datetime import datetime,timezone
from .sources import YouTube,SourceError
import re
from math import ceil

BATCH_SIZE = 50

def valid_ids(ids,pattern):
    ids=list(dict.fromkeys(ids))
    if not ids or any(not re.fullmatch(pattern,x) for x in ids): raise ValueError("Invalid IDs")
    return ids

def chunks(ids):
    for i in range(0, len(ids), BATCH_SIZE):
        yield ids[i:i+BATCH_SIZE]

class Market(YouTube):
    def __init__(self,key,transport=None,budget=100,unit_budget=300):
        super().__init__(key,**({"transport":transport} if transport else {}),budget=budget)
        self.units=0; self.unit_budget=unit_budget
    def call(self,endpoint,params):
        if endpoint!="search":
            if self.units>=self.unit_budget: raise SourceError("Non-search request budget exhausted")
            self.units+=1
        return super().call(endpoint,params)
    def channel_history(self,ids,pages=2):
        ids=valid_ids(ids,r"UC[A-Za-z0-9_-]{22}")
        if not 1<=pages<=100 or len(ids)>100: raise ValueError("Invalid history bounds")
        channels, errors, pending = [], [], []
        video_ids = {}
        budget_limited = False
        for batch in chunks(ids):
            if self.units >= self.unit_budget:
                budget_limited = True
                errors.append({"endpoint": "channels", "error": "Non-search request budget exhausted"})
                break
            channels.extend(self.call("channels", {"part": "snippet,statistics,contentDetails",
                                                    "id": ",".join(batch)}).get("items", []))
        for ch in channels:
            playlist = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            ch["sample_upload_ids"] = []
            ch["sample_truncated"] = True
            if playlist:
                pending.append((ch, playlist, None))
            else:
                errors.append({"channel": ch["id"], "error": "No uploads playlist"})

        # Give each channel one page before requesting deeper history.
        for _ in range(pages):
            next_round = []
            for ch, playlist, token in pending:
                # Reserve existing video batches plus one for up to 50 new IDs.
                reserved = ceil(len(video_ids) / BATCH_SIZE)
                if self.unit_budget - self.units < reserved + 2:
                    budget_limited = True
                    break
                params = {"part": "contentDetails", "playlistId": playlist, "maxResults": BATCH_SIZE}
                if token:
                    params["pageToken"] = token
                try:
                    response = self.call("playlistItems", params)
                except SourceError as exc:
                    errors.append({"channel": ch["id"], "error": str(exc)})
                    continue
                for item in response.get("items", []):
                    vid = item.get("contentDetails", {}).get("videoId")
                    if vid:
                        ch["sample_upload_ids"].append(vid)
                        video_ids[vid] = None
                token = response.get("nextPageToken")
                ch["sample_truncated"] = bool(token)
                if token:
                    next_round.append((ch, playlist, token))
            if budget_limited or not next_round:
                break
            pending = next_round

        videos = []
        for batch in chunks(list(video_ids)):
            try:
                response = self.call("videos", {
                    "part": "snippet,statistics,contentDetails,status,topicDetails",
                    "id": ",".join(batch),
                })
                videos.extend(response.get("items", []))
            except SourceError as exc:
                errors.append({"endpoint": "videos", "error": str(exc)})
                break
        return {
            "as_of": datetime.now(timezone.utc).isoformat(), "requested_channels": ids,
            "channels": channels, "videos": videos, "errors": errors,
            "units": self.units, "budget_limited": budget_limited,
            "scope": "raw public data; upload sample bounded per channel; missing is unknown",
        }

    def comments(self,video,pages=1,order="relevance"):
        valid_ids([video],r"[A-Za-z0-9_-]{11}")
        if not 1<=pages<=10 or order not in ("time","relevance"): raise ValueError("Invalid comment bounds")
        rows=[]; token=None
        for _ in range(pages):
            params={"part":"snippet","videoId":video,"maxResults":100,"textFormat":"plainText","order":order}
            if token: params["pageToken"]=token
            r=self.call("commentThreads",params)
            for item in r.get("items",[]):
                sn=item.get("snippet",{}); top=sn.get("topLevelComment",{}).get("snippet",{})
                rows.append({k:top[k] for k in ("textOriginal","textDisplay","likeCount","publishedAt","updatedAt") if k in top}|{"reply_count":sn.get("totalReplyCount")})
            token=r.get("nextPageToken")
            if not token: break
        return {"video":video,"as_of":datetime.now(timezone.utc).isoformat(),"comments":rows,"more_results":bool(token),"order":order}
