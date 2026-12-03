import unittest
import numpy as np
import pandas as pd
from unittest.mock import patch
from v24_historical_study import outcome, run_study, summarize, HORIZONS
from test_v24_trend_early_research import fixture

class TestHistoricalStudy(unittest.TestCase):
    def test_outcome_cost_and_drawdown(self):
        gross,net,mdd=outcome([100,120,90,110],cost_bps=60)
        self.assertAlmostEqual(gross,10)
        self.assertAlmostEqual(net,9.4)
        self.assertAlmostEqual(mdd,-25)

    def test_missing_price_no_imputation(self):
        for path in ([100,np.nan,110],[100,0,110],[]):
            self.assertTrue(all(np.isnan(x) for x in outcome(path)))

    def test_insufficient_mature_cohorts(self):
        raw,_=fixture(91)
        with self.assertRaises(ValueError):
            run_study(raw,min_twse=1,min_tpex=1)

    def test_mature_only_and_next_close(self):
        raw,days=fixture(95)
        rows,counts=run_study(raw,min_twse=1,min_tpex=1,max_signal_days=2)
        self.assertEqual(counts.date.unique().tolist(),days[-23:-21])
        bench=rows[rows.method.eq("liquid RS universe")]
        self.assertFalse(bench.empty)
        x=bench.iloc[0]
        i=days.index(x.date)
        close=raw[raw.code.eq(x.code)].set_index("date").close
        expected=(close.loc[days[i+1+x.horizon]]/close.loc[days[i+1]]-1)*100
        self.assertAlmostEqual(x.gross,expected)
        report=summarize(rows,counts)
        self.assertEqual(len(report),18)
        self.assertTrue((report.selected==report.valid+report.missing).all())

    def test_asof_ignores_future(self):
        raw,days=fixture(95)
        a,b=run_study(raw,asof=days[-2],min_twse=1,min_tpex=1,max_signal_days=1)
        c,d=run_study(raw[raw.date<=days[-2]],min_twse=1,min_tpex=1,max_signal_days=1)
        pd.testing.assert_frame_equal(a,c)
        pd.testing.assert_frame_equal(b,d)

    def test_empty_and_missing_counts(self):
        rows=pd.DataFrame([dict(date="2026-01-01",method="趨勢醞釀",horizon=5,net=np.nan,mdd=np.nan)])
        counts=pd.DataFrame([dict(date="2026-01-01",method="趨勢醞釀",selected=1,rs_blocked=False)])
        s=summarize(rows,counts)
        x=s[(s.method=="趨勢醞釀") & (s.horizon==5)].iloc[0]
        self.assertEqual(x.missing,1)
        self.assertEqual(x.valid,0)
        self.assertTrue(np.isnan(x.mean_daily_net_pct))

if __name__=="__main__":
    unittest.main()
