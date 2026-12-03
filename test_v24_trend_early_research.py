"""Offline research checks. No credentials or network."""
import unittest
import numpy as np
import pandas as pd
from v24_trend_early_research import research, classify
from v23_rs_research import prepare_prices, compute_rs

def fixture(n=85):
    days=pd.bdate_range("2026-06-01",periods=n).strftime("%Y-%m-%d").tolist()
    rows=[]
    for i,d in enumerate(days):
        for market,code,k in [("TWSE","1101",1),("TWSE","1102",2),("TPEX","4101",3),("TPEX","4102",4)]:
            close=100+i*k*0.07+max(i-65,0)**2*(5-k)*0.004
            rows.append(dict(date=d,market=market,code=code,name=code,close=close,volume=1_000_000,amount=100_000_000))
    return pd.DataFrame(rows),days

class TestV24(unittest.TestCase):
    def test_asof_ignores_future_and_keeps_input(self):
        raw,days=fixture()
        copy=raw.copy(deep=True)
        a=research(raw,asof=days[-4],min_twse=1,min_tpex=1)
        b=research(raw[raw.date<=days[-4]],min_twse=1,min_tpex=1)
        pd.testing.assert_frame_equal(a,b)
        pd.testing.assert_frame_equal(raw,copy)
        self.assertTrue((a.date==days[-4]).all())

    def test_past_rank_matches_independent_asof(self):
        raw,days=fixture()
        out=research(raw,min_twse=1,min_tpex=1)
        clean,past=prepare_prices(raw,asof=days[-11],min_twse=1,min_tpex=1)
        expected=compute_rs(clean,past).set_index(["market","code"]).rs_score
        actual=out.set_index(["market","code"]).rs_10ago
        pd.testing.assert_series_equal(actual.sort_index(),expected.sort_index(),check_names=False)
        self.assertTrue(np.allclose(out.rs_delta5,out.rs_score-out.rs_5ago))

    def test_missing_old_observation_is_not_imputed(self):
        raw,days=fixture()
        raw=raw[~((raw.code=="1101") & (raw.date==days[-70]))]
        out=research(raw,min_twse=1,min_tpex=1)
        self.assertEqual(out.loc[out.code.eq("1101"),"research_stage"].iloc[0],"資料不足")

    def test_insufficient_days_and_duplicate_fail(self):
        raw,_=fixture(70)
        with self.assertRaises(ValueError):
            research(raw,min_twse=1,min_tpex=1)
        raw,_=fixture()
        with self.assertRaises(ValueError):
            research(pd.concat([raw,raw.iloc[:1]]),min_twse=1,min_tpex=1)

    def test_labels_and_risk_priority(self):
        self.assertEqual(classify(65,5,8,1,2,1,.7,-3,-4),"趨勢醞釀")
        self.assertEqual(classify(75,5,8,3,2,1,2,1,0),"趨勢啟動")
        self.assertEqual(classify(90,0,1,2,2,1,1,-3,-3),"趨勢延續")
        self.assertEqual(classify(99,8,12,12,2,1,2,1,0),"風險觀察")
        self.assertEqual(classify(99,np.nan,12,1,2,1,2,1,0),"資料不足")

    def test_liquidity_guard(self):
        raw,_=fixture()
        out=research(raw,min_twse=1,min_tpex=1,min_turnover=200_000_000)
        self.assertTrue(out.research_stage.eq("流動性不足").all())

    def test_historical_universe_not_filtered_by_today(self):
        raw,days=fixture()
        # A name present at t-10 but missing the latest observation still ranks historically.
        raw=raw[~((raw.code=="1102") & (raw.date==days[-1]))]
        out=research(raw,min_twse=1,min_tpex=1)
        clean,past=prepare_prices(raw,asof=days[-11],min_twse=1,min_tpex=1)
        expected=compute_rs(clean,past).set_index(["market","code"]).rs_score
        for x in out.itertuples():
            self.assertAlmostEqual(x.rs_10ago,expected.loc[(x.market,x.code)])
        self.assertNotIn("1102",out.code.tolist())

if __name__=="__main__":
    unittest.main()
