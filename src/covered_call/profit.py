"""Illustrative combined equity + short-call profit monitor.

Inputs MUST be independently verified execution prices and fresh executable
quotes (stock BID, call ASK) by its caller; this pure function does no reads.
Projected maximum is conditional on all remaining planned buys filling at
specified prices. It is not a guarantee, especially while the call is naked.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Tuple
from .planner import AccumulationPlan, dec


@dataclass(frozen=True)
class EquityFill:
    shares: int
    average: Decimal


@dataclass(frozen=True)
class ProfitEstimate:
    total_covered_if_planned: int
    shares_currently_owned: int
    projected_profit_at_strike: Decimal
    target_profit: Decimal
    current_closeout_profit: Decimal
    profit_target_reached: bool
    coverage_complete: bool


def calculate_profit(
    plan: AccumulationPlan,
    confirmed_equity_fills: Tuple[EquityFill, ...],
    premium_received_total: Decimal,
    stock_bid: Decimal,
    call_buyback_ask: Decimal,
    remaining_batch_quantities: Tuple[int, ...],
    projected_total_costs: Decimal = Decimal('0'),
    closeout_total_costs: Decimal = Decimal('0'),
    target_fraction: Decimal = Decimal('0.50'),
) -> ProfitEstimate:
    """Model expiry cap and closeout P&L from verified, caller-supplied prices.

    remaining_batch_quantities align exactly with planned stages. Completed
    or partially filled stages must have their remaining quantity reduced,
    with those fills recorded in confirmed_equity_fills; stale order states
    must block calling this function.
    """
    if len(remaining_batch_quantities) != len(plan.batches):
        raise ValueError('Remaining stage quantities do not match plan')
    if any(not isinstance(q, int) or isinstance(q, bool) or q < 0 for q in remaining_batch_quantities):
        raise ValueError('Invalid remaining stage quantity')
    if any(q > b.quantity for q, b in zip(remaining_batch_quantities, plan.batches)):
        raise ValueError('Remaining stage quantity exceeds original plan')
    if not confirmed_equity_fills or any(
        not isinstance(f.shares, int) or isinstance(f.shares, bool) or f.shares <= 0 or dec(f.average) <= 0
        for f in confirmed_equity_fills
    ):
        raise ValueError('Confirmed equity fills missing or invalid')
    owned = sum(f.shares for f in confirmed_equity_fills)
    pending = sum(remaining_batch_quantities)
    option_qty = plan.position.short_call_quantity
    if owned + pending != option_qty:
        raise ValueError('Equity fill + remaining plan does not reconcile with short call')
    if owned > option_qty:
        raise ValueError('Equity quantity exceeds short-call coverage')
    premium = dec(premium_received_total)
    bid, ask = dec(stock_bid), dec(call_buyback_ask)
    future_costs, close_costs, fraction = map(dec, (projected_total_costs, closeout_total_costs, target_fraction))
    if min(premium, bid, ask) <= 0 or future_costs < 0 or close_costs < 0 or not (0 < fraction < 1):
        raise ValueError('Invalid positive premium, quote or cost/fraction assumptions')
    actual_cost = sum(Decimal(f.shares) * dec(f.average) for f in confirmed_equity_fills)
    future_equity_cost = sum(Decimal(q) * b.trigger_price for q, b in zip(remaining_batch_quantities, plan.batches))
    max_profit = (Decimal(option_qty) * dec(plan.position.call_strike)
                  - actual_cost - future_equity_cost + premium - future_costs)
    if max_profit <= 0:
        raise ValueError('Projected maximum net profit must be positive')
    net = (Decimal(owned) * bid - actual_cost
           + premium - Decimal(option_qty) * ask - close_costs)
    target = max_profit * fraction
    return ProfitEstimate(option_qty, owned, max_profit, target, net, net >= target, owned == option_qty)
