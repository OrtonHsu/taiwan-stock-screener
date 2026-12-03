"""V2.3 relative-strength (RS) *research-only* overlay for the existing V2.1 candidates.

No HTTP, no orders, no GitHub or database writes. Reuses the existing unchanged
entry_timing.py and trend_following.py to produce the ORIGINAL candidate pool,
then compares its original ordering with a new cross-sectional 20/60-session RS
ordering.  Not an entry signal, a calibrated score, or an execution backtest.

Use (Windows PowerShell, from the extracted project folder):
  python v23_rs_research.py
  python v23_rs_research.py --export
  python v23_rs_research.py --csv .\full_market_prices.csv

The default source is a direct READ-ONLY SELECT from public.prices if the
DATABASE_URL environment variable is available; otherwise use --csv or
--sqlite. Never print or commit DATABASE_URL.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

MIN_TWSE = 900
MIN_TPEX = 700
MIN_HISTORY = 65
REQUIRED = ("date", "market", "code", "name", "close", "volume", "amount")
RS_COLS = ("market", "code", "name", "ret20_pct", "ret60_pct", "rs20_pctile", "rs60_pctile", "rs_score", "excess20_vs_median_pp", "excess60_vs_median_pp")


def load_prices(*, csv_path=None, sqlite_path=None, asof=None, database_url=None):
    """Read only historical daily prices, limited to dates known by `asof`."""
    asof = asof or date.today().isoformat()
    date.fromisoformat(asof)
    if csv_path:
        df = pd.read_csv(csv_path, dtype={"date": "string", "market": "string", "code": "string"}, encoding="utf-8-sig")
        return df.loc[df["date"].le(asof)].copy(), "CSV"
    if sqlite_path:
        p = Path(sqlite_path).resolve(strict=True)
        # Open an EXISTING local SQLite in read-only mode; do not create any DB.
        with sqlite3.connect(p.as_uri() + "?mode=ro", uri=True) as conn:
            df = pd.read_sql_query(
                "SELECT date,market,code,name,close,volume,amount FROM prices "
                "WHERE date>=? AND date<=? ORDER BY date,market,code",
                conn, params=((date.fromisoformat(asof) - timedelta(days=270)).isoformat(), asof),
            )
        return df, "SQLITE_READ_ONLY"
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("找不到 DATABASE_URL；請使用 --csv 完整市場行情.csv 或 --sqlite 本機資料庫。請勿貼上密碼。")
    import psycopg
    start = (date.fromisoformat(asof) - timedelta(days=270)).isoformat()
    # Explicit, transaction-level protection: all SQL statements are SELECT.
    with psycopg.connect(url, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(
                "SELECT date,market,code,name,close,volume,amount "
                "FROM public.prices WHERE date >= %s AND date <= %s "
                "AND market IN ('TWSE','TPEX') ORDER BY date,market,code",
                (start, asof),
            )
            data = cur.fetchall()
    return pd.DataFrame(data, columns=list(REQUIRED)), "POSTGRES_SELECT_ONLY"


def prepare_prices(frame, *, asof=None, min_twse=MIN_TWSE, min_tpex=MIN_TPEX):
    """Fail closed on duplicates, invalid data or insufficient verified days."""
    missing = set(REQUIRED) - set(frame.columns)
    if missing:
        raise ValueError(f"行情缺少欄位: {sorted(missing)}")
    df = frame.loc[:, list(REQUIRED)].copy()
    for key in ("date", "market", "code"):
        df[key] = df[key].astype(str).str.strip()
    if asof:
        df = df[df["date"] <= asof].copy()
    df = df[df["market"].isin(("TWSE", "TPEX"))]
    if df.empty:
        raise ValueError("找不到上市／上櫃行情")
    if df.duplicated(["date", "market", "code"]).any():
        raise ValueError("同一日期、市場、代號出現重複行情；拒絕任選其中一筆")
    dates = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        raise ValueError("行情日期格式錯誤")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    # A complete-market session is defined exactly as in V2.1; do not
    # silently treat malformed or missing-priced rows as a valid stock.
    daily = df.groupby(["date", "market"])["code"].nunique().unstack(fill_value=0)
    for m in ("TWSE", "TPEX"):
        if m not in daily:
            daily[m] = 0
    valid_days = sorted(daily.index[(daily["TWSE"] >= min_twse) & (daily["TPEX"] >= min_tpex)].tolist())
    if len(valid_days) < max(MIN_HISTORY, 61):
        raise ValueError(f"完整雙市場交易日僅 {len(valid_days)}，未滿 {max(MIN_HISTORY, 61)} 天")
    df = df[df["date"].isin(valid_days)].copy()
    df = df[df["code"].str.fullmatch(r"[1-9][0-9]{3}")].copy()
    df = df[(df["close"] > 0) & (df["volume"] > 0) & (df["amount"] >= 0)].copy()
    # No ffill, interpolation, or price adjustment that might invent closes.
    return df, valid_days


def compute_rs(prices, complete_days):
    """Percentile of last 20/60 session returns across common eligible names.

    60%/40% is a pre-declared RESEARCH weighting; it was not calibrated to
    outcomes.  'Market median' is an equal-name median, NOT the TAIEX index.
    Requires 61 consecutive market-wide days for each stock.
    """
    if len(complete_days) < 61:
        raise ValueError("RS60 至少需要 61 個完整交易日")
    lookup = {d: i for i, d in enumerate(complete_days)}
    last = complete_days[-1]
    target_dates = [complete_days[-61], complete_days[-21], last]
    subset = prices[prices["date"].isin(target_dates)].copy()
    if subset.duplicated(["market", "code", "date"]).any():
        raise ValueError("RS 行情發生重複資料")
    # Validity check: every intervening day must exist for the stock.
    recent = prices[prices["date"].isin(complete_days[-61:])].copy()
    sizes = recent.groupby(["market", "code"])["date"].nunique()
    valid = sizes[sizes == 61].index
    if len(valid) == 0:
        return pd.DataFrame(columns=list(RS_COLS))
    subset = subset.set_index(["market", "code"]).loc[lambda x: x.index.isin(valid)].reset_index()
    pivot = subset.pivot(index=["market", "code"], columns="date", values="close")
    pivot = pivot.dropna(subset=target_dates)
    rows = []
    names = recent[recent["date"] == last].set_index(["market", "code"])["name"]
    for (m, code), rec in pivot.iterrows():
        now, p20, p60 = (float(rec[d]) for d in (last, complete_days[-21], complete_days[-61]))
        if min(now, p20, p60) <= 0:
            continue
        rows.append({"market": m, "code": code, "name": str(names.get((m, code), "")),
                     "ret20_pct": (now / p20 - 1) * 100,
                     "ret60_pct": (now / p60 - 1) * 100})
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=list(RS_COLS))
    # Same combined cross-section for all names; compare like-for-like.
    out["rs20_pctile"] = out["ret20_pct"].rank(method="average", pct=True) * 100
    out["rs60_pctile"] = out["ret60_pct"].rank(method="average", pct=True) * 100
    out["rs_score"] = .6 * out["rs20_pctile"] + .4 * out["rs60_pctile"]
    out["excess20_vs_median_pp"] = out["ret20_pct"] - out["ret20_pct"].median()
    out["excess60_vs_median_pp"] = out["ret60_pct"] - out["ret60_pct"].median()
    for col in RS_COLS[3:]:
        out[col] = out[col].round(3)
    return out[list(RS_COLS)].sort_values(["rs_score", "market", "code"], ascending=[False, True, True]).reset_index(drop=True)


def candidate_comparison(prices, days, rs):
    """ONLY reorder V2.1's unchanged candidate pool; do not relax filters."""
    from entry_timing import evaluate_entry_timing
    from trend_following import plan_trend_entries
    timing = evaluate_entry_timing(prices, days)
    plans = plan_trend_entries(timing)
    eligible = plans[plans["decision"] == "趨勢進場研究候選"].copy()
    if eligible.empty:
        return pd.DataFrame(columns=["date", "market", "code", "name", "baseline_rank", "rs_rank", "rs_score"])
    eligible["baseline_rank"] = range(1, len(eligible) + 1)
    annotated = eligible.merge(rs.drop(columns="name"), on=["market", "code"], how="left", validate="one_to_one")
    if annotated["rs_score"].isna().any():
        raise ValueError("有原版候選股缺少完整 61 日 RS 資料；停止排序，不以缺價補零")
    annotated = annotated.sort_values(["rs_score", "baseline_rank", "market", "code"], ascending=[False, True, True, True]).reset_index(drop=True)
    annotated.insert(annotated.columns.get_loc("baseline_rank") + 1, "rs_rank", range(1, len(annotated) + 1))
    return annotated


