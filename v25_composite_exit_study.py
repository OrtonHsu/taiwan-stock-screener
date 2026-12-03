"""Composite exits from the same next-close single-rule outcomes.
Research only, no writes, no production changes. No parameter search.
"""
from __future__ import annotations
import argparse
import numpy as np
import pandas as pd
from v23_rs_research import prepare_prices
from v24_cross_period_validation import load_extended, partition_days
from v24_historical_study import run_study, HORIZONS
from v24_market_risk_study import market_metrics, exposure
from v25_exit_risk_study import exit_samples

METHOD="V2.1 original"
COMPONENTS={"stop5_or_ma20":("stop5","ma20"),
            "stop5_or_stress":("stop5","market_stress"),
            "stop5_ma20_or_stress":("stop5","ma20","market_stress")}
SINGLE=("hold","stop5","ma20","market_stress")
RULES=(*SINGLE,*COMPONENTS,"fixed5")
KEY=["date","method","market","code","horizon"]

def combine(samples):
    s=samples[samples.rule.isin(SINGLE)].copy()
    if s.duplicated(KEY+["rule"]).any():
        raise ValueError("duplicate outcome")
    result=[s]
    for name,parts in COMPONENTS.items():
        g=s[s.rule.isin(parts)].copy()
        valid=g.groupby(KEY)["held"].transform("count").eq(len(parts)) & g.groupby(KEY)["rule"].transform("size").eq(len(parts))
        # Earliest execution wins; component outcomes are causal on the same path.
        first=g[valid].sort_values(["held","rule"],kind="stable").drop_duplicates(KEY).copy()
        first["rule"]=name
        result.append(first)
    fixed=s[(s.rule=="hold")&(s.horizon==5)].copy()
    fixed["rule"]="fixed5"
    for h in HORIZONS:
        result.append(fixed.assign(horizon=h))
    return pd.concat(result,ignore_index=True)

def report(samples,counts,metrics,groups):
    risk=metrics.set_index("date").level
    records=[]
    for window,dates in groups.items():
        if window=="embargo" or not dates:
            continue
        ct=counts[(counts.method==METHOD)&counts.date.isin(dates)].set_index("date")
        for h in HORIZONS:
            g=samples[(samples.method==METHOD)&(samples.horizon==h)&samples.date.isin(dates)]
            d=g.groupby(["date","rule"]).agg(n=("net","size"),valid=("net","count"),net=("net","mean"),worst=("mdd","min"),held=("held","mean"))
            paired=[]
            for day,c in ct.iterrows():
                if c.rs_blocked:
                    continue
                if c.selected==0:
                    paired.append(day)
                elif day in d.index.get_level_values("date"):
                    a=d.loc[day].reindex(RULES)
                    if a.n.eq(c.selected).all() and a.valid.eq(c.selected).all():
                        paired.append(day)
            active=[day for day in paired if ct.loc[day,"selected"]>0]
            for gate in ("unfiltered","half_caution"):
                w={day:exposure(risk.get(day,"unknown"),False,gate) for day in active}
                invested=[day for day in active if w[day]>0]
                for rule in RULES:
                    nets=[d.loc[(day,rule),"net"]*w[day] if day in w else 0. for day in paired]
                    worst=[d.loc[(day,rule),"worst"]*w[day] if day in w else 0. for day in paired]
                    held=[d.loc[(day,rule),"held"] for day in invested]
                    records.append(dict(window=window,horizon=h,gate=gate,rule=rule,paired_days=len(paired),excluded_days=len(ct)-len(paired),invested_days=len(invested),mean_net=np.mean(nets) if nets else np.nan,worst_weighted_sample_mdd=min(worst,default=np.nan),mean_days_held=np.mean(held) if held else np.nan))
    out=pd.DataFrame(records)
    if out.empty:
        raise ValueError("no report")
    keys=["window","horizon","gate"]
    baseline=out[out.rule.eq("hold")][keys+["mean_net"]].rename(columns={"mean_net":"hold_net"})
    out=out.merge(baseline,on=keys,validate="many_to_one")
    out["delta_vs_hold_pp"]=out.mean_net-out.hold_net
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start",default="2026-03-02")
    p.add_argument("--asof",default="2026-12-03")
    p.add_argument("--csv")
    args=p.parse_args()
    raw=load_extended(args.start,args.asof,args.csv)
    clean,days=prepare_prices(raw,asof=args.asof)
    rows,counts=run_study(raw,asof=args.asof,max_signal_days=len(days))
    metrics=market_metrics(raw,asof=args.asof)
    groups=partition_days(days,counts.date.unique().tolist())
    samples=exit_samples(clean,days,rows[rows.method.eq(METHOD)],metrics)
    out=report(combine(samples),counts,metrics,groups)
    print("COMPOSITE_EXIT_RESEARCH_ONLY",len(days))
    for k,v in groups.items():
        print("WINDOW",k,len(v))
    print(out.to_string(index=False,float_format=lambda x:f"{x:.3f}"))
    print("OR exits use earliest next-close execution; 60 bps fixed cost; cash after exit; same historical samples previously inspected; no independent prospective proof; no portfolio return.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
