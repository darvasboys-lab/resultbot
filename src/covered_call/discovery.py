"""Read-only Dhan holdings/positions discovery using ResultBot's broker client.

Uses the existing InstrumentResolver's verified option and equity identifiers.
Never guesses an option's underlying from a tradingSymbol prefix. If holdings
and today's delivery positions overlap, it refuses to guess the net quantity.
"""
from dataclasses import dataclass
from typing import Any, List, Mapping, Tuple
from .planner import PositionInput, dec


@dataclass(frozen=True)
class Candidate:
    position: PositionInput
    source: str
    premium_source: str = "UNVERIFIED"  # Do not infer realized premium from broker mark-to-market


@dataclass(frozen=True)
class Discovery:
    candidates: Tuple[Candidate, ...]
    warnings: Tuple[str, ...]


def _records(value: Any, name: str) -> List[Mapping[str, Any]]:
    # DhanClient supplies BrokerReadList on success and BrokerReadFailure on error.
    if not isinstance(value, list) or getattr(value, "ok", True) is not True:
        raise ValueError(f"{name}: broker read failed or cannot be verified")
    if any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{name}: broker records malformed")
    return value


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Invalid {field}")
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}") from exc
    if str(value).strip() not in (str(n),):
        raise ValueError(f"Non-integral {field}")
    return n


def discover_candidates(broker: Any, resolver: Any) -> Discovery:
    """Discover only unambiguous short stock calls against known NSE cash shares.

    This is READ ONLY. Uses Dhan get_holdings/get_positions and the existing
    resolver's loaded Dhan instrument master. Does not activate any strategy.
    """
    holdings = _records(broker.get_holdings(), "holdings")
    positions = _records(broker.get_positions(), "positions")
    options = {str(opt.security_id): opt for opt in resolver._options_list}
    equity_by_symbol: dict = {}
    warnings: List[str] = []
    for holding in holdings:
        sym = str(holding.get("tradingSymbol") or "").strip().upper()
        if not sym:
            continue
        try:
            q = _integer(holding.get("totalQty"), "totalQty")
            if q <= 0:
                continue
            inst, why = resolver.resolve_equity(sym)
            if not inst or str(inst.security_id) != str(holding.get("securityId")):
                warnings.append(f"{sym}: holdings identity does not match instrument master")
                continue
            equity_by_symbol[sym] = (q, dec(holding.get("avgCostPrice")), str(inst.security_id), "HOLDINGS")
        except (ValueError, TypeError) as exc:
            warnings.append(f"{sym}: invalid holding: {exc}")

    today_equity: dict = {}
    option_positions = []
    for p in positions:
        sym = str(p.get("tradingSymbol") or "").strip().upper()
        seg = str(p.get("exchangeSegment") or "").upper()
        try:
            q = _integer(p.get("netQty"), "netQty")
        except ValueError:
            warnings.append(f"{sym}: unverifiable broker netQty")
            continue
        if seg == "NSE_EQ" and str(p.get("productType") or "").upper() == "CNC" and q != 0:
            try:
                inst, _ = resolver.resolve_equity(sym)
                if not inst or str(inst.security_id) != str(p.get("securityId")):
                    raise ValueError("securityId mismatch")
                if q > 0:
                    today_equity[sym] = (q, dec(p.get("buyAvg")), str(inst.security_id), "DAY_CNC")
                else:
                    warnings.append(f"{sym}: negative CNC quantity; needs manual reconciliation")
            except (ValueError, TypeError) as exc:
                warnings.append(f"{sym}: invalid day equity: {exc}")
        if seg == "NSE_FNO" and str(p.get("drvOptionType") or "").upper() in ("CALL", "CE") and q < 0:
            option_positions.append((p, q))

    for sym in set(equity_by_symbol).intersection(today_equity):
        equity_by_symbol.pop(sym)
        today_equity.pop(sym)
        warnings.append(f"{sym}: delivery holdings and day positions both present; overlap requires tradebook reconciliation")
    equity_by_symbol.update(today_equity)

    detected = []
    occurrences: dict = {}
    for p, qty in option_positions:
        contract = options.get(str(p.get("securityId")))
        if not contract or str(contract.exchange_segment) != "NSE_FNO":
            warnings.append("Short call cannot be verified against Dhan option master")
            continue
        sym = contract.symbol.upper()
        try:
            if dec(p.get("drvStrikePrice")) != dec(contract.strike):
                raise ValueError("strike mismatch")
            if str(p.get("drvExpiryDate")) != contract.expiry.isoformat():
                raise ValueError("expiry mismatch")
            holding = equity_by_symbol.get(sym)
            if holding is None:
                warnings.append(f"{sym}: no unambiguous initial equity holding")
                continue
            if qty >= 0 or abs(qty) % int(contract.lot_size):
                raise ValueError("short quantity is not a whole number of option lots")
            shares, avg, eq_id, source = holding
            data = PositionInput(sym, eq_id, str(contract.security_id), contract.expiry.isoformat(),
                                 shares, avg, abs(qty), dec(contract.strike), int(contract.lot_size),
                                 dec(getattr(contract, "tick_size", "0.05")))
            detected.append(Candidate(data, source))
            occurrences[sym] = occurrences.get(sym, 0) + 1
        except (ValueError, TypeError) as exc:
            warnings.append(f"{sym}: short call cannot be verified: {exc}")

    candidates = tuple(c for c in detected if occurrences[c.position.symbol] == 1)
    for sym, cnt in occurrences.items():
        if cnt > 1:
            warnings.append(f"{sym}: multiple short calls; pairing is ambiguous; no plan offered")
    return Discovery(candidates, tuple(warnings))
