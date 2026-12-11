import argparse, csv, html, json, os, sys
from dataclasses import asdict
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlencode
from .catalog import seed_catalog, SUBJECTS
from .sources import Wikimedia, HackerNews, YouTube, SourceError
from .rank import score, load_reviews, FIELDS
from .screen import subject_screen, review_packet
from .youtube_batch import run_batch
from .scout import scout,write_scout,diagnostics
from .concepts import concepts

def write_html(report,path):
    e=lambda v:html.escape(str(v if v is not None else "Unknown"),quote=True)
    subjects=[]
    for s in report.get("subject_screen",[]):
        subjects.append("<tr>"+"".join("<td>"+e(s[k])+"</td>" for k in ("subject","recent_daily","prior_daily","momentum","hn_recent_stories","status"))+"</tr>")
    overview="<h2>Subject interest (not niche ranking)</h2><p>Momentum is fractional change; HN is tech-biased. No values are imputed.</p><table><tr><th>Subject</th><th>Recent daily Wiki views</th><th>Prior daily Wiki views</th><th>Momentum</th><th>Recent HN stories</th><th>Status</th></tr>"+"".join(subjects)+"</table><h2>Hypotheses</h2>"
    rows=[]
    for r in report["niches"]:
        links=" · ".join('<a href="'+e(url)+'">'+e(name)+'</a>' for name,url in r["links"].items())
        rows.append("<tr>"+"".join("<td>"+e(r[k])+"</td>" for k in ("subject","format","status","opportunity_score","advantage","pilot"))+"<td>"+links+"</td></tr>")
    path.write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Niche Lab</title><style>body{font:15px system-ui;margin:24px}table{border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}th{background:#eee}</style><h1>Niche Lab</h1><p>Demand proxies are not YouTube demand; unknown is not zero. Scores are provisional evidence-backed reviews.</p><pre>'+e(json.dumps(report["coverage"],indent=2))+'</pre>'+overview+'<table><tr><th>Subject</th><th>Format</th><th>Status</th><th>Score</th><th>Advantage</th><th>Pilot</th><th>Research</th></tr>'+"".join(rows)+"</table>",encoding="utf-8")

def main(argv=None):
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="command",required=True)
    g=sub.add_parser("generate"); g.add_argument("--out",default="output/catalog.json")
    r=sub.add_parser("research"); r.add_argument("--out",default="output"); r.add_argument("--subjects",type=int,default=8); r.add_argument("--subject",action="append",default=[]); r.add_argument("--reviews"); r.add_argument("--hn",action="store_true")
    y=sub.add_parser("youtube"); y.add_argument("query"); y.add_argument("--days",type=int,default=90); y.add_argument("--pages",type=int,default=1); y.add_argument("--budget",type=int,default=5)
    b=sub.add_parser("youtube-batch"); b.add_argument("--subject",action="append",required=True); b.add_argument("--days",type=int,default=30); b.add_argument("--budget",type=int,default=8)
    c=sub.add_parser("concepts")
    s=sub.add_parser("scout"); s.add_argument("--limit",type=int,default=12); s.add_argument("--offset",type=int,default=0); s.add_argument("--budget",type=int,default=24); s.add_argument("--days",type=int,default=90); s.add_argument("--extra",type=int,default=6); s.add_argument("--out",default="ephemeral")
    a=p.parse_args(argv); catalog=seed_catalog()
    if a.command=="concepts":
        print(json.dumps(concepts(),indent=2)); return 0
    if a.command=="scout":
        try: report=scout(YouTube(os.getenv("YOUTUBE_API_KEY"),budget=a.budget),a.limit,a.offset,a.days,extra=a.extra)
        except (SourceError,ValueError) as exc: print(str(exc),file=sys.stderr); return 2
        out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
        (out/"scout.json").write_text(json.dumps(report,indent=2),encoding="utf-8"); write_scout(report,out/"scout.html")
        d=diagnostics(report); print(json.dumps(d,indent=2))
        return 0 if d["successful_queries"]==d["planned_queries"] else 2
    if a.command=="youtube-batch":
        try:
            result=run_batch(YouTube(os.getenv("YOUTUBE_API_KEY"),budget=a.budget),a.subject,a.days)
        except (ValueError,SourceError) as exc: print(str(exc),file=sys.stderr); return 2
        print(json.dumps(result,indent=2))
        return 0 if result["successful_queries"]==result["planned"] and result["successful_queries"]>0 else 2
    if a.command=="generate":
        target=Path(a.out); target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps([asdict(n) for n in catalog],indent=2)); print(f"{len(catalog)} hypotheses"); return 0
    if a.command=="youtube":
        try: result=YouTube(os.getenv("YOUTUBE_API_KEY"),budget=a.budget).search(a.query,a.days,a.pages)
        except (ValueError,SourceError) as exc: print(str(exc),file=sys.stderr); return 2
        print(json.dumps(result,indent=2)); return 0
    if not 1<=a.subjects<=len(SUBJECTS): p.error("Invalid subject count")
    selected=list(dict.fromkeys(n.subject for n in catalog if not a.subject or n.subject in a.subject))[:a.subjects]
    if not selected or set(a.subject)-set(n.subject for n in catalog): p.error("Unknown subject")
    reviews=load_reviews(a.reviews)
    if set(reviews)-set(n.id for n in catalog): p.error("Unknown review ID")
    evidence={}; failures={}
    sources=[("wikimedia",Wikimedia())]+([("hn",HackerNews())] if a.hn else [])
    for subject in selected:
        n=next(n for n in catalog if n.subject==subject)
        evidence[subject]={}
        for name,source in sources:
            try: evidence[subject][name]=source.collect(n.article if name=="wikimedia" else subject)
            except SourceError as exc: failures.setdefault(subject,{})[name]=str(exc)
    coverage={name:{"attempted":len(selected),"successful":sum(name in v for v in evidence.values())} for name,_ in sources}
    rows=[]
    for n in catalog:
        if n.subject not in selected: continue
        links={"YouTube": "https://www.youtube.com/results?"+urlencode({"search_query":n.query}),"Trends":"https://trends.google.com/trends/explore?"+urlencode({"date":"today 3-m","gprop":"youtube","q":n.query})}
        for i,q in enumerate(n.alternatives,1): links[f"Alternative {i}"]="https://www.youtube.com/results?"+urlencode({"search_query":q})
        rows.append({**asdict(n),**score(reviews.get(n.id)),"links":links})
    rows.sort(key=lambda r:(r["opportunity_score"] is not None,r["opportunity_score"] or 0),reverse=True)
    report={"as_of":datetime.now(timezone.utc).isoformat(),"coverage":coverage,"evidence":evidence,"errors":failures,"subject_screen":subject_screen(evidence),"niches":rows}
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    (out/"report.json").write_text(json.dumps(report,indent=2)); write_html(report,out/"report.html")
    (out/"review-packet.json").write_text(json.dumps(review_packet(rows,evidence),indent=2))
    with (out/"review-template.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["id",*FIELDS,"evidence"]); w.writeheader(); w.writerows({"id":r["id"]} for r in rows)
    print(json.dumps(coverage)); print(f"{len(rows)} hypotheses; {sum(r['opportunity_score'] is not None for r in rows)} reviewed; report: {out}/report.html")
    return 0 if any(c["successful"] for c in coverage.values()) else 2
if __name__=="__main__": raise SystemExit(main())
