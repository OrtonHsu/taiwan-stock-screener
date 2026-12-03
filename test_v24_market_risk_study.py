import unittest
import numpy as np
import pandas as pd
from v24_market_risk_study import market_metrics, exposure, compare
from test_v24_trend_early_research import fixture

class TestRiskStudy(unittest.TestCase):
    def test_future_does_not_change_metrics(self):
        raw,days=fixture()
        a=market_metrics(raw,asof=days[-4],min_twse=1,min_tpex=1)
        b=market_metrics(raw[raw.date<=days[-4]],min_twse=1,min_tpex=1)
        pd.testing.assert_frame_equal(a,b)

    def test_partial_breaks_continuity(self):
        raw,days=fixture()
        raw=raw[~((raw.date==days[-2])&(raw.market=="TPEX"))]
        m=market_metrics(raw,min_twse=1,min_tpex=1)
        self.assertEqual(m.iloc[-2].level,"unknown")
        self.assertEqual(m.iloc[-1].level,"unknown")

    def test_dual_market_comparability(self):
        raw,days=fixture()
        raw=raw[~((raw.date==days[-1])&(raw.code=="1101"))]
        m=market_metrics(raw,min_twse=1,min_tpex=1)
        self.assertEqual(m.iloc[-1].level,"unknown")

    def test_confirmed_stress_and_turnover(self):
        raw,days=fixture()
        raw.loc[raw.date==days[-2],"close"]=90
        raw.loc[raw.date==days[-1],"close"]=80
        m=market_metrics(raw,min_twse=1,min_tpex=1)
        self.assertEqual(m.iloc[-2].level,"stress")
        self.assertEqual(m.iloc[-1].level,"stress")
        self.assertTrue(m.iloc[-1].confirmed_stress)
        self.assertAlmostEqual(m.iloc[-1].turnover_ratio,1)

    def test_policy_exposure(self):
        self.assertEqual(exposure("stress",False,"block_stress"),0)
        self.assertEqual(exposure("caution",False,"half_caution"),.5)
        self.assertEqual(exposure("stress",False,"block_confirmed_stress"),1)
        self.assertEqual(exposure("stress",True,"block_confirmed_stress"),0)
        self.assertEqual(exposure("unknown",False,"half_caution"),0)
        self.assertEqual(exposure("unknown",False,"unfiltered"),1)

    def test_paired_cash_and_missing(self):
        method="V2.1 original"
        counts=pd.DataFrame([dict(date=d,method=method,selected=n,rs_blocked=False) for d,n in zip(["a","b","c","d"],[1,1,0,1])])
        rows=pd.DataFrame([dict(date=d,method=method,horizon=5,net=n,mdd=n) for d,n in zip(["a","b","d"],[-10,4,np.nan])])
        metrics=pd.DataFrame(dict(date=["a","b","c","d"],level=["stress","normal","normal","stress"],confirmed_stress=[True,False,False,True]))
        report=compare(rows,counts,metrics)
        r=report[(report.method==method)&(report.horizon==5)].set_index("policy")
        self.assertEqual(r.loc["unfiltered","paired_days"],3)
        self.assertEqual(r.loc["block_stress","excluded_days"],1)
        self.assertAlmostEqual(r.loc["unfiltered","mean_cohort_net_pct"],-2)
        self.assertAlmostEqual(r.loc["block_stress","mean_cohort_net_pct"],4/3)
        self.assertEqual(r.loc["block_stress","blocked_signal_days"],1)

if __name__=="__main__":
    unittest.main()
