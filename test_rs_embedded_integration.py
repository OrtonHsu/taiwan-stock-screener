"""Offline RS integration regression tests (no credentials, DB, network or orders)."""
import ast
import inspect
import unittest
from pathlib import Path

import pandas as pd

from v23_rs_research import prepare_prices, compute_rs
from v23_rs_dashboard_core import annotate_plans, breadth_by_market, original_vs_rs_rank


class RSIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = pd.bdate_range('2026-07-01', periods=70).strftime('%Y-%m-%d').tolist()
        rows = []
        for t, day in enumerate(cls.days):
            for market, codes in [('TWSE', ['1101', '1102', '1103']), ('TPEX', ['4101', '4102', '4103'])]:
                for j, code in enumerate(codes):
                    close = 100 + t * (j + 1) * .5
                    rows.append({'date': day, 'market': market, 'code': code, 'name': code,
                                 'close': close, 'volume': 100000.0, 'amount': 10000000.0})
        cls.raw = pd.DataFrame(rows)

    def test_complete_data_and_rs(self):
        clean, dates = prepare_prices(self.raw, min_twse=2, min_tpex=2)
        self.assertEqual(len(dates), 70)
        ranked = compute_rs(clean, dates)
        self.assertEqual(len(ranked), 6)
        self.assertTrue(ranked['rs_score'].between(0, 100).all())

    def test_rank_never_uses_future(self):
        clean, dates = prepare_prices(self.raw, asof=self.days[-2], min_twse=2, min_tpex=2)
        self.assertEqual(dates[-1], self.days[-2])
        self.assertGreater(len(compute_rs(clean, dates)), 0)

    def test_missing_day_disqualifies_stock(self):
        sparse = self.raw[~((self.raw.code == '1101') & (self.raw.date == self.days[-10]))]
        clean, dates = prepare_prices(sparse, min_twse=2, min_tpex=2)
        ranked = compute_rs(clean, dates)
        self.assertNotIn('1101', ranked.code.tolist())
        self.assertIn('1102', ranked.code.tolist())

    def test_breadth_matches_comparable_closes(self):
        clean, dates = prepare_prices(self.raw, min_twse=2, min_tpex=2)
        breadth = breadth_by_market(clean, dates)
        self.assertEqual(set(breadth.market), {'TWSE', 'TPEX'})
        self.assertTrue((breadth.up_pct == 100).all())

    def test_original_eligible_candidates_unchanged(self):
        clean, dates = prepare_prices(self.raw, min_twse=2, min_tpex=2)
        ranked = compute_rs(clean, dates)
        plans = pd.DataFrame([
            {'market': 'TWSE', 'code': '1101', 'name': '1101', 'decision': '趨勢進場研究候選',
             'stage': '回測初步止跌', 'close': 120},
            {'market': 'TWSE', 'code': '1103', 'name': '1103', 'decision': '趨勢進場研究候選',
             'stage': '收盤突破觀察', 'close': 160},
            {'market': 'TPEX', 'code': '4102', 'name': '4102', 'decision': '等待確認',
             'stage': '等待突破確認', 'close': 140},
        ])
        saved = plans.copy(deep=True)
        annotated = annotate_plans(plans, ranked)
        self.assertTrue(plans.equals(saved))
        self.assertTrue(annotated['decision'].equals(plans['decision']))
        reordered = original_vs_rs_rank(annotated)
        self.assertEqual(len(reordered), 2)
        self.assertEqual(set(reordered['code']), {'1101', '1103'})

    def test_missing_rs_fails_closed(self):
        bad = pd.DataFrame([{'market': 'TWSE', 'code': '9999',
                             'decision': '趨勢進場研究候選', 'rs_score': float('nan')}])
        with self.assertRaises(ValueError):
            original_vs_rs_rank(bad)

    def test_integration_excludes_secondary_connections_and_writes(self):
        from v23_rs_embedded import render_rs_tab
        code = inspect.getsource(render_rs_tab)
        self.assertNotIn('psycopg.connect(', code)
        self.assertNotIn('Store(', code)
        self.assertNotIn('INSERT INTO', code)
        self.assertNotIn('UPDATE public', code)
        self.assertNotIn('DELETE FROM', code)

    def test_production_entry_conditions_not_changed(self):
        app = Path(__file__).with_name('app.py').read_text(encoding='utf-8')
        ast.parse(app)
        self.assertIn('from v23_rs_embedded import render_rs_tab', app)
        self.assertIn('with tab_rs:', app)
        self.assertIn('render_rs_tab(recognized, valid_days, latest, plans_all)', app)


if __name__ == '__main__':
    unittest.main()
