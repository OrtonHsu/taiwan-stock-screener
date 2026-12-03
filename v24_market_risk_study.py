"""Read-only risk overlay study. No production gating or threshold optimization."""
from __future__ import annotations
import argparse
from datetime import date
import numpy as np
import pandas as pd
from v23_rs_research import load_prices, MIN_TWSE, MIN_TPEX
from v24_historical_study import run_study, HORIZONS, METHODS

POLICIES = ("unfiltered", "block_stress", "half_caution", "block_confirmed_stress")
MARKETS = ("TWSE", "TPEX")

def market_metrics(raw, *, asof=None, min_twse=MIN_TWSE, min_tpex=MIN_TPEX):
    """Prior observed session only. Partial observed days break continuity.
    Breadth uses four-digit valid prices; ratio excludes unchanged names.
    No official-calendar or corporate-action validation is implied.
    """
    f=raw[["date","market","code","close","amount"]].copy()
    for c in ("date","market","code"):
        f[c]=f[c].astype(str).str.strip()
    if asof:
        f=f[f.date<=asof]
    f=f[f.market.isin(MARKETS)]
    if f.duplicated(["date","market","code"]).any():
        raise ValueError("duplicate quotes")
    if pd.to_datetime(f.date,format="%Y-%m-%d",errors="coerce").isna().any():
        raise ValueError("invalid date")
    f["close"]=pd.to_numeric(f.close,errors="coerce")
    f["amount"]=pd.to_numeric(f.amount,errors="coerce")
    prev=None
    prev_ratio=None
    turnovers=[]
    rows=[]
    for day,g in f.groupby("date",sort=True):
        counts=g.groupby("market").code.nunique()
        complete=counts.get("TWSE",0)>=min_twse and counts.get("TPEX",0)>=min_tpex
        g=g[g.code.str.fullmatch(r"[1-9][0-9]{3}") & np.isfinite(g.close) & (g.close>0)].set_index(["market","code"])
        total=float(g.amount.sum()) if len(g) and np.isfinite(g.amount).all() and (g.amount>=0).all() else np.nan
        vr=total/np.mean(turnovers[-20:]) if complete and len(turnovers)>=20 and np.isfinite(turnovers[-20:]).all() and np.mean(turnovers[-20:])>0 else np.nan
        ratios={}
        if complete and prev is not None:
            joined=g[["close"]].join(prev[["close"]],how="inner",lsuffix="_now",rsuffix="_prev")
            for market in MARKETS:
                j=joined[joined.index.get_level_values("market")==market]
                n=max(sum(g.index.get_level_values("market")==market),sum(prev.index.get_level_values("market")==market))
                up=int((j.close_now>j.close_prev).sum())
                down=int((j.close_now<j.close_prev).sum())
                if n and len(j)>=.9*n and up+down:
                    ratios[market]=up/(up+down)
        ratio=float(np.mean(list(ratios.values()))) if len(ratios)==2 else np.nan
        level="unknown" if not np.isfinite(ratio) else "stress" if ratio<.25 else "caution" if ratio<.40 else "normal"
        confirmed=bool(level=="stress" and ((prev_ratio is not None and prev_ratio<.40) or (np.isfinite(vr) and vr>=1.5)))
        rows.append(dict(date=day,twse_advance=ratios.get("TWSE",np.nan),tpex_advance=ratios.get("TPEX",np.nan),breadth=ratio,turnover_ratio=vr,level=level,confirmed_stress=confirmed))
        prev=g if complete else None
        prev_ratio=ratio if complete and np.isfinite(ratio) else None
        if complete:
            turnovers.append(total)
        else:
            turnovers=[]
    return pd.DataFrame(rows)

def exposure(level,confirmed,policy):
    if policy=="unfiltered":
        return 1.
    if level not in ("normal","caution","stress"):
        return 0.
    if policy=="block_stress":
        return 0. if level=="stress" else 1.
    if policy=="half_caution":
        return {"normal":1.,"caution":.5,"stress":0.}[level]
    if policy=="block_confirmed_stress":
        return 0. if confirmed else 1.
    raise ValueError("unknown policy")

def compare(rows,counts,metrics):
    """Paired cohort-day means; absent signals = cash, missing outcomes = unknown.
    Zero exposure = cash for gated policy, but all policies share the baseline
    observable cohort set to avoid selectively dropping losses.
    Overlapping cohorts are not a capital-constrained portfolio.
    """
    results=[]
    for method in METHODS[:-1]:
        ct=counts[counts.method.eq(method)].copy().merge(metrics[["date","level","confirmed_stress"]],on="date",how="left",validate="one_to_one")
        for h in HORIZONS:
            g=rows[rows.method.eq(method)&rows.horizon.eq(h)]
            daily=g.groupby("date").agg(n=("net","size"),valid=("net","count"),net=("net","mean"),worst_mdd=("mdd","min"))
            d=ct.merge(daily,left_on="date",right_index=True,how="left")
            no_signal=d.selected.eq(0)&~d.rs_blocked
            d.loc[no_signal,"net"]=0.
            d.loc[no_signal,"worst_mdd"]=0.
            complete=no_signal|(d.selected.gt(0)&d.n.eq(d.selected)&d.valid.eq(d.selected))
            d=d[complete].copy()
            for policy in POLICIES:
                w=pd.Series([exposure(l,bool(c) if pd.notna(c) else False,policy) for l,c in zip(d.level,d.confirmed_stress)],index=d.index,dtype=float)
                active=d.selected.gt(0)
                pnl=d.net*w
                results.append(dict(method=method,horizon=h,policy=policy,study_days=len(ct),paired_days=len(d),excluded_days=len(ct)-len(d),signal_days=int(active.sum()),blocked_signal_days=int((active&w.eq(0)).sum()),half_signal_days=int((active&w.eq(.5)).sum()),unknown_signal_days=int((active&~d.level.isin(["normal","caution","stress"])).sum()),mean_exposure_on_signals=w[active].mean(),mean_cohort_net_pct=pnl.mean(),worst_cohort_net_pct=pnl.min(),worst_weighted_sample_drawdown_proxy_pct=(d.worst_mdd*w).min()))
    return pd.DataFrame(results)

def main():
    p=argparse.ArgumentParser(description="V2.4 frozen risk gate comparison")
    src=p.add_mutually_exclusive_group()
    src.add_argument("--csv")
    src.add_argument("--sqlite")
    p.add_argument("--asof",default=date.today().isoformat())
    p.add_argument("--max-signal-days",type=int,default=30)
    args=p.parse_args()
    raw,source=load_prices(csv_path=args.csv,sqlite_path=args.sqlite,asof=args.asof)
    metrics=market_metrics(raw,asof=args.asof)
    rows,counts=run_study(raw,asof=args.asof,max_signal_days=args.max_signal_days)
    report=compare(rows,counts,metrics)
    print("RISK_RESEARCH_ONLY",source,"signal dates:",counts.date.min(),counts.date.max())
    print("Signal-date breadth status:")
    print(metrics[metrics.date.isin(counts.date)].level.value_counts().to_string())
    print(report.to_string(index=False,float_format=lambda x:f"{x:.3f}"))
    print("Same historical development window, NOT independent validation; missing cohorts excluded for all policies; cash=0; not portfolio drawdown. Foreign flows and index signals NOT used.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
