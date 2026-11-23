"""Deterministic covered-call equity batch planning. No network or broker writes.

The price anchor is the FIRST MANUAL equity batch average, not the live CMP or
an average changed by later automatic purchases. 0.5% below strike is the
last trigger. The short call is not covered until actual equity fills reach
its contract quantity. A plan is NOT an order and never authorizes an order.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Tuple


def dec(value: object) -> Decimal:
    try:
        v = Decimal(str(value))
    except (ValueError, ArithmeticError) as exc:
        raise ValueError(f"Invalid numeric value: {value!r}") from exc
    if not v.is_finite():
        raise ValueError("Non-finite numeric value")
    return v


@dataclass(frozen=True)
class PositionInput:
    symbol: str
    equity_security_id: str
    call_security_id: str
    expiry: str
    manual_shares: int
    manual_avg: Decimal
    short_call_quantity: int
    call_strike: Decimal
    lot_size: int
    tick_size: Decimal = Decimal("0.05")


@dataclass(frozen=True)
class Batch:
    number: int
    trigger_price: Decimal
    quantity: int
    estimated_value: Decimal


@dataclass(frozen=True)
class AccumulationPlan:
    position: PositionInput
    batch_count: int
    final_trigger: Decimal
    gap_per_batch: Decimal
    remaining_shares: int
    batches: Tuple[Batch, ...]


def build_plan(position: PositionInput, batch_count: int = 4) -> AccumulationPlan:
    """Distribute remaining shares and price levels; final trigger <= 99.5% strike.

    Reject invalid, ambiguous, pre-covered or non-representable plans rather
    than inventing fractional shares or duplicate trigger thresholds.
    """
    if isinstance(batch_count, bool) or not isinstance(batch_count, int) or not 1 <= batch_count <= 20:
        raise ValueError("Automatic batch_count must be an integer between 1 and 20")
    if not position.symbol or not position.equity_security_id or not position.call_security_id or not position.expiry:
        raise ValueError("Position identity is incomplete")
    if (isinstance(position.manual_shares, bool) or isinstance(position.short_call_quantity, bool)
            or isinstance(position.lot_size, bool)):
        raise ValueError("Quantities must be integers")
    if (not isinstance(position.manual_shares, int) or not isinstance(position.short_call_quantity, int)
            or not isinstance(position.lot_size, int)):
        raise ValueError("Quantities must be integers")
    if position.manual_shares <= 0 or position.short_call_quantity <= 0 or position.lot_size <= 0:
        raise ValueError("Quantities and lot size must be positive")
    if position.short_call_quantity % position.lot_size:
        raise ValueError("Short-call quantity is not an exact number of lots")
    remain = position.short_call_quantity - position.manual_shares
    if remain < 1:
        raise ValueError("No uncovered shares remain; automatic buying is not needed")
    if batch_count > remain:
        raise ValueError("Batch count exceeds remaining whole shares")
    start, strike, tick = dec(position.manual_avg), dec(position.call_strike), dec(position.tick_size)
    if min(start, strike, tick) <= 0:
        raise ValueError("Prices and exchange tick must be positive")
    cap = strike * Decimal("0.995")
    final = (cap / tick).to_integral_value(rounding=ROUND_DOWN) * tick
    if final <= start:
        raise ValueError("The 0.5%-below-strike trigger must exceed the initial manual average")
    gap = (final - start) / Decimal(batch_count)
    base = remain // batch_count
    batches = []
    last_price = start
    for idx in range(1, batch_count + 1):
        raw = start + gap * idx
        trigger = final if idx == batch_count else (raw / tick).to_integral_value(rounding=ROUND_HALF_UP) * tick
        if trigger <= last_price:
            raise ValueError("Price range is too narrow for distinct tick-aligned batches")
        quantity = base + (remain % batch_count if idx == batch_count else 0)
        batches.append(Batch(idx, trigger, quantity, trigger * quantity))
        last_price = trigger
    return AccumulationPlan(position, batch_count, final, gap, remain, tuple(batches))
