"""V2.6 frozen paper research cohorts, not a capital-constrained portfolio."""
from __future__ import annotations
from copy import deepcopy
import math

VERSION="v2.6.0"
START="2026-12-04"
ARMS=("A","B","C")
HORIZON=10
COST_PCT=.6
TOP_K=10
ACTIVE={"pending_entry","open","pending_exit"}

def valid(x):
    return x is not None and math.isfinite(float(x)) and float(x)>0

def weight(arm,level):
    return 1. if arm=="A" else {"normal":1.,"caution":.5,"stress":0.}.get(level,0.)

def advance(p,day,close,ma20,level):
    p=deepcopy(p)
    if p["status"] not in ACTIVE or day<=p["last_day"]:
        return p
    p["last_day"]=day
    state=p["status"]
    if not valid(close):
        p.update(status="invalid",reason="missing_close")
        return p
    close=float(close)
    if state=="pending_entry":
        p.update(status="open",entry_day=day,entry=close,peak=close,age=0,mdd=0.)
        return p
    p["age"]+=1
    p["peak"]=max(p["peak"],close)
    p["mdd"]=min(p["mdd"],(close/p["peak"]-1)*100)
    if state=="pending_exit" or p["age"]>=HORIZON:
        p.update(status="closed",exit_day=day,exit=close,net=(close/p["entry"]-1)*100-COST_PCT,
                 reason=p["reason"] if state=="pending_exit" else "horizon")
        return p
    if p["arm"] in ("B","C") and not valid(ma20):
        p.update(status="invalid",reason="missing_ma20")
        return p
    if p["arm"]=="C" and level not in ("normal","caution","stress"):
        p.update(status="invalid",reason="unknown_market")
        return p
    triggers=[]
    if p["arm"] in ("B","C") and close<float(ma20):
        triggers.append("ma20")
    if p["arm"]=="C":
        if close/p["entry"]-1<=-.05+1e-12:
            triggers.append("stop5")
        if level=="stress":
            triggers.append("market_stress")
    if triggers:
        p.update(status="pending_exit",reason="+".join(triggers))
    return p

def daily_snapshot(day,previous,candidates,observations,level,*,missed_days=()):
    """Append one actual signal day. Do not reconstruct signals for missed days.
    All three arms receive identical ranked symbol cohorts, including cash arms.
    A is fixed 10 sessions; B/C use frozen dynamic gate at the signal close.
    """
    if day<START or (previous and day<=previous["date"]):
        raise ValueError("nonprospective or duplicate day")
    if level not in ("normal","caution","stress"):
        raise ValueError("unknown current market risk: refuse new cohort")
    active=[]
    finished=[]
    for p in (previous or {}).get("active",[]):
        if missed_days:
            q=dict(p,status="invalid",reason="missed_observation_session",last_day=day)
        else:
            key=(p["market"],p["code"])
            close,ma20=observations.get(key,(None,None))
            q=advance(p,day,close,ma20,level)
        (active if q["status"] in ACTIVE else finished).append(q)
    new=[]
    seen=set()
    for c in candidates[:TOP_K]:
        key=(str(c["market"]),str(c["code"]))
        if key in seen:
            raise ValueError("duplicate candidate")
        seen.add(key)
        for arm in ARMS:
            w=weight(arm,level)
            p=dict(signal_day=day,market=key[0],code=key[1],name=str(c["name"]),arm=arm,
                   weight=w,status="pending_entry" if w else "cash",last_day=day,
                   reason="" if w else "signal_market_stress")
            if not w:
                p["net"]=0.
            new.append(p)
            (active if w else finished).append(p)
    return dict(version=VERSION,date=day,level=level,missed_days=list(missed_days),
                candidate_count=len(seen),new=new,active=active,finished=finished)
