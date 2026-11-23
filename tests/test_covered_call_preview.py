"""Offline unit tests: no network and no trading credentials."""
import unittest
from decimal import Decimal
from types import SimpleNamespace
from src.covered_call.planner import PositionInput, build_plan
from src.covered_call.discovery import discover_candidates


def pos(**kwargs):
    defaults = dict(symbol="EXAMPLE", equity_security_id="11", call_security_id="22",
                    expiry="2026-12-31", manual_shares=100, manual_avg=Decimal("1000"),
                    short_call_quantity=500, call_strike=Decimal("1200"), lot_size=500)
    defaults.update(kwargs)
    return PositionInput(**defaults)


class PlanningTests(unittest.TestCase):
    def test_three_batches_from_manual_average(self):
        plan = build_plan(pos(), 3)
        self.assertEqual([b.quantity for b in plan.batches], [133, 133, 134])
        self.assertEqual([b.trigger_price for b in plan.batches],
                         [Decimal("1064.65"), Decimal("1129.35"), Decimal("1194.00")])
        self.assertEqual(sum(x.quantity for x in plan.batches), 400)
        self.assertEqual(plan.final_trigger, Decimal("1194"))

    def test_four_batches(self):
        plan = build_plan(pos(), 4)
        self.assertEqual([b.quantity for b in plan.batches], [100] * 4)
        self.assertEqual([b.trigger_price for b in plan.batches],
                         [Decimal("1048.50"), Decimal("1097.00"), Decimal("1145.50"), Decimal("1194.00")])

    def test_two_batches(self):
        self.assertEqual([b.quantity for b in build_plan(pos(), 2).batches], [200, 200])

    def test_total_quantity_never_overfilled(self):
        plan = build_plan(pos(manual_shares=101), 6)
        self.assertEqual(sum(b.quantity for b in plan.batches), 399)

    def test_reject_more_batches_than_shares(self):
        with self.assertRaises(ValueError):
            build_plan(pos(manual_shares=499), 2)

    def test_reject_final_trigger_behind_manual_price(self):
        with self.assertRaises(ValueError):
            build_plan(pos(manual_avg=Decimal("1195")), 4)

    def test_reject_uncovered_size_mismatch(self):
        with self.assertRaises(ValueError):
            build_plan(pos(short_call_quantity=501), 4)

    def test_reject_duplicate_tick_levels(self):
        with self.assertRaises(ValueError):
            build_plan(pos(manual_avg=Decimal("1193.95")), 4)

    def test_reject_nan(self):
        with self.assertRaises(ValueError):
            build_plan(pos(manual_avg=Decimal("NaN")), 4)

    def test_reject_overly_many_batches(self):
        with self.assertRaises(ValueError):
            build_plan(pos(), 21)


class FakeResolver:
    def __init__(self):
        from datetime import date
        self._options_list = [SimpleNamespace(security_id="22", symbol="EXAMPLE", exchange_segment="NSE_FNO",
                                              strike=1200, expiry=date(2026, 12, 31),
                                              lot_size=500, tick_size=0.05)]

    def resolve_equity(self, symbol):
        if symbol == "EXAMPLE":
            return SimpleNamespace(security_id="11"), "Found"
        return None, "Not found"


class FakeBroker:
    def __init__(self, holdings=None, positions=None):
        self.holdings = holdings if holdings is not None else [dict(tradingSymbol="EXAMPLE", securityId="11", totalQty=100, avgCostPrice=1000)]
        self.positions = positions if positions is not None else [dict(tradingSymbol="EXAMPLE-CE", securityId="22",
                        exchangeSegment="NSE_FNO", drvOptionType="CALL", netQty=-500,
                        drvStrikePrice=1200, drvExpiryDate="2026-12-31")]

    def get_holdings(self):
        return self.holdings

    def get_positions(self):
        return self.positions


class DiscoveryTests(unittest.TestCase):
    def test_valid_pair(self):
        result = discover_candidates(FakeBroker(), FakeResolver())
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].position.manual_avg, 1000)
        self.assertEqual(result.candidates[0].position.short_call_quantity, 500)

    def test_today_only_equity(self):
        positions = FakeBroker().positions + [dict(tradingSymbol="EXAMPLE", securityId="11", exchangeSegment="NSE_EQ",
                                                  productType="CNC", netQty=100, buyAvg=1000)]
        result = discover_candidates(FakeBroker(holdings=[], positions=positions), FakeResolver())
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].source, "DAY_CNC")

    def test_overlap_blocks(self):
        positions = FakeBroker().positions + [dict(tradingSymbol="EXAMPLE", securityId="11", exchangeSegment="NSE_EQ",
                                                  productType="CNC", netQty=100, buyAvg=1000)]
        result = discover_candidates(FakeBroker(positions=positions), FakeResolver())
        self.assertFalse(result.candidates)
        self.assertTrue(any("overlap" in w for w in result.warnings))

    def test_broker_failure_blocks(self):
        class ReadFailure:
            ok = False
        with self.assertRaises(ValueError):
            discover_candidates(FakeBroker(holdings=ReadFailure()), FakeResolver())

    def test_strike_mismatch_blocks(self):
        broken = dict(FakeBroker().positions[0], drvStrikePrice=1250)
        self.assertFalse(discover_candidates(FakeBroker(positions=[broken]), FakeResolver()).candidates)

    def test_multiple_short_calls_block(self):
        positions = FakeBroker().positions * 2
        result = discover_candidates(FakeBroker(positions=positions), FakeResolver())
        self.assertEqual(len(result.candidates), 0)
        self.assertTrue(any("multiple short calls" in w for w in result.warnings))


if __name__ == "__main__":
    unittest.main()


class ReadOnlyPreviewTests(unittest.TestCase):
    def test_preview_three_batch_without_orders(self):
        from src.covered_call.read_only_preview import preview
        result = preview(FakeBroker(), FakeResolver(), 3)
        self.assertFalse(result["execution_enabled"])
        self.assertEqual(len(result["plans"]), 1)
        levels = result["plans"][0]["plan"]["batches"]
        self.assertEqual([x["quantity"] for x in levels], [133, 133, 134])
        self.assertEqual(levels[-1]["trigger_price"], "1194.00")
        self.assertTrue(result["plans"][0]["manual_average_requires_history_verification"])
