import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from v26_prospective_core import daily_snapshot,advance
from v26_prospective_tracker import target_date
from tw_market_calendar import market_is_open, expected_market_dates

C=[dict(market="TWSE",code="1101",name="test")]
KEY=("TWSE","1101")

class TestProspective(unittest.TestCase):
    def test_three_identical_arms_with_weights(self):
        x=daily_snapshot("2026-12-04",None,C,{},"caution")
        self.assertEqual([p["weight"] for p in x["new"]],[1,.5,.5])
        self.assertEqual(len(x["active"]),3)
        self.assertTrue(all(p["status"]=="pending_entry" for p in x["active"]))

    def test_stress_cash_is_recorded(self):
        x=daily_snapshot("2026-12-04",None,C,{},"stress")
        self.assertEqual(len(x["active"]),1)
        self.assertEqual([p["status"] for p in x["finished"]],["cash","cash"])

    def test_next_close_and_gap(self):
        x=daily_snapshot("2026-12-04",None,C,{},"normal")
        x=daily_snapshot("2026-12-07",x,[],{KEY:(100,101)},"normal")
        self.assertTrue(all(p["status"]=="open" for p in x["active"]))
        x=daily_snapshot("2026-12-08",x,[],{KEY:(94,96)},"normal")
        self.assertEqual([p["status"] for p in x["active"]],["open","pending_exit","pending_exit"])
        x=daily_snapshot("2026-12-09",x,[],{KEY:(90,95)},"normal")
        self.assertEqual(len(x["active"]),1)
        self.assertTrue(all(abs(p["net"]+10.6)<1e-9 for p in x["finished"]))

    def test_no_backfill_after_missed_day(self):
        x=daily_snapshot("2026-12-04",None,C,{},"normal")
        y=daily_snapshot("2026-12-08",x,[],{KEY:(100,95)},"normal",missed_days=["2026-12-07"])
        self.assertFalse(y["active"])
        self.assertEqual(len(y["finished"]),3)
        self.assertTrue(all(p["status"]=="invalid" for p in y["finished"]))
        self.assertEqual(y["missed_days"],["2026-12-07"])

    def test_missing_close_not_fabricated(self):
        x=daily_snapshot("2026-12-04",None,C,{},"normal")
        y=daily_snapshot("2026-12-07",x,[],{},"normal")
        self.assertEqual(len(y["finished"]),3)
        self.assertTrue(all("entry" not in p for p in y["finished"]))

    def test_duplicate_and_unknown_rejected(self):
        x=daily_snapshot("2026-12-04",None,C,{},"normal")
        for args in [("2026-12-03",None,C,{},"normal"),("2026-12-04",x,C,{},"normal"),("2026-12-07",x,C,{},"unknown"),("2026-12-07",x,C+C,{},"normal")]:
            with self.assertRaises(ValueError):
                daily_snapshot(*args)

    def test_horizon_and_no_future_exit(self):
        p=daily_snapshot("2026-12-04",None,C,{},"normal")["active"][0]
        p=advance(p,"2026-12-07",100,101,"normal")
        for i in range(1,11):
            p=advance(p,f"2026-12-{7+i:02d}",110,111,"stress")
            self.assertEqual(p["status"],"closed" if i==10 else "open")
        self.assertAlmostEqual(p["net"],9.4)

    def test_verified_typhoon_closures(self):
        self.assertFalse(market_is_open("2026-07-10"))
        self.assertFalse(market_is_open("2026-10-23"))
        self.assertEqual(expected_market_dates("2026-07-09","2026-07-13"),["2026-07-09","2026-07-13"])

    def test_calendar_write_guard(self):
        tz=ZoneInfo("Asia/Taipei")
        for day,hour in [(3,17),(4,15),(5,17)]:
            with self.assertRaises(RuntimeError):
                target_date(datetime(2026,12,day,hour,tzinfo=tz),True)
        self.assertEqual(target_date(datetime(2026,12,4,17,tzinfo=tz),True),"2026-12-04")

if __name__=="__main__":
    unittest.main()
