"""Frozen V2.4 breadth definitions; research only, no external writes."""
from __future__ import annotations
import numpy as np
import pandas as pd
from v23_rs_research import MIN_TWSE, MIN_TPEX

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

