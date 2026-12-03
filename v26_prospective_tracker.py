"""V2.6 daily prospective research; default preview, explicit ledger write only."""
from __future__ import annotations
import argparse
import os
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
import pandas as pd
from v23_rs_research import prepare_prices
from entry_timing import evaluate_entry_timing
from trend_following import plan_trend_entries
from tw_market_calendar import latest_due_market_date,expected_market_dates,market_is_open
from v26_market_breadth import market_metrics
from v26_prospective_core import daily_snapshot,VERSION,START,TOP_K

def target_date(now,write=False):
    if now.tzinfo is None:
        raise ValueError("timezone required")
    local=now.astimezone(ZoneInfo("Asia/Taipei"))
    day=latest_due_market_date(now)
    if write and (day!=local.date().isoformat() or local.hour<16 or day<START):
        raise RuntimeError("write requires actual signal day after 16:00 Taipei, no backfill")
    return day

def read_inputs(conn,target):
    start=(date.fromisoformat(target)-timedelta(days=270)).isoformat()
    with conn.cursor() as c:
        c.execute("SELECT date,market,code,name,close,volume,amount FROM public.prices WHERE date >= %s AND date <= %s AND market IN ('TWSE','TPEX') ORDER BY date,market,code",(start,target))
        raw=pd.DataFrame(c.fetchall(),columns=["date","market","code","name","close","volume","amount"])
    clean,days=prepare_prices(raw,asof=target)
    if days[-1]!=target:
        raise RuntimeError("latest verified complete day does not match target")
    expected=expected_market_dates(days[0],target)
    if days!=expected:
        missing=sorted(set(expected)-set(days))
        unexpected=sorted(set(days)-set(expected))
        raise RuntimeError(f"coverage days do not match reference trading calendar: missing={missing}, unexpected={unexpected}")
    metrics=market_metrics(raw,asof=target)
    level=metrics.set_index("date").loc[target,"level"]
    if level not in ("normal","caution","stress"):
        raise RuntimeError("unknown market breadth")
    plans=plan_trend_entries(evaluate_entry_timing(clean,days,min_amount=50_000_000))
    candidates=plans[plans.decision.eq("趨勢進場研究候選")].head(TOP_K)[["market","code","name"]].to_dict("records")
    matrix=clean.pivot(index=["market","code"],columns="date",values="close").reindex(columns=days[-20:])
    observations={k:(float(row.iloc[-1]) if pd.notna(row.iloc[-1]) else None,float(row.mean()) if row.notna().all() else None) for k,row in matrix.iterrows()}
    return candidates,observations,level

def process(conn,*,write=False,now=None):
    now=now or datetime.now(ZoneInfo("Asia/Taipei"))
    target=target_date(now,write)
    from psycopg.types.json import Jsonb
    with conn.transaction():
        with conn.cursor() as c:
            if not write:
                c.execute("SET TRANSACTION READ ONLY")
            else:
                c.execute("SELECT pg_advisory_xact_lock(20261204,26)")
                c.execute("SELECT now()")
                if target_date(c.fetchone()[0],True)!=target:
                    raise RuntimeError("database clock no longer matches actual signal day")
                c.execute("SELECT asof_date,payload FROM stock_research.v26_daily_ledger WHERE strategy_version=%s ORDER BY asof_date DESC LIMIT 1",(VERSION,))
                last=c.fetchone()
                if last and str(last[0])==target:
                    print("V26_ALREADY_RECORDED",target)
                    return {"date":target,"already_recorded":True}
                if last and str(last[0])>target:
                    raise RuntimeError("ledger date is in future")
            candidates,observations,level=read_inputs(conn,target)
            if not write:
                print("V26_READ_ONLY_PREVIEW",target,"candidates",len(candidates),"market",level)
                return {"date":target,"candidates":len(candidates),"level":level}
            previous=last[1] if last else None
            if previous and (previous["version"]!=VERSION or previous["date"]!=str(last[0])):
                raise RuntimeError("ledger mismatch")
            missed=expected_market_dates(str(last[0]),target)[1:-1] if last else expected_market_dates(START,target)[:-1]
            payload=daily_snapshot(target,previous,candidates,observations,level,missed_days=missed)
            if target_date(datetime.now(ZoneInfo("Asia/Taipei")),True)!=target:
                raise RuntimeError("signal day elapsed during processing")
            c.execute("INSERT INTO stock_research.v26_daily_ledger(strategy_version,asof_date,payload) VALUES (%s,%s,%s)",(VERSION,target,Jsonb(payload)))
            print("V26_RECORDED",target,"candidates",payload["candidate_count"],"active",len(payload["active"]),"finished",len(payload["finished"]),"missed_days",len(missed))
            return payload

def scheduled_target(now):
    """Closed sessions are skipped; unsupported calendars and early runs fail."""
    if now.tzinfo is None:
        raise ValueError("timezone required")
    local=now.astimezone(ZoneInfo("Asia/Taipei"))
    if not market_is_open(local.date()):
        return None
    return target_date(now,True)

def main():
    p=argparse.ArgumentParser()
    modes=p.add_mutually_exclusive_group()
    modes.add_argument("--write",action="store_true")
    modes.add_argument("--scheduled",action="store_true")
    args=p.parse_args()
    if args.scheduled and scheduled_target(datetime.now(ZoneInfo("Asia/Taipei"))) is None:
        print("V26_CLOSED_SESSION_SKIP")
        return
    url=os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL missing")
    import psycopg
    with psycopg.connect(url,connect_timeout=20) as conn:
        process(conn,write=args.write or args.scheduled)

if __name__=="__main__":
    main()
