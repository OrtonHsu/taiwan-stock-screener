import unittest
import numpy as np
import pandas as pd
from v25_composite_exit_study import combine, report, RULES, METHOD

def samples():
    return pd.DataFrame([dict(date="a",method=METHOD,market="TWSE",code="1101",horizon=h,rule=r,held=min(n,h),net=v,mdd=-5,reason=r) for h in (5,10,20) for r,n,v in [("hold",20,3),("stop5",4,-6),("ma20",3,-2),("market_stress",2,1)]])

class TestComposite(unittest.TestCase):
    def test_earliest_not_best_return(self):
        out=combine(samples())
        a=out[(out.horizon==10)].set_index("rule")
        self.assertEqual(a.loc["stop5_or_ma20","held"],3)
        self.assertEqual(a.loc["stop5_or_ma20","net"],-2)
        self.assertEqual(a.loc["stop5_ma20_or_stress","held"],2)
        self.assertEqual(a.loc["stop5_ma20_or_stress","net"],1)

    def test_missing_component_no_composite(self):
        s=samples()
        s.loc[(s.horizon==10)&(s.rule=="ma20"),"held"]=np.nan
        out=combine(s)
        self.assertFalse(((out.horizon==10)&(out.rule=="stop5_or_ma20")).any())

    def test_fixed5_holding(self):
        a=combine(samples())
        self.assertTrue(a[a.rule=="fixed5"].held.eq(5).all())
        self.assertEqual(set(a[a.rule=="fixed5"].horizon),{5,10,20})

    def test_duplicate_rejected(self):
        s=samples()
        with self.assertRaises(ValueError):
            combine(pd.concat([s,s.iloc[:1]]))

    def test_paired_report(self):
        counts=pd.DataFrame([dict(date="a",method=METHOD,selected=1,rs_blocked=False)])
        metrics=pd.DataFrame([dict(date="a",level="caution")])
        out=report(combine(samples()),counts,metrics,{"development":["a"]})
        a=out[(out.horizon==10)&(out.gate=="half_caution")].set_index("rule")
        self.assertEqual(set(a.index),set(RULES))
        self.assertTrue(a.paired_days.eq(1).all())
        self.assertEqual(a.loc["stop5_ma20_or_stress","mean_net"],.5)
        self.assertEqual(a.loc["hold","mean_net"],1.5)

if __name__=="__main__":
    unittest.main()
