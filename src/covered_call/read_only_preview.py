"""Operator-invoked read-only Dhan position preview for the isolated development tree.

This program has NO order-submission imports, no background loop, and no
service installer. It loads ResultBot's existing authenticated Dhan reader.
Use --env and --scrip-cache to point to the EXISTING VM's protected files.
"""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from src.covered_call.discovery import discover_candidates
from src.covered_call.planner import build_plan


def preview(broker, resolver, batches):
    """Purely read broker holdings/positions and produce serializable plans."""
    result = discover_candidates(broker, resolver)
    output = {"execution_enabled": False, "plans": [], "warnings": list(result.warnings)}
    for candidate in result.candidates:
        try:
            plan = build_plan(candidate.position, batches)
            output["plans"].append({
                "symbol": candidate.position.symbol,
                "manual_source": candidate.source,
                "manual_average_requires_history_verification": True,
                "short_call_premium_verified": False,
                "plan": asdict(plan),
            })
        except ValueError as exc:
            output["warnings"].append(f"{candidate.position.symbol}: cannot plan: {exc}")
    return json.loads(json.dumps(output, default=str))


def main():
    parser = argparse.ArgumentParser(description="READ-ONLY covered-call position and batch preview")
    parser.add_argument("--env", required=True, help="Existing ResultBot .env location (never copied)")
    parser.add_argument("--scrip-cache", required=True, help="Existing Dhan instrument master cache")
    parser.add_argument("--batches", type=int, default=4, help="Number of automatic batches: 1..20")
    args = parser.parse_args()

    if not Path(args.env).is_file() or not Path(args.scrip_cache).is_file():
        parser.error("Specified .env or instrument master does not exist; refusing to guess")
    if not 1 <= args.batches <= 20:
        parser.error("--batches must be 1..20")
    # Import trading dependencies only after CLI validation. Never call place_order.
    from src.config import AppConfig
    from src.broker.dhan_client import DhanClient
    from src.instruments.resolver import InstrumentResolver
    cfg = AppConfig.from_env(env_file=args.env)
    resolver = InstrumentResolver()
    if not resolver.load_dhan_master(cache_path=args.scrip_cache, allow_network_download=False):
        parser.error("Instrument master could not be verified; no discovery performed")
    result = preview(DhanClient(cfg), resolver, args.batches)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