def study(frame, *, asof=None, min_twse=MIN_TWSE, min_tpex=MIN_TPEX):
    clean, days = prepare_prices(frame, asof=asof, min_twse=min_twse, min_tpex=min_tpex)
    scores = compute_rs(clean, days)
    if scores.empty:
        raise ValueError("沒有同時具備 61 個完整交易日資料的股票")
    comparison = candidate_comparison(clean, days, scores)
    return days[-1], len(days), scores, comparison


def main(argv=None):
    parser = argparse.ArgumentParser(description="V2.3 RS 20/60 領漲排名：僅研究、零資料庫寫入")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--csv", help="完整雙市場日行情 CSV：date,market,code,name,close,volume,amount")
    group.add_argument("--sqlite", help="既有本機 prices SQLite 檔案（唯讀）")
    parser.add_argument("--asof", default=date.today().isoformat(), help="研究截止日 YYYY-MM-DD，不使用該日之後行情")
    parser.add_argument("--export", action="store_true", help="僅新增本機研究 CSV，拒絕覆蓋舊檔")
    args = parser.parse_args(argv)
    try:
        data, source = load_prices(csv_path=args.csv, sqlite_path=args.sqlite, asof=args.asof)
        asof, total_days, scores, comparison = study(data, asof=args.asof)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(2, f"RS_RESEARCH_STOP: {exc}\n")
    print("MODE: V23_RS_RESEARCH_ONLY")
    print("SOURCE:", source)
    print("ASOF_COMPLETE_DAY:", asof)
    print("COMPLETE_MARKET_DAYS:", total_days)
    print("RS_UNIVERSE:", len(scores))
    print("ORIGINAL_V21_RESEARCH_CANDIDATES:", len(comparison))
    print("BENCHMARK: CROSS_SECTIONAL_MEDIAN_NOT_TAIEX")
    print("RS_WEIGHTS: 20D=0.60 60D=0.40 (UNVALIDATED)")
    print("V21_RULES_CHANGED: False")
    print("RS_RANKING_EXECUTABLE_SIGNALS: False")
    print("\n=== SAME V2.1 CANDIDATES, NEW RS ORDER ===")
    if comparison.empty:
        print("NO_V21_CANDIDATES_ON_ASOF_DAY")
    else:
        cols = ["market", "code", "name", "stage", "baseline_rank", "rs_rank", "rs_score", "ret20_pct", "ret60_pct", "support_distance_pct"]
        print(comparison[cols].head(15).to_string(index=False))
    print("\n=== ALL-MARKET RS LEADERS (WATCH ONLY, NOT ENTRY CANDIDATES) ===")
    print(scores[["market", "code", "name", "rs_score", "ret20_pct", "ret60_pct"]].head(10).to_string(index=False))
    if args.export:
        folder = Path("v23_research_samples")
        folder.mkdir(parents=True, exist_ok=True)
        for label, output in (("candidates", comparison), ("universe", scores)):
            path = folder / f"v23_rs_{asof.replace('-', '')}_{label}.csv"
            with path.open("x", encoding="utf-8-sig", newline="") as stream:
                output.to_csv(stream, index=False)
            print("EXPORTED:", path)
    print("HTTP_REQUESTS: 0")
    print("DATABASE_WRITES: 0")
    print("ENTRY_GATING_ENABLED: False")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
