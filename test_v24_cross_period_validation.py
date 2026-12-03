import unittest
import numpy as np
import pandas as pd
from v24_cross_period_validation import partition_days, controls

class TestCrossPeriod(unittest.TestCase):
    def test_purge_overlapping_outcomes(self):
        days=pd.bdate_range("2026-01-01",periods=100).strftime("%Y-%m-%d").tolist()
        groups=partition_days(days,days[:79],days[40],days[50])
        self.assertEqual(groups["earlier_purged"],days[:19])
        self.assertEqual(groups["development"],days[40:51])
        self.assertEqual(groups["later_purged"],days[72:79])
        self.assertEqual(groups["embargo"],days[19:40]+days[51:72])

    def test_immature_fails(self):
        days=pd.bdate_range("2026-01-01",periods=60).strftime("%Y-%m-%d").tolist()
        with self.assertRaises(ValueError):
            partition_days(days,days[10:50],days[20],days[45])

    def test_matched_exposure(self):
        report=pd.DataFrame([
            dict(method="base",horizon=5,policy="unfiltered",mean_cohort_net_pct=-2.,mean_exposure_on_signals=1.),
            dict(method="base",horizon=5,policy="half_caution",mean_cohort_net_pct=-.5,mean_exposure_on_signals=.7)])
        out=controls(report).set_index("policy")
        self.assertAlmostEqual(out.loc["half_caution","matched_exposure_net"],-1.4)
        self.assertAlmostEqual(out.loc["half_caution","timing_edge_pp"],.9)
        self.assertAlmostEqual(out.loc["unfiltered","timing_edge_pp"],0)

    def test_no_signal_remains_unknown_matched(self):
        report=pd.DataFrame([dict(method="base",horizon=5,policy="unfiltered",mean_cohort_net_pct=0.,mean_exposure_on_signals=np.nan)])
        self.assertTrue(np.isnan(controls(report).iloc[0].timing_edge_pp))

if __name__=="__main__":
    unittest.main()
