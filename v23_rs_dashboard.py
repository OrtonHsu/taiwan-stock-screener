"""Standalone Streamlit RS research preview; NEVER changes production app.py.

Run: python -m streamlit run v23_rs_dashboard.py
Without DATABASE_URL, it explicitly displays ONLY a dated eight-stock snapshot.
With a locally configured DATABASE_URL / Streamlit secret, SELECT ONLY from
public.prices and compute the original V2.1 candidates without changes.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from v23_rs_dashboard_core import (
    annotate_plans, breadth_by_market, original_vs_rs_rank,
    overall_status, snapshot_read,
)
from v23_rs_research import prepare_prices, compute_rs, load_prices

st.set_page_config(page_title="台股｜RS 強勢股研究", page_icon="📈", layout="wide")
st.title("📈 RS 強勢股觀察｜V2.3 研究預覽")
st.caption("獨立研究版 · 不修改 V2.1／V2.2 · 不自動下單 · 僅供盤後觀察")


def get_dsn() -> str:
    env = os.getenv("DATABASE_URL", "").strip()
    if env:
        return env
    try:
        return str(st.secrets.get("DATABASE_URL", "")).strip()
    except (KeyError, FileNotFoundError, OSError):
        return ""
    except Exception:
        return ""


@st.cache_data(ttl=900, show_spinner=False)
def research_live(dsn: str, asof: str):
    """Cache read-only market data 15 minutes; never cache or persist writes."""
    from entry_timing import evaluate_entry_timing
    from trend_following import plan_trend_entries

    data, source = load_prices(database_url=dsn, asof=asof)
    clean, days = prepare_prices(data, asof=asof)
    scores = compute_rs(clean, days)
    if scores.empty:
        raise ValueError("沒有足夠連續交易日的 RS 股票")
    timing = evaluate_entry_timing(clean, days)
    plans = plan_trend_entries(timing)
    merged = annotate_plans(plans, scores)
    candidates = original_vs_rs_rank(merged)
    breadth = breadth_by_market(clean, days)
    return source, days[-1], len(days), scores, merged, candidates, breadth


def fmt_table(df: pd.DataFrame, columns: dict[str, str], *, count=30):
    shown = [col for col in columns if col in df.columns]
    if not shown:
        st.info("沒有符合條件的資料")
        return
    st.dataframe(df.head(count)[shown].rename(columns=columns), hide_index=True, use_container_width=True)


def small_download(df: pd.DataFrame, filename: str, key: str):
    st.download_button("下載此表 CSV", data=df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=filename, mime="text/csv", key=key)


def static_preview() -> None:
    st.warning("目前顯示的是 2026-12-02 固定研究快照，不是今日行情，也不會自動更新。")
    file = Path(__file__).resolve().with_name("v23_rs_watch_20261202.csv")
    if not file.is_file():
        st.error("缺少靜態樣本 v23_rs_watch_20261202.csv。請完整解壓縮研究包。")
        return
    try:
        frame = snapshot_read(file)
    except Exception:
        st.error("靜態快照資料格式無法驗證。")
        return
    x, y, z = st.columns(3)
    x.metric("資料日期", "2026/12/02")
    y.metric("上市上漲比例", "19.24%")
    z.metric("上櫃上漲比例", "23.19%")
    st.subheader("等待確認觀察名單（歷史快照）")
    st.caption("8 檔來自先前唯讀 SQL 研究快照；不等同當日 V2.1 完整進場候選")
    selection = st.radio("狀態", ["全部", "等待止跌確認", "等待突破確認"], horizontal=True)
    if selection != "全部":
        frame = frame[frame["研究狀態"].eq(selection)]
    st.dataframe(frame, use_container_width=True, hide_index=True)
    st.caption("注意：靜態模式只有 8 檔觀察股，無法計算今日全市場 RS 或驗證今日 V2.1 候選。")
    st.info("要看到每天自動更新的完整排名，需讓研究版連接既有 Supabase 的唯讀行情來源；不用在聊天室提供密碼。")


def live_preview(dsn: str) -> None:
    asof = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    if st.sidebar.button("重新整理研究資料"):
        research_live.clear()
        st.rerun()
    with st.spinner("讀取完整市場行情並計算 RS 與原版 V2.1 分類..."):
        try:
            source, latest, days, rs, plans, original, breadth = research_live(dsn, asof)
        except Exception:
            # Never surface connection strings or driver exception details.
            st.error("研究行情讀取／計算失敗。請確認研究版資料庫連線、行情覆蓋與選股模組；原版系統未受影響。")
            return
    market = breadth.set_index("market")
    z1, z2, z3, z4 = st.columns(4)
    z1.metric("最新完整市場日", latest)
    z2.metric("RS 有效股票", f"{len(rs):,}")
    z3.metric("原版 V2.1 研究候選", len(original))
    z4.metric("市場廣度", overall_status(breadth))
    if latest != asof:
        st.info(f"目前使用 {latest} 收盤的完整市場行情；今天（台灣時間 {asof}）尚無可用的完整市場行情或休市。")
    a, b = st.columns(2)
    a.metric("上市上漲家數比例", f"{market.loc['TWSE','up_pct']:.2f}%")
    b.metric("上櫃上漲家數比例", f"{market.loc['TPEX','up_pct']:.2f}%")
    st.caption(f"資料來源：{source}；雙市場完整交易日 {days} 天。市場廣度僅研究標籤，不能自動阻止買進。")

    tab1, tab2, tab3 = st.tabs(["① V2.1 候選 × RS", "② 等待／追價風險", "③ 全市場 RS 領漲"])
    with tab1:
        st.subheader("原版進場候選：只改顯示順序、不改資格")
        if original.empty:
            st.info("最新完整市場日沒有通過原版 V2.1 嚴格進場條件的股票；不能為了增加名單而放寬門檻。")
        else:
            fmt_table(original, {
                "market":"市場", "code":"代號", "name":"名稱", "stage":"型態",
                "原排名":"原 V2.1 順序", "RS排名":"RS 順序", "rs_score":"RS 分數",
                "ret20_pct":"20 日漲幅%", "ret60_pct":"60 日漲幅%",
                "support_distance_pct":"距支撐%", "volume_ratio":"量比",
                "next_session_check":"隔日確認條件",
            })
            small_download(original, f"rs_v21_candidates_{latest}.csv", "download_candidate")
        st.caption("即使有候選，仍須下一個交易日確認；RS 分數不是勝率或買入指令。")

    with tab2:
        st.subheader("待確認與暫不追價（原始 V2.1 分類）")
        states = ["等待確認", "暫不追價"]
        choice = st.radio("觀察分類", states, horizontal=True)
        subset = plans[plans.decision.eq(choice)].sort_values(
            ["rs_score", "code"], ascending=[False, True], na_position="last"
        ) if not plans.empty else plans
        st.metric("符合此分類的股票", len(subset))
        if subset.empty:
            st.info("這個分類目前沒有股票")
        else:
            limit = st.slider("顯示數量", 5, 50, 20, 5)
            fmt_table(subset, {
                "market":"市場", "code":"代號", "name":"名稱", "stage":"型態",
                "rs_score":"RS 分數", "close":"收盤", "volume_ratio":"量比",
                "extension_pct":"MA20 乖離%", "support_distance_pct":"距支撐%",
                "reason":"未達條件原因", "next_session_check":"隔日確認條件",
            }, count=limit)
            small_download(subset, f"rs_{choice}_{latest}.csv", f"download_{choice}")
        st.caption("RS 未滿 61 日連續行情者保留空白，不補零、不製造排名。")

    with tab3:
        st.subheader("全市場 RS 強勢排名（僅觀察，並非進場候選）")
        st.caption("RS = 20 日全市場漲幅百分位 × 60% ＋ 60 日漲幅百分位 × 40%，未經策略驗證")
        limit = st.slider("領漲股數量", 10, 100, 30, 10)
        choices = rs.merge(
            plans[["market","code","decision","stage"]] if not plans.empty
            else pd.DataFrame(columns=["market","code","decision","stage"]),
            on=["market","code"], how="left", validate="one_to_one",
        )
        choices["decision"] = choices["decision"].fillna("未進入 V2.1 初篩")
        fmt_table(choices, {
            "market":"市場", "code":"代號", "name":"名稱", "rs_score":"RS 分數",
            "ret20_pct":"20 日漲幅%", "ret60_pct":"60 日漲幅%",
            "decision":"原版 V2.1 狀態", "stage":"型態",
        }, count=limit)
        small_download(choices, f"rs_all_watch_{latest}.csv", "download_all")
        st.warning("高 RS 股票可能已大幅遠離支撐，未通過 V2.1 條件前不視為可進場。")

    with st.expander("研究方法與限制"):
        st.write("盤後資料不含盤中成交機會。收盤價未全面還原除權息；證券類型分類仍未驗證，可能包含非普通股。")
        st.write("所有計算使用截至最新完整市場日的行情；不使用未來價格。")
        st.write("V2.3 市場廣度與 RS 只是觀察研究，沒有進場控制權；正式績效仍須前瞻 5／10／20 日驗證。")
        st.code("RESEARCH_ONLY: True\nENTRY_GATING_ENABLED: False\nDATABASE_WRITES: 0\nAUTOMATIC_ORDERS: False")


with st.sidebar:
    st.header("🔎 研究資料模式")
    st.caption("與正式台股系統完全獨立")
    available = bool(get_dsn())
    options = ["靜態快照（離線展示）"]
    if available:
        options.insert(0, "既有行情唯讀更新")
    mode = st.selectbox("資料來源", options)
    st.caption("本程式不包含上傳、修改行情、改寫持倉或自動下單功能。")

if mode.startswith("既有行情"):
    live_preview(get_dsn())
else:
    static_preview()

st.divider()
st.caption("V2.3 RS 研究預覽｜不更動 GitHub main、Supabase、V2.1 或 V2.2。這不是投資建議。")
