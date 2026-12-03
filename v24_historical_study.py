"""Chronological close-to-close signal study. No orders, DB writes or tuning.

Entry proxy = next complete session close, exit = h sessions after entry.
Missing stock prices are not imputed. No assumption of executable fills.
"""
from __future__ import annotations
import argparse
from datetime import date
import numpy as np
import pandas as pd
from v23_rs_research import load_prices, prepare_prices, compute_rs, MIN_TWSE, MIN_TPEX
from v24_trend_early_research import research, MIN_DAYS, MIN_TURNOVER
from entry_timing import evaluate_entry_timing
from trend_following import plan_trend_entries

HORIZONS = (5, 10, 20)
STAGES = ("趨勢醞釀", "趨勢啟動", "趨勢延續")
METHODS = ("V2.1 original", "V2.1 RS", *STAGES, "liquid RS universe")

def outcome(path, *, cost_bps=60):
    """All closes from entry through exit inclusive; no missing observations."""
    p = np.asarray(path, dtype=float)
    if len(p)<2 or not np.isfinite(p).all() or (p<=0).any():
        return np.nan, np.nan, np.nan
    gross = (p[-1]/p[0]-1)*100
    # Illustrative fixed round-trip cost as a fraction of entry notional.
    net = gross-cost_bps/100
    mdd = (p/np.maximum.accumulate(p)-1).min()*100
    return gross, net, mdd

def run_study(raw, *, asof=None, min_twse=MIN_TWSE, min_tpex=MIN_TPEX,
              min_turnover=MIN_TURNOVER, top_k=10, cost_bps=60, max_signal_days=30):
    if top_k<1 or max_signal_days<1 or not np.isfinite(cost_bps) or cost_bps<0:
        raise ValueError("invalid study settings")
    clean, days = prepare_prices(raw, asof=asof, min_twse=min_twse, min_tpex=min_tpex)
    if len(days)<MIN_DAYS+1+max(HORIZONS):
        raise ValueError("至少需要92個完整市場交易日才能完成20日觀察")
    # Use the identical signal dates and next-session-close entry convention.
    # Restrict to mature 20-day cohorts for a fair cross-horizon comparison.
    last = len(days)-2-max(HORIZONS)
    first = max(MIN_DAYS-1,last-max_signal_days+1)
    matrix = clean.pivot(index=["market","code"],columns="date",values="close").reindex(columns=days)
    rows=[]
    counts=[]
    for i in range(first,last+1):
        day=days[i]
        # Raw coverage rows retained for prepare_prices; no future inputs.
        hist=raw.loc[raw["date"].astype(str).le(day)]
        signals=research(hist,asof=day,min_twse=min_twse,min_tpex=min_tpex,min_turnover=min_turnover)
        hist_clean=clean.loc[clean.date.le(day)]
        plan=plan_trend_entries(evaluate_entry_timing(hist_clean,days[:i+1],min_amount=min_turnover))
        base=plan.loc[plan.decision.eq("趨勢進場研究候選"),["market","code"]]
        rs=signals[["market","code","rs_score"]]
        base_rs=base.merge(rs,on=["market","code"],how="left",validate="one_to_one")
        # Baseline ordering preserved; never silently drop baseline names without RS.
        picks={"V2.1 original":base.head(top_k)}
        rs_missing=bool(base_rs.rs_score.isna().any())
        picks["V2.1 RS"]=base_rs.iloc[:0] if rs_missing else base_rs.sort_values("rs_score",ascending=False,kind="stable").head(top_k)
        for stage in STAGES:
            picks[stage]=signals.loc[signals.research_stage.eq(stage)].head(top_k)
        picks["liquid RS universe"]=signals.loc[signals.research_stage.notna() & ~signals.research_stage.isin(["資料不足","流動性不足"])]
        for method, frame in picks.items():
            counts.append(dict(date=day,method=method,selected=len(frame),rs_blocked=(method=="V2.1 RS" and rs_missing)))
            for m,c in frame[["market","code"]].itertuples(index=False,name=None):
                for h in HORIZONS:
                    path=matrix.loc[(m,c),days[i+1:i+h+2]].to_numpy() if (m,c) in matrix.index else []
                    gross,net,mdd=outcome(path,cost_bps=cost_bps)
                    rows.append(dict(date=day,method=method,market=m,code=c,horizon=h,gross=gross,net=net,mdd=mdd))
    return pd.DataFrame(rows,columns=["date","method","market","code","horizon","gross","net","mdd"]),pd.DataFrame(counts)

def summarize(rows,counts):
    results=[]
    for method in METHODS:
        ct=counts.loc[counts.method.eq(method)]
        for h in HORIZONS:
            g=rows.loc[rows.method.eq(method)&rows.horizon.eq(h)]
            valid=g.dropna(subset=["net","mdd"])
            # Equal-weight names per day, then equal-weight signal days.
            daily=valid.groupby("date")[["net","mdd"]].mean()
            results.append(dict(method=method,horizon=h,study_days=len(ct),
                signal_days=int(ct.selected.gt(0).sum()),blocked_days=int(ct.rs_blocked.sum()),
                selected=len(g),valid=len(valid),missing=len(g)-len(valid),
                evaluated_days=len(daily),mean_daily_net_pct=daily.net.mean(),
                positive_sample_pct=(valid.net.gt(0).mean()*100 if len(valid) else np.nan),
                mean_sample_drawdown_pct=valid.mdd.mean(),worst_sample_drawdown_pct=valid.mdd.min()))
    return pd.DataFrame(results)

def main():
    p=argparse.ArgumentParser(description="Read-only V2.4 historical signal study")
    src=p.add_mutually_exclusive_group()
    src.add_argument("--csv")
    src.add_argument("--sqlite")
    p.add_argument("--asof",default=date.today().isoformat())
    p.add_argument("--max-signal-days",type=int,default=30)
    p.add_argument("--top-k",type=int,default=10)
    p.add_argument("--cost-bps",type=float,default=60)
    args=p.parse_args()
    raw,source=load_prices(csv_path=args.csv,sqlite_path=args.sqlite,asof=args.asof)
    rows,counts=run_study(raw,asof=args.asof,max_signal_days=args.max_signal_days,top_k=args.top_k,cost_bps=args.cost_bps)
    print("RESEARCH_ONLY",source,"signal dates:",counts.date.min(),counts.date.max())
    print("Entry next complete close; exit h sessions later; fixed illustrative cost bps:",args.cost_bps)
    print(summarize(rows,counts).to_string(index=False,float_format=lambda x:f"{x:.3f}"))
    print("Overlapping cohorts; no portfolio equity curve; incomplete outcomes excluded and counted; unadjusted prices; no execution guarantee.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
