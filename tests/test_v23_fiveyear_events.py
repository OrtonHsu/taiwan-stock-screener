"""Offline validation of five-year V2.3 isolated event-research utilities."""
import csv
import tempfile
import unittest
from pathlib import Path
from v23_fiveyear_events import (
    select_nonoverlap, required_window_days, index_months, months_cached,
    compute_outcome, load_signals,
)


class FiveYearTests(unittest.TestCase):
    def test_cooldown_uses_last_selected(self):
        days=[f"2021-01-{x:02d}" for x in range(1,25)]
        signals=[days[0],days[5],days[11],days[12]]
        self.assertEqual(select_nonoverlap(signals,days),[days[0],days[11]])

    def test_duplicate_signal_rejected(self):
        with self.assertRaisesRegex(ValueError,"Duplicate signal"):
            select_nonoverlap(["2021-01-04"]*2,["2021-01-04"])

    def test_future_eleven_sessions_required(self):
        days=[f"2021-01-{x:02d}" for x in range(1,13)]
        windows=required_window_days([days[0]],days)
        self.assertEqual(len(windows[days[0]]),12)

    def test_insufficient_future_rejected(self):
        with self.assertRaisesRegex(ValueError,"Insufficient"):
            required_window_days(["2021-01-11"],["2021-01-11","2021-01-12"])

    def test_months_across_boundary(self):
        months=index_months({"2021-01-29":["2021-01-29","2021-02-01"]})
        self.assertEqual(months,["202101","202102"])

    def test_local_cache_incomplete_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"TWSE_FMTQIK_202101.json").write_text("{}",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"Incomplete"):
                months_cached(Path(tmp),["202101"])

    def test_next_close_not_signal_close(self):
        days=[f"2021-01-{x:02d}" for x in range(1,13)]
        closes={d:100.0 for d in days}
        closes[days[0]]=100.0
        closes[days[1]]=90.0
        closes[days[6]]=99.0
        out=compute_outcome(days[0],days,closes,5)
        self.assertNotEqual(out["signal_close_end_return_pct"],
                            out["next_close_end_return_pct"])
        self.assertEqual(out["next_close_end_return_pct"],10.0)
        self.assertEqual(out["assumed_tradable_fill"],"False")

    def test_next_close_mdd(self):
        days=[f"2021-01-{x:02d}" for x in range(1,13)]
        prices=[100,110,120,90,100,105,115,112,119,121,100,110]
        out=compute_outcome(days[0],days,dict(zip(days,map(float,prices))),5)
        self.assertAlmostEqual(out["next_close_max_drawdown_pct"],-25.0)

    def test_missing_index_date_rejected(self):
        days=[f"2021-01-{x:02d}" for x in range(1,13)]
        with self.assertRaisesRegex(ValueError,"Missing official index"):
            compute_outcome(days[0],days,{days[0]:100},5)

    def test_validate_breadth_and_ensure_no_gating(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"b.csv"
            days=["2021-01-04","2021-01-05"]
            with path.open("w",newline="",encoding="utf-8") as fp:
                writer=csv.DictWriter(fp,fieldnames=[
                    "trade_date","market","breadth_ratio","comparable",
                    "advancing","declining","unchanged","can_gate_entries"])
                writer.writeheader()
                for day in days:
                    for market in ("TWSE","TPEX"):
                        writer.writerow(dict(trade_date=day,market=market,
                            breadth_ratio="0.100000",comparable=10,
                            advancing=1,declining=9,unchanged=0,
                            can_gate_entries="False"))
            self.assertEqual(load_signals(path,days),days)

    def test_missing_pair_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"b.csv"
            path.write_text("trade_date,market,breadth_ratio,comparable,advancing,declining,unchanged,can_gate_entries\n2021-01-04,TWSE,0.1,10,1,9,0,False\n",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"incomplete"):
                load_signals(path,["2021-01-04"])


if __name__=="__main__":
    unittest.main()
