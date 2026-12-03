import unittest
import numpy as np
import pandas as pd
from v25_exit_risk_study import evaluate_exit, summarize, RULES

class TestExit(unittest.TestCase):
    def run_path(self,p,rule,ma10=None,ma20=None,risk=None):
        n=len(p)
        return evaluate_exit(p,ma10 if ma10 is not None else [80]*n,ma20 if ma20 is not None else [80]*n,risk if risk is not None else ["normal"]*n,rule)

    def test_hold_cost_and_drawdown(self):
        net,mdd,held,reason=self.run_path([100,120,90,110],"hold")
        self.assertAlmostEqual(net,9.4)
        self.assertAlmostEqual(mdd,-25)
        self.assertEqual((held,reason),(3,"horizon"))

    def test_stop_next_close_gap(self):
        net,mdd,held,reason=self.run_path([100,97,91,110],"stop3")
        self.assertAlmostEqual(net,-9.6)
        self.assertEqual((held,reason),(2,"stop3"))

    def test_stop_thresholds_separate(self):
        p=[100,96,95,92,89,105]
        self.assertEqual(self.run_path(p,"stop3")[2],2)
        self.assertEqual(self.run_path(p,"stop5")[2],3)
        self.assertEqual(self.run_path(p,"stop8")[2],4)

    def test_ma_exit_next_close(self):
        p=[100,99,96,105]
        self.assertEqual(self.run_path(p,"ma10",ma10=[101,100,100,100])[2],2)
        self.assertEqual(self.run_path(p,"ma20",ma20=[90,90,90,90])[2],3)

    def test_trail_activation_and_next_close(self):
        p=[100,110,104,101,115]
        net,_,held,reason=self.run_path(p,"trail5_after8")
        self.assertEqual((held,reason),(3,"trail5_after8"))
        self.assertAlmostEqual(net,.4)
        self.assertEqual(self.run_path([100,107,100,99],"trail5_after8")[3],"horizon")

    def test_market_stress_not_entry_day(self):
        p=[100,101,99,90,95]
        risk=["stress","normal","stress","normal","normal"]
        self.assertEqual(self.run_path(p,"market_stress",risk=risk)[2],3)

    def test_no_future_trigger_or_exit_fill(self):
        a=self.run_path([100,94,92,150,200],"stop5")
        b=self.run_path([100,94,92,20,10],"stop5")
        self.assertEqual(a,b)

    def test_missing_data_for_all_rules(self):
        for rule in RULES:
            self.assertTrue(np.isnan(self.run_path([100,94,np.nan,105],rule)[0]))
            self.assertTrue(np.isnan(self.run_path([100,94,90,105],rule,risk=["normal","unknown","normal","normal"])[0]))

    def test_common_cohort_and_gate(self):
        method="V2.1 original"
        counts=pd.DataFrame([dict(date=d,method=method,selected=n,rs_blocked=False) for d,n in zip(["a","b","c"],[1,1,0])])
        samples=pd.DataFrame([dict(date=d,method=method,horizon=5,rule=rule,net=(np.nan if d=="b" else 4 if rule=="hold" else 2),mdd=-5,held=5 if rule=="hold" else 2) for d in ["a","b"] for rule in RULES])
        metrics=pd.DataFrame(dict(date=["a","b","c"],level=["caution","normal","normal"]))
        report=summarize(samples,counts,metrics,{"development":["a","b","c"]})
        x=report[(report.method==method)&(report.horizon==5)&(report.gate=="half_caution")].set_index("rule")
        self.assertTrue(x.paired_days.eq(2).all())
        self.assertTrue(x.excluded_days.eq(1).all())
        self.assertAlmostEqual(x.loc["hold","mean_net"],1)
        self.assertAlmostEqual(x.loc["stop3","delta_vs_hold_pp"],-.5)

if __name__=="__main__":
    unittest.main()
