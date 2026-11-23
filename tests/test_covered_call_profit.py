import unittest
from decimal import Decimal
from src.covered_call.planner import PositionInput, build_plan
from src.covered_call.profit import EquityFill, calculate_profit


class ProfitTests(unittest.TestCase):
    def plan(self):
        return build_plan(PositionInput('ABC','11','22','2026-12-31',100,Decimal('1000'),500,Decimal('1200'),500), 4)

    def test_target_before_full_coverage(self):
        p = self.plan()
        result = calculate_profit(p, (EquityFill(100,Decimal('1000')),), Decimal('10000'),
                                  Decimal('1150'), Decimal('10'), (100,100,100,100))
        self.assertFalse(result.coverage_complete)
        self.assertTrue(result.projected_profit_at_strike > 0)
        self.assertFalse(result.profit_target_reached)

    def test_theoretical_cap_when_filled_at_plan_prices(self):
        p = self.plan()
        fills = (EquityFill(100, Decimal('1000')), *(EquityFill(b.quantity,b.trigger_price) for b in p.batches))
        r = calculate_profit(p, fills, Decimal('10000'), Decimal('1200'), Decimal('0.05'), (0,0,0,0))
        self.assertTrue(r.coverage_complete)
        self.assertEqual(r.projected_profit_at_strike, Decimal('61500'))
        self.assertTrue(r.profit_target_reached)

    def test_mismatch_blocks(self):
        with self.assertRaises(ValueError):
            calculate_profit(self.plan(), (EquityFill(100,Decimal('1000')),),Decimal('10000'),
                             Decimal('1150'), Decimal('10'), (100,100,100,99))

    def test_negative_premium_blocks(self):
        with self.assertRaises(ValueError):
            calculate_profit(self.plan(), (EquityFill(100,Decimal('1000')),),Decimal('-1'),
                             Decimal('1150'), Decimal('10'), (100,100,100,100))
