"""V2.3 five-year, event-level TAIEX forward outcome research (isolated).

Reads local, provisional 2021-2025 two-market breadth and 2021-2026
official trading calendar. Keeps the *first* signal and suppresses all signals
within the next 10 trading sessions. Uses TWSE monthly FMTQIK close data.

Only downloads the calendar months needed for 32 events and their future
11 sessions. Each invocation fetches at most 6 missing months. Repeat the
same invocation until every month is cached and the local CSV is generated.

Signal-date close is NOT executable after end-of-day signal production.
Also measures from NEXT session close through the next 5/10 sessions;
this is a timing sensitivity proxy, NOT a claim about executable fills.
Monthly data are checksum verified and never overwritten.
No access to Supabase, production V2.1/V2.2, or GitHub writes.

Run:
  python -m unittest discover -s tests -p "test_v23_fiveyear_events.py" -v
  python v23_fiveyear_events.py --fetch-index --windows-trust
"""
from __future__ import annotations

import argparse
import csv
import math
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean

from v23_resume_batches import select_calendar
from v23_breadth_forward_study import index_month

FIRST_DAY = "2021-01-04"
LAST_DAY = "2025-12-31"
HORIZONS = (5, 10)
COOLDOWN_SESSIONS = 10
MAX_NEW_MONTHS = 6
MONTHLY_DIR = "v23_research_samples/v23_index_months"
OUTPUT = "v23_research_samples/v23_fiveyear_event_forward_2021_2025.csv"


