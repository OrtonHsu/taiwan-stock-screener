"""V2.5 exit research; no trading or database writes.

Entry = next complete close after signal. Exit triggers use only information
available at each close; execution proxy is the following complete close.
Maximum holding horizon is fixed. Cash earns zero after exit. No intraday
stop fills or guaranteed loss limits. Historical unadjusted close study.
"""
from __future__ import annotations
import argparse
import numpy as np
import pandas as pd
from v23_rs_research import prepare_prices
from v24_historical_study import run_study, HORIZONS
from v24_market_risk_study import market_metrics, exposure
from v24_cross_period_validation import load_extended, partition_days

RULES=("hold","stop3","stop5","stop8","ma10","ma20","trail5_after8","market_stress")
METHODS=("V2.1 original","V2.1 RS","趨勢延續")
GATES=("unfiltered","half_caution")

def evaluate_exit(path, ma10, ma20, risk, rule, *, cost_bps=60):
    """Return outcome, close drawdown, days held, early trigger.
    Require all horizon closes for paired comparison; no selective imputation.
    The horizon close is a scheduled exit, not a same-close stop fill.
    """
    p=np.asarray(path,dtype=float)
    a=np.asarray(ma10,dtype=float)
    b=np.asarray(ma20,dtype=float)
    if rule not in RULES or not np.isfinite(cost_bps) or cost_bps<0:
        raise ValueError("invalid exit rule or cost")
    if len(p)<2 or len(a)!=len(p) or len(b)!=len(p) or len(risk)!=len(p):
        raise ValueError("unaligned path")
    if not np.isfinite(p).all() or (p<=0).any():
        return np.nan,np.nan,np.nan,"missing"
    if not np.isfinite(a).all() or not np.isfinite(b).all() or (a<=0).any() or (b<=0).any() or any(x not in ("normal","caution","stress") for x in risk):
        return np.nan,np.nan,np.nan,"missing"
    peak=p[0]
    end=len(p)-1
    reason="horizon"
    # Do not evaluate an exit on the entry close; position starts at that close.
    for t in range(1,len(p)-1):
        peak=max(peak,p[t])
        ret=p[t]/p[0]-1
        dd=p[t]/peak-1
        trigger=(
            (rule in ("stop3","stop5","stop8") and ret<=-int(rule[4:])/100+1e-12)
            or (rule=="ma10" and p[t]<a[t])
            or (rule=="ma20" and p[t]<b[t])
            or (rule=="trail5_after8" and peak/p[0]-1>=.08-1e-12 and dd<=-.05+1e-12)
            or (rule=="market_stress" and risk[t]=="stress")
        )
        if trigger:
            end=t+1
            reason=rule
            break
    held=p[:end+1]
    net=(held[-1]/held[0]-1)*100-cost_bps/100
    mdd=(held/np.maximum.accumulate(held)-1).min()*100
    return net,mdd,end,reason

def exit_samples(clean,days,rows,metrics,*,cost_bps=60):
    matrix=clean.pivot(index=["market","code"],columns="date",values="close").reindex(columns=days)
    matrix=matrix.where(np.isfinite(matrix)&(matrix>0))
    ma10=matrix.T.rolling(10,min_periods=10).mean().T
    ma20=matrix.T.rolling(20,min_periods=20).mean().T
    risk=metrics.set_index("date").level.reindex(days).fillna("unknown").tolist()
    ix={d:i for i,d in enumerate(days)}
    result=[]
    for x in rows[rows.method.isin(METHODS)].itertuples(index=False):
        i=ix[x.date]+1
        sl=slice(i,i+x.horizon+1)
        key=(x.market,x.code)
        if key not in matrix.index:
            continue
        p=matrix.loc[key].to_numpy()[sl]
        a=ma10.loc[key].to_numpy()[sl]
        b=ma20.loc[key].to_numpy()[sl]
        for rule in RULES:
            net,mdd,held,reason=evaluate_exit(p,a,b,risk[sl],rule,cost_bps=cost_bps)
            result.append(dict(date=x.date,method=x.method,market=x.market,code=x.code,horizon=x.horizon,rule=rule,net=net,mdd=mdd,held=held,reason=reason))
    return pd.DataFrame(result,columns=["date","method","market","code","horizon","rule","net","mdd","held","reason"])

def summarize(samples,counts,metrics,groups):
    """Equal-weight names then days; same complete cohort set for every rule.
    Gate applied at signal close, no reinvestment or overlapping capital model.
    """
    results=[]
    risk=metrics.set_index("date")
    for window,dates in groups.items():
        if window=="embargo" or not dates:
            continue
        for method in METHODS:
            ct=counts[(counts.method==method)&counts.date.isin(dates)].set_index("date")
            for h in HORIZONS:
                g=samples[(samples.method==method)&(samples.horizon==h)&samples.date.isin(dates)]
                daily=g.groupby(["date","rule"]).agg(n=("net","size"),valid=("net","count"),net=("net","mean"),worst=("mdd","min"),held=("held","mean"),early=("held",lambda x:float((x<h).mean())))
                paired=[]
                for d,c in ct.iterrows():
                    if c.rs_blocked:
                        continue
                    if c.selected==0:
                        paired.append(d)
                        continue
                    if d not in daily.index.get_level_values("date"):
                        continue
                    a=daily.loc[d].reindex(RULES)
                    if a.n.eq(c.selected).all() and a.valid.eq(c.selected).all():
                        paired.append(d)
                active=[d for d in paired if ct.loc[d,"selected"]>0]
                for gate in GATES:
                    w={d:exposure(risk.loc[d,"level"],False,gate) if d in risk.index else exposure("unknown",False,gate) for d in active}
                    for rule in RULES:
                        net=[daily.loc[(d,rule),"net"]*w[d] if d in w else 0. for d in paired]
                        worst=[daily.loc[(d,rule),"worst"]*w[d] if d in w else 0. for d in paired]
                        invested=[d for d in active if w[d]>0]
                        mean=lambda z:float(np.mean(z)) if len(z) else np.nan
                        results.append(dict(window=window,method=method,horizon=h,gate=gate,rule=rule,paired_days=len(paired),excluded_days=len(ct)-len(paired),invested_days=len(invested),mean_net=mean(net),worst_cohort=min(net,default=np.nan),worst_weighted_sample_mdd=min(worst,default=np.nan),mean_days_held=mean([daily.loc[(d,rule),"held"] for d in invested]),early_exit_fraction=mean([daily.loc[(d,rule),"early"] for d in invested])))
    report=pd.DataFrame(results)
    if report.empty:
        return report
    keys=["window","method","horizon","gate"]
    base=report[report.rule.eq("hold")][keys+["mean_net"]].rename(columns={"mean_net":"hold_net"})
    report=report.merge(base,on=keys,validate="many_to_one")
    report["delta_vs_hold_pp"]=report.mean_net-report.hold_net
    return report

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
    samples=exit_samples(clean,days,rows,metrics)
    report=summarize(samples,counts,metrics,groups)
    print("EXIT_RESEARCH_ONLY",days[0],days[-1],"coverage_days",len(days))
    for k,v in groups.items():
        print("WINDOW",k,len(v))
    print(report.to_string(index=False,float_format=lambda x:f"{x:.3f}"))
    print("Trigger at close, exit next complete close; fixed 60 bps cost; no intraday fills; missing full paths excluded for ALL rules; no reinvestment; retrospective unadjusted prices, overlapping cohorts, not portfolio drawdown.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
