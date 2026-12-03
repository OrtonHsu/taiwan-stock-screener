"""Embedded RS research view using the existing production market DataFrame.

No new connection, credential, SQL statement, database writes or trading action.
The V2.1 entry plan is passed in unchanged and RS only changes display order.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from v23_rs_research import prepare_prices, compute_rs
from v23_rs_dashboard_core import (
    annotate_plans,
    breadth_by_market,
    original_vs_rs_rank,
    overall_status,
)


def _table(frame: pd.DataFrame, column_labels: dict, limit: int = 25) -> None:
    columns = [name for name in column_labels if name in frame.columns]
    if not columns:
        st.info("沒有可顯示的行情欄位。")
        return
    st.dataframe(
        frame.head(limit)[columns].rename(columns=column_labels),
        hide_index=True, use_container_width=True,
    )


def render_rs_tab(prices: pd.DataFrame, complete_days, asof: str, plans: pd.DataFrame) -> None:
    """Research-only overlay. Fail closed if market data is incomplete."""
    st.subheader("📈 RS 強勢股觀察")
    st.caption(
        "直接沿用本網站已載入的 Supabase 盤後行情，不需要第二個網站或資料庫帳號。"
        "RS 只供觀察，不改動 V2.1 候選資格、V2.2 驗證、模擬持倉或自動下單。"
    )
    days = sorted(set(str(day) for day in complete_days))
    if len(days) < 65:
        st.warning("完整雙市場交易日不足 65 日，暫不產生 RS 排名。")
        return

    # Keep only the most recent 90 already-validated market sessions,
    # avoiding a second full database read or unnecessarily large transforms.
    recent = prices.loc[
        prices["date"].isin(days[-90:]),
        ["date", "market", "code", "name", "close", "volume", "amount"],
    ].copy()
    try:
        clean, valid_days = prepare_prices(recent, asof=asof)
        ranked = compute_rs(clean, valid_days)
        breadth = breadth_by_market(clean, valid_days)
        if ranked.empty:
            st.warning("目前沒有具備 61 日連續完整行情的股票，無法計算 RS。")
            return
    except Exception:
        st.error("RS 行情完整性檢查或計算失敗，已停止顯示排名；正式選股不受影響。")
        return

    a, b, c, d = st.columns(4)
    a.metric("最新完整交易日", valid_days[-1])
    b.metric("RS 有效股票", f"{len(ranked):,}")
    c.metric("V2.1 原始候選", int((plans["decision"] == "趨勢進場研究候選").sum())
             if plans is not None and "decision" in plans else 0)
    d.metric("市場廣度", overall_status(breadth))
    by_market = breadth.set_index("market")
    x, y = st.columns(2)
    x.metric("上市上漲比例", f"{by_market.loc['TWSE', 'up_pct']:.2f}%")
    y.metric("上櫃上漲比例", f"{by_market.loc['TPEX', 'up_pct']:.2f}%")
    st.caption("市場廣度僅作研究觀察，不控制原有進場訊號。RS 使用 20 日百分位 60% + 60 日百分位 40%，尚未完成前瞻績效驗證。")

    overlay = pd.DataFrame()
    candidate = pd.DataFrame()
    comparison_error = False
    if plans is not None and not plans.empty:
        try:
            overlay = annotate_plans(plans, ranked)
            candidate = original_vs_rs_rank(overlay)
        except Exception:
            comparison_error = True

    tab_candidates, tab_waiting, tab_leaders = st.tabs([
        "① V2.1 候選 × RS", "② 等待確認與追價風險", "③ 全市場 RS 領漲",
    ])
    with tab_candidates:
        if comparison_error:
            st.warning("部分 V2.1 候選缺少完整 61 日 RS，已暫停重新排名，沒有補零或放寬資格。")
        elif candidate.empty:
            st.info("目前沒有通過原版 V2.1 嚴格進場條件的股票；RS 高分不等於可進場。")
        else:
            _table(candidate, {
                "market": "市場", "code": "代號", "name": "名稱",
                "stage": "型態", "原排名": "原 V2.1 順序", "RS排名": "RS 順序",
                "rs_score": "RS 分數", "ret20_pct": "近 20 日漲幅%",
                "ret60_pct": "近 60 日漲幅%", "support_distance_pct": "距支撐%",
                "volume_ratio": "量比", "next_session_check": "隔日確認條件",
            })
            st.download_button(
                "下載 V2.1 × RS 研究表", candidate.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"rs_v21_candidates_{asof}.csv", mime="text/csv", key="main_rs_candidates",
            )

    with tab_waiting:
        if overlay.empty:
            st.info("目前沒有可供交叉比對的 V2.1 觀察清單。")
        else:
            choice = st.radio(
                "研究狀態", ["全部", "等待確認", "暫不追價"],
                horizontal=True, key="main_rs_stage_filter",
            )
            observed = overlay[overlay["decision"].isin(["等待確認", "暫不追價"])].copy()
            if choice != "全部":
                observed = observed[observed["decision"].eq(choice)]
            observed = observed.sort_values(["rs_score", "code"], ascending=[False, True],
                                            na_position="last")
            st.metric("觀察股票", len(observed))
            if observed.empty:
                st.info("目前沒有此分類股票。")
            else:
                _table(observed, {
                    "market": "市場", "code": "代號", "name": "名稱",
                    "decision": "V2.1 狀態", "stage": "型態", "rs_score": "RS 分數",
                    "close": "收盤價", "extension_pct": "MA20 乖離%",
                    "support_distance_pct": "距支撐%", "volume_ratio": "量比",
                    "reason": "觀察原因",
                }, limit=30)
            st.caption("缺少 RS 的股票不會被視為低分；請依原本 V2.1 條件判斷。")

    with tab_leaders:
        joined = ranked.copy()
        if not overlay.empty:
            joined = joined.merge(
                overlay[["market", "code", "decision", "stage"]],
                on=["market", "code"], how="left", validate="one_to_one",
            )
        else:
            joined["decision"] = pd.NA
            joined["stage"] = pd.NA
        joined["decision"] = joined["decision"].fillna("未進入 V2.1 初篩")
        number = st.select_slider("顯示檔數", options=[10, 20, 30, 50, 100],
                                  value=20, key="main_rs_leader_count")
        _table(joined, {
            "market": "市場", "code": "代號", "name": "名稱",
            "rs_score": "RS 分數", "ret20_pct": "20 日漲幅%",
            "ret60_pct": "60 日漲幅%", "decision": "V2.1 狀態", "stage": "型態",
        }, limit=number)
        st.warning("領漲排名並非進場建議。大漲股票可能已過度遠離均線與支撐，不能因 RS 高分直接追價。")
        st.download_button(
            "下載全市場 RS 排名", joined.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"rs_market_{asof}.csv", mime="text/csv", key="main_rs_leaders",
        )

    st.caption("資料使用目前完整收盤日，不含盤中資訊；歷史收盤價尚未全面還原除權息，證券類型仍可能有未驗證分類。")
