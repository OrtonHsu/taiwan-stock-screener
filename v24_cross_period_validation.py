"""Frozen breadth hypotheses; retrospective validation, not prospective proof."""
from __future__ import annotations
import argparse
import os
from datetime import date
import numpy as np
import pandas as pd
from v23_rs_research import REQUIRED, prepare_prices
from v24_historical_study import run_study, HORIZONS, METHODS
from v24_market_risk_study import market_metrics, compare

DEVELOPMENT_START = "2026-09-17"
DEVELOPMENT_END = "2026-11-04"

def load_extended(start, end, csv_path=None):
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start>end:
        raise ValueError("invalid date range")
    if csv_path:
        f=pd.read_csv(csv_path,dtype={"date":str,"market":str,"code":str})
        return f[f.date.between(start,end)].copy()
    import psycopg
    url=os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL missing")
    with psycopg.connect(url,connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT date,market,code,name,close,volume,amount FROM public.prices WHERE date >= %s AND date <= %s AND market IN ('TWSE','TPEX') ORDER BY date,market,code",(start,end))
            return pd.DataFrame(cur.fetchall(),columns=REQUIRED)

def partition_days(days, signal_days, development_start=DEVELOPMENT_START,
                   development_end=DEVELOPMENT_END):
    """Earlier retrospective cohorts must mature strictly before development.
    Later cohorts must begin after the last development outcome matures.
    Purge based on the longest horizon, including next-close entry lag.
    """
    idx={d:i for i,d in enumerate(days)}
    dev=[d for d in signal_days if development_start<=d<=development_end]
    if not dev:
        raise ValueError("development window absent")
    last_dev_exit=idx[max(dev)]+1+max(HORIZONS)
    if last_dev_exit>=len(days):
        raise ValueError("immature development cohort")
    groups={"earlier_purged":[],"development":[],"later_purged":[],"embargo":[]}
    for d in sorted(set(signal_days)):
        i=idx[d]
        exit_i=i+1+max(HORIZONS)
        if exit_i>=len(days):
            raise ValueError("immature cohort")
        if development_start<=d<=development_end:
            key="development"
        elif d<development_start and days[exit_i]<development_start:
            key="earlier_purged"
        elif d>development_end and i>last_dev_exit:
            key="later_purged"
        else:
            key="embargo"
        groups[key].append(d)
    return groups

def controls(report):
    """Fixed 70% is an ex-ante comparator. Matched mean exposure is a
    retrospective diagnostic, not a deployable signal. Same paired days.
    """
    keys=["method","horizon"]
    base=report[report.policy.eq("unfiltered")][keys+["mean_cohort_net_pct"]].rename(columns={"mean_cohort_net_pct":"baseline"})
    out=report.merge(base,on=keys,how="left",validate="many_to_one")
    out["fixed70_net"]=.7*out.baseline
    out["matched_exposure_net"]=out.baseline*out.mean_exposure_on_signals
    out["timing_edge_pp"]=out.mean_cohort_net_pct-out.matched_exposure_net
    out["edge_vs_fixed70_pp"]=out.mean_cohort_net_pct-out.fixed70_net
    return out

def evaluate_windows(rows,counts,metrics,days):
    groups=partition_days(days,counts.date.unique().tolist())
    reports=[]
    for name,dates in groups.items():
        if name=="embargo" or not dates:
            continue
        report=controls(compare(rows[rows.date.isin(dates)],counts[counts.date.isin(dates)],metrics))
        report.insert(0,"window",name)
        reports.append(report)
    return pd.concat(reports,ignore_index=True),groups

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start",default="2026-03-02")
    p.add_argument("--asof",default="2026-12-03")
    p.add_argument("--csv")
    args=p.parse_args()
    raw=load_extended(args.start,args.asof,args.csv)
    _,days=prepare_prices(raw,asof=args.asof)
    rows,counts=run_study(raw,asof=args.asof,max_signal_days=len(days))
    metrics=market_metrics(raw,asof=args.asof)
    report,groups=evaluate_windows(rows,counts,metrics,days)
    print("CROSS_PERIOD_RESEARCH_ONLY",days[0],days[-1],"coverage_days",len(days))
    for name,dates in groups.items():
        print("WINDOW",name,len(dates),min(dates,default="-"),max(dates,default="-"))
        if dates:
            print(metrics[metrics.date.isin(dates)].level.value_counts().to_string())
    cols=["window","method","horizon","policy","paired_days","excluded_days","signal_days","mean_exposure_on_signals","mean_cohort_net_pct","fixed70_net","matched_exposure_net","timing_edge_pp","edge_vs_fixed70_pp","worst_weighted_sample_drawdown_proxy_pct"]
    print(report[cols].to_string(index=False,float_format=lambda x:f"{x:.3f}"))
    print("RETROSPECTIVE ONLY; purged earlier dates do not guarantee independent discovery; matched exposure is ex-post; overlapping signal cohorts are not a portfolio; unadjusted prices and coverage calendar.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
