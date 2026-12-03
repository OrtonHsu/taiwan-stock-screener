"""Pure, read-only transformations for the isolated V2.3 RS Streamlit preview.

All decisions come from unchanged V2.1 entry_timing / trend_following modules.
An RS score is ONLY an overlay; it never changes candidate eligibility.
"""
from __future__ import annotations

import pandas as pd


def breadth_by_market(clean: pd.DataFrame, valid_days: list[str]) -> pd.DataFrame:
    """Calculate comparable advance/share of ALL valid close observations (no gates)."""
    columns = ["market", "advancing", "declining", "unchanged", "comparable", "up_pct"]
    if len(valid_days) < 2:
        return pd.DataFrame(columns=columns)
    day, previous = valid_days[-1], valid_days[-2]
    now = clean[clean["date"].eq(day)][["market", "code", "close"]].copy()
    prev = clean[clean["date"].eq(previous)][["market", "code", "close"]].copy()
    if now.duplicated(["market", "code"]).any() or prev.duplicated(["market", "code"]).any():
        raise ValueError("市場廣度：同日重複代號")
    pairs = now.merge(prev, on=["market", "code"], how="inner", suffixes=("_now", "_prev"), validate="one_to_one")
    rows = []
    for market in ("TWSE", "TPEX"):
        sub = pairs.loc[pairs.market.eq(market)]
        count = len(sub)
        if count == 0:
            raise ValueError(f"市場廣度無法比較：{market}")
        up = int((sub.close_now > sub.close_prev).sum())
        down = int((sub.close_now < sub.close_prev).sum())
        rows.append({"market": market, "advancing": up, "declining": down,
                     "unchanged": count-up-down, "comparable": count,
                     "up_pct": round(up/count*100, 2)})
    return pd.DataFrame(rows, columns=columns)


def annotate_plans(plans: pd.DataFrame, rs: pd.DataFrame) -> pd.DataFrame:
    """Attach RS to ORIGINAL V2.1 plans without adjusting their decisions."""
    if plans.empty:
        return plans.copy()
    if plans.duplicated(["market", "code"]).any() or rs.duplicated(["market", "code"]).any():
        raise ValueError("重複代號：不能進行 RS 合併")
    merged = plans.copy().merge(
        rs[["market", "code", "rs_score", "ret20_pct", "ret60_pct"]],
        how="left", on=["market", "code"], validate="one_to_one",
    )
    if not merged["decision"].equals(plans["decision"]):
        raise AssertionError("原始候選決策遭到修改")
    return merged


def original_vs_rs_rank(annotated: pd.DataFrame) -> pd.DataFrame:
    """Only re-order fully qualified ORIGINAL candidates, fail on missing RS."""
    if annotated.empty:
        return annotated.copy()
    selected = annotated.loc[annotated.decision.eq("趨勢進場研究候選")].copy()
    if selected.empty:
        return selected
    if selected.rs_score.isna().any():
        raise ValueError("原版進場候選缺少 61 日完整 RS，拒絕假設為低分")
    selected["原排名"] = range(1, len(selected)+1)
    selected = selected.sort_values(["rs_score", "原排名", "code"], ascending=[False, True, True]).reset_index(drop=True)
    selected["RS排名"] = range(1, len(selected)+1)
    return selected


def overall_status(breadth: pd.DataFrame) -> str:
    if len(breadth) != 2 or set(breadth.market) != {"TWSE", "TPEX"} or breadth.up_pct.isna().any():
        return "資料不足"
    v = breadth.up_pct.tolist()
    if all(x < 15 for x in v):
        return "雙市場極弱（研究標籤）"
    if all(x >= 40 for x in v):
        return "雙市場較強（研究標籤）"
    if all(x < 40 for x in v):
        return "雙市場偏弱（研究標籤）"
    return "市場分歧（研究標籤）"


def snapshot_read(path):
    """Read previously exported, STATIC eight-name sample; no pretend live signal."""
    df = pd.read_csv(path, dtype={"代號": str}, encoding="utf-8-sig")
    required = {"市場", "代號", "名稱", "研究狀態", "2026-12-02收盤價", "RS分數",
                "MA20乖離百分比", "距支撐參考百分比", "成交量比"}
    if not required.issubset(df.columns):
        raise ValueError("靜態快照欄位不完整")
    if df.duplicated(["市場", "代號"]).any():
        raise ValueError("靜態快照重複股票")
    return df
