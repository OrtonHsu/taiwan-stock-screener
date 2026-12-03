import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from v26_prospective_tracker import scheduled_target
from v26_prospective_core import daily_snapshot,VERSION
from v26_prospective_report import summarize

TZ=ZoneInfo("Asia/Taipei")
C=[dict(market="TWSE",code="1101",name="test")]

class TestDeployment(unittest.TestCase):
    def test_schedule_guards(self):
        self.assertIsNone(scheduled_target(datetime(2026,12,5,18,tzinfo=TZ)))
        self.assertIsNone(scheduled_target(datetime(2026,12,25,18,tzinfo=TZ)))
        self.assertEqual(scheduled_target(datetime(2026,12,4,18,tzinfo=TZ)),"2026-12-04")
        with self.assertRaises(RuntimeError):
            scheduled_target(datetime(2026,12,4,15,tzinfo=TZ))

    def test_empty_and_pending(self):
        self.assertIsNone(summarize([])["mean_paired_cohort_net_pct"]["A"])
        s=daily_snapshot("2026-12-04",None,C,{},"stress")
        r=summarize([s])
        self.assertEqual(r["pending_cohort_days"],1)
        self.assertEqual(r["completed_cohort_days"],0)

    def test_paired_cash_and_weight(self):
        s=daily_snapshot("2026-12-04",None,C,{},"caution")
        end=dict(version=VERSION,date="2026-12-21",candidate_count=0,new=[],finished=[dict(p,status="closed",net=2.) for p in s["new"]])
        r=summarize([s,end])
        self.assertEqual(r["mean_paired_cohort_net_pct"],{"A":2.,"B":1.,"C":1.})
        self.assertEqual(r["no_candidate_days"],1)

    def test_invalid_excludes_all_arms(self):
        s=daily_snapshot("2026-12-04",None,C,{},"normal")
        end=dict(version=VERSION,date="2026-12-07",candidate_count=0,new=[],finished=[dict(s["new"][0],status="invalid")],missed_days=["2026-12-04"])
        r=summarize([s,end])
        self.assertEqual(r["invalid_cohort_days"],1)
        self.assertEqual(r["completed_cohort_days"],0)

if __name__=="__main__":
    unittest.main()
