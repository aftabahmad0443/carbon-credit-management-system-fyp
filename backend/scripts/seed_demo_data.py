"""Configurable demo-data generator for the FYP.

Adapts to whatever the real database schema and the real trained models expect -
nothing is hardcoded. See ``scripts/seed/`` for the implementation and
``config/demo_data.yaml`` for the profile.

Usage (run from ``backend/``):

    # Show what would be created. Performs NO writes.
    python scripts/seed_demo_data.py --dry-run

    # Create the dataset (requires ALLOW_DEMO_SEED=true).
    python scripts/seed_demo_data.py --count 10

    # Generate only one scenario (for focused, deterministic tests).
    python scripts/seed_demo_data.py --scenario anomalous --count 3

    # Inspect the live schema and model contracts, then exit.
    python scripts/seed_demo_data.py --inspect

    # Remove demo rows (opt-in; see config/demo_data.yaml allow_cleanup).
    python scripts/seed_demo_data.py --cleanup

Exit codes: 0 = success, 1 = failure, 2 = refused for safety.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from scripts.seed import contracts, profiles  # noqa: E402
from scripts.seed.config import KNOWN_SCENARIOS, load_config  # noqa: E402
from scripts.seed.generator import SeedEngine, SeedSafetyError, cleanup  # noqa: E402
from scripts.seed.schema import describe, inspect  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Schema- and model-aware demo data generator (never writes to production).",
    )
    p.add_argument("--config", default=None, help="Path to demo_data.yaml (default: config/demo_data.yaml)")
    p.add_argument("--count", type=int, default=None, help="Number of demo users/organizations")
    p.add_argument("--records-per-user", type=int, default=None, help="Emission records per user")
    p.add_argument("--scenario", choices=KNOWN_SCENARIOS, default=None, help="Generate only this scenario")
    p.add_argument("--seed", type=int, default=None, help="Random seed (reproducibility)")
    p.add_argument("--dry-run", action="store_true", help="Plan only; performs no writes")
    p.add_argument("--inspect", action="store_true", help="Print the live schema and model contracts, then exit")
    p.add_argument("--cleanup", action="store_true", help="Delete manifest-recorded demo rows (opt-in)")
    p.add_argument("--json", action="store_true", help="Emit a machine-readable JSON result")
    p.add_argument(
        "--blockchain",
        action="store_true",
        default=None,
        help="Record demo wallets (still sends no on-chain transactions)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    cfg = load_config(
        args.config,
        count=args.count,
        records_per_user=args.records_per_user,
        scenario=args.scenario,
        seed=args.seed,
        blockchain=args.blockchain,
    )

    if args.inspect:
        print("=== Live database schema (Source A) ===")
        print(describe(inspect()))
        print("\n=== Trained-model feature contracts (Source C) ===")
        print(contracts.summarize())
        print("\n=== Categorical vocabularies (Source B) ===")
        for name, values in contracts.vocabularies().items():
            print(f"  {name}: {', '.join(values)}")
        return 0

    engine = SeedEngine(cfg)

    if args.cleanup:
        try:
            result = cleanup(cfg)
        except SeedSafetyError as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2) if args.json else f"Cleanup: {result}")
        return 0

    if args.dry_run:
        plan = engine.plan()
        if args.json:
            print(json.dumps({"dry_run": True, "plan": plan.__dict__}, indent=2))
        else:
            print("DRY RUN - no data will be written.\n")
            print(plan.summary())
            print("\nPlanned users:")
            for u in plan.users:
                print(f"  {u['email']:<32} scenario={u['scenario']:<14} org={u['organization']}")
        return 0

    try:
        result = engine.run(dry_run=False)
    except SeedSafetyError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - reported, never hidden
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("Seed complete.")
        print(f"  users created:  {result['users_created']}")
        print(f"  users skipped:  {result['users_skipped']} (already existed)")
        print(f"  rows created:   {result['rows_created']}")
        print(f"  manifest:       {result['manifest']}")
        if result["errors"]:
            print("  errors:")
            for err in result["errors"]:
                print(f"    - {err}")
    return 0 if not result.get("errors") else 1


if __name__ == "__main__":
    raise SystemExit(main())
