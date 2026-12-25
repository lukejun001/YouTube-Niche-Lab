"""CLI for bounded collection, independent of any LLM provider."""
import argparse,json,os
from pathlib import Path
from .market import Market
from .transcripts import Ledger,collect
from .frames import extract
from .sources import SourceError

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    h=sub.add_parser("history"); h.add_argument("channels",nargs="+"); h.add_argument("--pages",type=int,default=2); h.add_argument("--units",type=int,default=300); h.add_argument("--out",default="ephemeral/history.json")
    c=sub.add_parser("comments"); c.add_argument("video"); c.add_argument("--pages",type=int,default=1); c.add_argument("--out",default="ephemeral/comments.json"); c.add_argument("--order",choices=("time","relevance"),default="relevance")
    t=sub.add_parser("transcripts"); t.add_argument("videos",nargs="*"); t.add_argument("--db",default="state/queue.sqlite"); t.add_argument("--limit",type=int,default=20); t.add_argument("--providers",default="fta,apitc"); t.add_argument("--authorized-export",help="Only when you have rights to retain captions; keep outside git")
    f=sub.add_parser("frames"); f.add_argument("source"); f.add_argument("--out",default="ephemeral/frames"); f.add_argument("--count",type=int,default=12)
    a=p.parse_args()
    if a.cmd=="transcripts":
        with Ledger(a.db) as ledger:
            r=collect(ledger,a.videos,a.limit,tuple(a.providers.split(",")),os.getenv("CONTENTAPI",""),output=a.authorized_export)
        print(json.dumps(r,indent=2)); return
    if a.cmd=="frames": print(json.dumps(extract(a.source,a.out,a.count),indent=2)); return
    m=Market(os.getenv("YOUTUBE_API_KEY"),unit_budget=getattr(a,"units",300))
    r=m.channel_history(a.channels,a.pages) if a.cmd=="history" else m.comments(a.video,a.pages,a.order)
    path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(r,indent=2),encoding="utf-8")
    summary = {
        "output": str(path), "units": m.units, "errors": r.get("errors", []),
        "channels": len(r.get("channels", [])), "videos": len(r.get("videos", [])),
        "comments": len(r.get("comments", [])),
    }
    if a.cmd == "history":
        summary["budget_limited"] = r["budget_limited"]
    print(json.dumps(summary))
if __name__=="__main__": main()
