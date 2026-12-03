"""Read-only report of frozen prospective cohorts; not a portfolio return."""
from __future__ import annotations
import os
import math
from collections import Counter,defaultdict
from statistics import mean
from v26_prospective_core import VERSION,ARMS

def key(p):
    return (p["signal_day"],p["market"],p["code"],p["arm"])

def summarize(snapshots):
    expected={}
    terminal={}
    days=set()
    gaps=set()
    for s in snapshots:
        if s["version"]!=VERSION or s["date"] in days:
            raise ValueError("ledger version mismatch or duplicate date")
        days.add(s["date"])
        gaps.update(s.get("missed_days",[]))
        n=s["candidate_count"]
        if len(s["new"])!=n*len(ARMS):
            raise ValueError("inconsistent candidate count")
        for p in s["new"]:
            k=key(p)
            if k in expected or p["signal_day"]!=s["date"]:
                raise ValueError("inconsistent frozen signal")
            expected[k]=p
        for p in s["finished"]:
            k=key(p)
            if k not in expected or k in terminal or p["status"] not in ("closed","cash","invalid"):
                raise ValueError("inconsistent terminal record")
            terminal[k]=p
    cohorts=defaultdict(list)
    for k in expected:
        cohorts[k[0]].append(k)
    states=Counter()
    daily=[]
    for day,keys in sorted(cohorts.items()):
        if any(terminal.get(k,{}).get("status")=="invalid" for k in keys):
            states["invalid"]+=1
            continue
        if any(k not in terminal for k in keys):
            states["pending"]+=1
            continue
        stats={}
        for arm in ARMS:
            positions=[terminal[k] for k in keys if k[-1]==arm]
            if len(positions)*len(ARMS)!=len(keys):
                raise ValueError("unpaired arm")
            nets=[]
            for p in positions:
                w=expected[key(p)]["weight"]
                if p["weight"]!=w or not math.isfinite(p["net"]):
                    raise ValueError("invalid outcome")
                nets.append(p["net"]*w)
            stats[arm]=mean(nets)
        daily.append(stats)
        states["complete"]+=1
    result={"version":VERSION,"recorded_days":len(days),"no_candidate_days":len(days)-len(cohorts),
            "missed_days":sorted(gaps),"completed_cohort_days":states["complete"],
            "pending_cohort_days":states["pending"],"invalid_cohort_days":states["invalid"],
            "mean_paired_cohort_net_pct":{a:mean([d[a] for d in daily]) if daily else None for a in ARMS}}
    return result

def main():
    import json
    import psycopg
    url=os.environ["DATABASE_URL"]
    with psycopg.connect(url,connect_timeout=20) as conn:
        with conn.transaction(),conn.cursor() as c:
            c.execute("SET TRANSACTION READ ONLY")
            c.execute("SELECT payload FROM stock_research.v26_daily_ledger WHERE strategy_version=%s ORDER BY asof_date",(VERSION,))
            rows=[r[0] for r in c.fetchall()]
    print("V26_PAIRED_RESEARCH_REPORT",json.dumps(summarize(rows),ensure_ascii=False))
    print("Equal-weight candidate and completed signal-day means; cash contributes zero; not portfolio PnL. Invalid and pending days excluded for all arms.")

if __name__=="__main__":
    main()
