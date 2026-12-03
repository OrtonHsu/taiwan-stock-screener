"""V2.4 early trend research; pure as-of features, no production decisions."""
from __future__ import annotations

import argparse
from datetime import date
import numpy as np
import pandas as pd
from v23_rs_research import load_prices, prepare_prices, compute_rs, MIN_TWSE, MIN_TPEX

# Frozen research hypotheses, NOT calibrated trade rules.
MIN_DAYS = 71
MIN_TURNOVER = 50_000_000

def classify(rs, d5, d10, extension, spread, slope, vol, breakout, drawdown):
    """Mutually exclusive labels; never turn a label into an entry instruction."""
    values = [rs, d5, d10, extension, spread, slope, vol, breakout, drawdown]
    if not all(np.isfinite(values)):
        return "資料不足"
    if extension > 8 or drawdown < -12 or breakout > 3:
        return "風險觀察"
    if rs >= 65 and d5 >= 3 and d10 >= 5 and slope >= 0 and 0 <= extension <= 5 and 0 < breakout <= 3 and 1.5 <= vol <= 4:
        return "趨勢啟動"
    if rs >= 80 and d5 >= -3 and slope > 0 and 0 <= extension <= 5 and -5 <= breakout <= 0 and 0.7 <= vol <= 1.8 and -8 <= drawdown <= -2:
        return "趨勢延續"
    if rs >= 55 and d5 >= 3 and d10 >= 5 and abs(extension) <= 3 and spread <= 3 and slope >= 0 and 0 < vol <= 0.9 and -8 <= breakout <= 0:
        return "趨勢醞釀"
    return "未符合研究型態"

def research(frame, *, asof=None, min_twse=MIN_TWSE, min_tpex=MIN_TPEX,
             min_turnover=MIN_TURNOVER):
    """Rank each historical cross-section independently; never re-rank past
    returns using today's surviving names. Exclude missing per-stock sessions.
    Market sessions follow existing coverage thresholds, not an official calendar.
    """
    if min_turnover < 0:
        raise ValueError("min_turnover must be nonnegative")
    clean, days = prepare_prices(frame, asof=asof, min_twse=min_twse, min_tpex=min_tpex)
    if len(days) < MIN_DAYS:
        raise ValueError("至少需要71個完整雙市場交易日")
    clean = clean[clean.date.isin(days[-MIN_DAYS:])].copy()
    keys = ["market", "code"]
    now = compute_rs(clean, days)
    past5 = compute_rs(clean[clean.date <= days[-6]], days[:-5])
    past10 = compute_rs(clean[clean.date <= days[-11]], days[:-10])
    if now.empty:
        raise ValueError("沒有有效RS股票")
    ranks = now.merge(past5[keys+["rs_score"]].rename(columns={"rs_score":"rs_5ago"}), on=keys, how="left", validate="one_to_one")
    ranks = ranks.merge(past10[keys+["rs_score"]].rename(columns={"rs_score":"rs_10ago"}), on=keys, how="left", validate="one_to_one")
    ranks["rs_delta5"] = ranks.rs_score - ranks.rs_5ago
    ranks["rs_delta10"] = ranks.rs_score - ranks.rs_10ago
    # Exact dates: no interpolation; 71 observations needed for comparable features.
    rows = []
    recent = clean[clean.date.isin(days[-MIN_DAYS:])]
    for (market, code), g in recent.groupby(keys, sort=False):
        g = g.sort_values("date")
        if g.date.tolist() != days[-MIN_DAYS:]:
            continue
        c = g.close.to_numpy(dtype=float)
        v = g.volume.to_numpy(dtype=float)
        a = g.amount.to_numpy(dtype=float)
        if not all(np.isfinite(x).all() for x in (c,v,a)):
            continue
        ma5, ma10, ma20 = [c[-n:].mean() for n in (5,10,20)]
        turnover = a[-21:-1].mean()
        prior_high = c[-21:-1].max()
        peak = c[-21:].max()
        rows.append(dict(market=market, code=code, close=c[-1],
            extension=(c[-1]/ma20-1)*100,
            ma_spread=(max(ma5,ma10,ma20)/min(ma5,ma10,ma20)-1)*100,
            ma20_slope=(ma20/c[-25:-5].mean()-1)*100,
            volume_ratio=v[-1]/v[-21:-1].mean(),
            breakout=(c[-1]/prior_high-1)*100,
            drawdown=(c[-1]/peak-1)*100,
            avg_turnover=turnover))
    cols = keys+["close","extension","ma_spread","ma20_slope","volume_ratio","breakout","drawdown","avg_turnover"]
    out = ranks.merge(pd.DataFrame(rows, columns=cols), on=keys, how="left", validate="one_to_one")
    def label(x):
        if pd.isna(x.avg_turnover) or pd.isna(x.rs_delta5) or pd.isna(x.rs_delta10):
            return "資料不足"
        if x.avg_turnover < min_turnover:
            return "流動性不足"
        return classify(x.rs_score,x.rs_delta5,x.rs_delta10,x.extension,x.ma_spread,x.ma20_slope,x.volume_ratio,x.breakout,x.drawdown)
    out["research_stage"] = out.apply(label, axis=1)
    out.insert(0,"date",days[-1])
    return out.sort_values(["rs_delta5","rs_score","market","code"],ascending=[False,False,True,True],na_position="last").reset_index(drop=True)

def main():
    p = argparse.ArgumentParser(description="V2.4 isolated trend research; read-only")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--csv")
    src.add_argument("--sqlite")
    p.add_argument("--asof", default=date.today().isoformat())
    args = p.parse_args()
    frame, source = load_prices(csv_path=args.csv, sqlite_path=args.sqlite, asof=args.asof)
    out = research(frame, asof=args.asof)
    print("RESEARCH_ONLY", source, out.date.iloc[0])
    print(out.research_stage.value_counts().to_string())
    for stage in ("趨勢醞釀","趨勢啟動","趨勢延續"):
        print(stage)
        print(out.loc[out.research_stage.eq(stage), ["market","code","name","rs_score","rs_delta5","rs_delta10","extension","volume_ratio"]].head(20).to_string(index=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