def load_signals(path: Path, calendar: list[str]) -> list[str]:
    allowed = set(calendar)
    entries = {}
    with path.open("r", newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        needed = {"trade_date", "market", "breadth_ratio", "comparable", "advancing",
                  "declining", "unchanged", "can_gate_entries"}
        if not reader.fieldnames or not needed.issubset(reader.fieldnames):
            raise ValueError("Provisional breadth CSV has missing required columns")
        for row in reader:
            day, market = row["trade_date"], row["market"]
            if day not in allowed or market not in ("TWSE", "TPEX"):
                raise ValueError(f"Unexpected date or market in breadth: {day} {market}")
            pair = entries.setdefault(day, {})
            if market in pair:
                raise ValueError(f"Duplicate breadth record {day} {market}")
            if str(row["can_gate_entries"]).lower() != "false":
                raise ValueError("Entry gating must stay disabled")
            comparable = int(row["comparable"])
            up, down, same = (int(row[k]) for k in ("advancing","declining","unchanged"))
            if min(comparable,up,down,same) < 0 or comparable != up+down+same:
                raise ValueError(f"Invalid breadth counts {day} {market}")
            raw = row["breadth_ratio"].strip()
            if not raw:
                if comparable != 0:
                    raise ValueError(f"Unexpected missing ratio {day} {market}")
                pair[market] = None
            else:
                value = float(raw)
                if not (math.isfinite(value) and 0 <= value <= 1):
                    raise ValueError(f"Out-of-range breadth {day} {market}")
                if comparable == 0 or abs(value - up / comparable) > 1e-6:
                    raise ValueError(f"Incorrect breadth ratio {day} {market}")
                pair[market] = value
    if set(entries) != allowed or any(set(x) != {"TWSE", "TPEX"} for x in entries.values()):
        raise ValueError("The market/date breadth coverage is incomplete")
    return [day for day in calendar if
            entries[day]["TWSE"] is not None and
            entries[day]["TPEX"] is not None and
            entries[day]["TWSE"] < 0.15 and
            entries[day]["TPEX"] < 0.15]


def select_nonoverlap(signals: list[str], calendar: list[str], cooldown: int = 10) -> list[str]:
    positions = {d: i for i, d in enumerate(calendar)}
    if len(positions) != len(calendar):
        raise ValueError("Duplicate calendar days")
    ordered = sorted(signals)
    if len(set(ordered)) != len(ordered):
        raise ValueError("Duplicate signal days")
    selected=[]
    last_index=None
    for day in ordered:
        if day not in positions:
            raise ValueError(f"Signal day not in official calendar: {day}")
        index = positions[day]
        if last_index is None or index - last_index > cooldown:
            selected.append(day)
            last_index = index
    return selected


def required_window_days(events: list[str], calendar: list[str]) -> dict[str,list[str]]:
    positions = {d: i for i,d in enumerate(calendar)}
    if len(positions) != len(calendar):
        raise ValueError("Duplicate calendar days")
    result = {}
    for signal in events:
        if signal not in positions:
            raise ValueError(f"Unknown event date {signal}")
        pos=positions[signal]
        # Need 11 NEXT sessions to measure 10 sessions AFTER the first
        # next-day closing reference (not an executable-entry assumption).
        window=calendar[pos:pos+12]
        if len(window) != 12:
            raise ValueError(f"Insufficient future official sessions for {signal}")
        result[signal] = window
    return result


def index_months(windows: dict[str,list[str]]) -> list[str]:
    return sorted({day[:4]+day[5:7] for window in windows.values() for day in window})


def months_cached(folder: Path, months: list[str]) -> tuple[list[str],list[str]]:
    present=[]
    missing=[]
    for month in months:
        data=folder / f"TWSE_FMTQIK_{month}.json"
        digest=folder / f"TWSE_FMTQIK_{month}.sha256"
        if data.exists() != digest.exists():
            raise ValueError(f"Incomplete index month cache: {month}")
        (present if data.exists() else missing).append(month)
    return present,missing


def get_index(months: list[str], folder: Path, *, fetch: bool) -> tuple[dict[str,float],int]:
    cached, missing=months_cached(folder,months)
    max_fetch = min(len(missing),MAX_NEW_MONTHS) if fetch else 0
    print("INDEX_MONTHS_REQUIRED:",len(months))
    print("INDEX_MONTHS_ALREADY_CACHED:",len(cached))
    print("INDEX_MONTHS_MISSING_BEFORE:",len(missing))
    print("MAX_NEW_MONTHS_THIS_RUN:", MAX_NEW_MONTHS)
    prices={}
    for month in cached + missing[:max_fetch]:
        monthly=index_month(month,folder,fetch=fetch)
        for day,value in monthly.items():
            key=day.isoformat()
            if key in prices:
                raise ValueError(f"Duplicate index day {key}")
            prices[key]=value
        print("INDEX_MONTH_CHECKED:",month,len(monthly),flush=True)
    _, remaining=months_cached(folder,months)
    print("INDEX_MONTHS_REMAINING:",len(remaining))
    return prices,len(remaining)


def _mdd_pct(start: float, later: list[float]) -> float:
    peak=start
    lowest=0.0
    for price in later:
        peak=max(peak,price)
        lowest=min(lowest,price / peak - 1)
    return lowest*100


def compute_outcome(signal: str, window: list[str], closes: dict[str,float], horizon: int) -> dict:
    if len(window) < horizon+2 or window[0] != signal:
        raise ValueError("Incomplete event window")
    checked=window[:horizon+2]
    if any(day not in closes for day in checked):
        missing=[day for day in checked if day not in closes]
        raise ValueError(f"Missing official index day for {signal}: {missing}")
    vals=[closes[d] for d in checked]
    if any(not math.isfinite(v) or v<=0 for v in vals):
        raise ValueError(f"Invalid official index close for event {signal}")
    # Outcome A: signal-day closing price, descriptive only (no claimed fill)
    a_end=(vals[horizon]/vals[0]-1)*100
    a_worst=(min(vals[1:horizon+1])/vals[0]-1)*100
    a_dd=_mdd_pct(vals[0],vals[1:horizon+1])
    # Outcome B: next official session CLOSE through H sessions afterward.
    b_end=(vals[horizon+1]/vals[1]-1)*100
    b_worst=(min(vals[2:horizon+2])/vals[1]-1)*100
    b_dd=_mdd_pct(vals[1],vals[2:horizon+2])
    return {
        "signal_date":signal,
        "year":signal[:4],
        "horizon_sessions":horizon,
        "reference_day":window[0],
        "next_close_reference_day":window[1],
        "signal_close_end_return_pct":round(a_end,6),
        "signal_close_worst_pct":round(a_worst,6),
        "signal_close_max_drawdown_pct":round(a_dd,6),
        "next_close_end_return_pct":round(b_end,6),
        "next_close_worst_pct":round(b_worst,6),
        "next_close_max_drawdown_pct":round(b_dd,6),
        "provisional_breadth_only":"True",
        "assumed_tradable_fill":"False",
        "entry_gating_enabled":"False",
    }


def summarize(rows: list[dict], events: list[str]) -> None:
    print("RAW_SIGNALS:", 58)
    print("NON_OVERLAP_EVENTS:",len(events))
    print("EVENTS_BY_YEAR:",dict(sorted(Counter(e[:4] for e in events).items())))
    for h in HORIZONS:
        group=[r for r in rows if r["horizon_sessions"]==h]
        print("HORIZON:",h,
              "EVENTS:",len(group),
              "AVG_SIGNAL_CLOSE_RETURN:",round(mean(r["signal_close_end_return_pct"] for r in group),2),
              "POS_SIGNAL_CLOSE:",sum(r["signal_close_end_return_pct"]>0 for r in group),
              "AVG_NEXT_CLOSE_RETURN:",round(mean(r["next_close_end_return_pct"] for r in group),2),
              "POS_NEXT_CLOSE:",sum(r["next_close_end_return_pct"]>0 for r in group),
              "NEXT_CLOSE_DD5_COUNT:",sum(r["next_close_max_drawdown_pct"]<=-5 for r in group))
        for year in ("2021","2022","2023","2024","2025"):
            yr=[r for r in group if r["year"]==year]
            print("YEAR:",year,"HORIZON:",h,"N:",len(yr),
                  "NEXT_CLOSE_AVG_RETURN:",round(mean(r["next_close_end_return_pct"] for r in yr),2),
                  "NEXT_CLOSE_POS:",sum(r["next_close_end_return_pct"]>0 for r in yr))


def main(argv=None):
    parser=argparse.ArgumentParser(description="Bounded five-year V2.3 research-only TAIEX event study")
    parser.add_argument("--calendar",default="v23_trading_calendar_2021_2026.csv")
    parser.add_argument("--breadth",default="v23_research_samples/v23_provisional_breadth_2021_2025.csv")
    parser.add_argument("--index-cache",default=MONTHLY_DIR)
    parser.add_argument("--output",default=OUTPUT)
    parser.add_argument("--fetch-index",action="store_true")
    parser.add_argument("--windows-trust",action="store_true")
    args=parser.parse_args(argv)
    target=Path(args.output)
    if target.exists():
        raise FileExistsError("Study report already exists; refuse overwrite: "+str(target))
    days=select_calendar(args.calendar,FIRST_DAY,"2026-01-30")
    training=[x for x in days if x <= LAST_DAY]
    if len(training) != 1214:
        raise ValueError(f"Unexpected five-year official day count: {len(training)}")
    signals=load_signals(Path(args.breadth),training)
    if len(signals) != 58:
        raise ValueError(f"Unexpected extreme breadth signal count: {len(signals)}")
    events=select_nonoverlap(signals,days)
    if len(events)!=32:
        raise ValueError(f"Unexpected nonoverlap event count: {len(events)}")
    windows=required_window_days(events,days)
    months=index_months(windows)
    print("RESEARCH_ONLY: True")
    print("RAW_SIGNALS:",len(signals))
    print("NON_OVERLAP_EVENTS:",len(events))
    print("HORIZONS:",HORIZONS)
    print("SIGNAL_THRESHOLD_FIXED: BOTH_LT_15PCT")
    print("SECURITY_TYPE_VERIFIED: False")
    print("ENTRY_GATING_ENABLED: False")
    print("DATABASE_WRITES: 0")
    if args.fetch_index and args.windows_trust:
        import truststore
        truststore.inject_into_ssl()
    closes,remaining=get_index(months,Path(args.index_cache),fetch=args.fetch_index)
    if remaining:
        print("STATUS: INCOMPLETE_INDEX_CACHE")
        print("NEXT_ACTION: repeat same command to continue up to six new months")
        return 0
    rows=[]
    for signal in events:
        for h in HORIZONS:
            rows.append(compute_outcome(signal,windows[signal],closes,h))
    summarize(rows,events)
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open("x",encoding="utf-8-sig",newline="") as fp:
        writer=csv.DictWriter(fp,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("STATUS: COMPLETE")
    print("OUTPUT:",target)
    print("DATABASE_WRITES: 0")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
