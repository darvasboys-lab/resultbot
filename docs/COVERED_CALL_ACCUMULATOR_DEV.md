# Covered-call accumulation – isolated development

**Status:** Offline foundation only. No trading runtime, LIVE service, scheduler, order dispatch, or VM deployment.

## Rule locked by owner
- First batch is bought manually; reference price = its broker-verified manual VWAP, not changing CMP or subsequent blended average.
- Initial short stock call is sold manually; verified short call size, expiry, strike and underlying are read from Dhan.
- Remaining share quantity = absolute short-call shares minus already-owned equity shares.
- Configurable number of AUTOMATIC batches (default 4, supported 1–20).
- Price band = [first manual average, strike * 0.995]. Divide into N equal increments.
- Last trigger is rounded DOWN to instrument tick, never above strike * 0.995.
- Divide integer remaining shares nearly equally; last batch absorbs remainder.
- Display ALL trigger levels and quantities before per-position manual activation.
- Profit alert at >=50% of **verified maximum achievable net profit**; manual closing only.

## Reused original infrastructure
- src/broker/dhan_client.py: Dhan get_holdings/get_positions, BUY-only limit order path (NOT yet wired).
- src/instruments/resolver.py: authoritative underlying/option mapping, security IDs, lot sizes and tick sizes.
- src/journal/db.py: reusable patterns for durable intents and reconciliation (NOT yet wired).
- src/engine/market.py: exchange session validation (NOT yet wired).
- Emergency STOP and Dhan trading safety gates must remain intact.

## Current implementation
- src/covered_call/planner.py: pure Decimal batch planner with fail-closed validation.
- src/covered_call/discovery.py: read-only candidate discovery using the existing broker client and loaded instrument resolver.
- tests/test_covered_call_preview.py: 16 unit tests, mocked broker inputs, no API calls.

## Mandatory before any LIVE buy
1. Compare this GitHub source against the actual running ResultBot VM. Do not assume main is deployed.
2. Capture first MANUAL batch only from account trade history/order IDs; holdings average is not enough if other acquisitions exist. Persist immutable manual VWAP.
3. Reconcile holdings + current-day CNC fills when both coexist; fail closed until unambiguous.
4. Reconstruct the original short-call premium from verified executions; current sellAvg may not be original credit across expiry days.
5. Build dedicated Dhan exchange-grade, source-timestamped quote adapter; existing equity get_ltp may route through Yahoo and is not approved for LIVE triggers.
6. Implement durable per-batch order intents and order/tradebook fill confirmation, including restart, gaps, partial fills and UNKNOWN responses; no duplicate BUYs.
7. Build authenticated two-tab Search Stock / Manage Trade WebUI and per-position activation.
8. Enforce capital, risk, market hours, available margin, and uncovered-short-call exposure controls; warn that initial call is not fully covered.
9. Calculate maximum achievable **combined** equity + short call net payoff with projected remaining fills and costs; use actual verified exit quotes for current P&L.
10. Independent offline integration audit; explicit owner authorization is required before connecting this new strategy to LIVE Dhan order submission.

Do not merge this branch into production main or deploy to the existing ResultBot VM.
