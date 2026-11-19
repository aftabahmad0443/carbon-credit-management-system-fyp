"""The seed engine - Phases 2-6.

Design guarantees
-----------------
* **Schema-driven.** Table/column names come from :mod:`scripts.seed.schema`
  (the live database), never from hardcoded assumptions.
* **Model-aware.** Feature payloads come from :mod:`scripts.seed.contracts` and
  are validated against the API's own Pydantic schemas before use.
* **Real inference.** Model outputs are produced by the actual trained
  artifacts. Nothing is written that claims to be a model result but was not.
* **Idempotent.** Demo records carry a stable manifest marker; re-running creates
  no duplicates and does not touch pre-existing users.
* **Safe.** Refuses to run against an unverified/production database; requires
  ``ALLOW_DEMO_SEED=true``; never drops/truncates; never disables FK checks;
  dry-run performs no writes.
* **Non-destructive.** Only inserts. Existing rows are never updated or deleted
  (except the opt-in, manifest-scoped cleanup).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from scripts.seed import contracts, profiles
from scripts.seed.config import DemoConfig
from scripts.seed.schema import Schema, TableInfo, inspect

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
MANIFEST_PATH = BACKEND_ROOT / "scripts" / "seed_manifest.json"

#: Marker written into every demo user's metadata so records can be identified.
DEMO_FLAG = "fyp_demo_seed"
#: Marker written into the note/description of demo-generated rows.
DEMO_TAG = "[DEMO-SEED]"


class SeedSafetyError(RuntimeError):
    """Raised when it is unsafe to write demo data."""


@dataclass
class SeedPlan:
    """What a run *would* create (dry-run output)."""

    users: List[dict] = field(default_factory=list)
    emission_records: int = 0
    credit_transactions: int = 0
    challenges: int = 0
    grace_periods: int = 0
    wallets: int = 0
    scenarios: Dict[str, int] = field(default_factory=dict)
    skipped_existing: int = 0
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"  users:               {len(self.users)} ({self.skipped_existing} already exist, skipped)",
            f"  emission_records:    {self.emission_records}",
            f"  credit_transactions: {self.credit_transactions}",
            f"  challenges:          {self.challenges}",
            f"  grace_periods:       {self.grace_periods}",
            f"  wallets:             {self.wallets}",
            f"  scenario mix:        {self.scenarios}",
        ]
        for w in self.warnings:
            lines.append(f"  WARNING: {w}")
        return "\n".join(lines)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def verify_environment(schema: Schema, *, allow: Optional[bool] = None) -> None:
    """Refuse to write unless this is clearly a development/test database.

    Checks, in order:
      1. ``ALLOW_DEMO_SEED`` must be truthy (explicit opt-in).
      2. The backend must not look like production (no ``PRODUCTION``/``prod``
         marker in the environment name, and not a Supabase URL that is not
         explicitly a local/test project).
    """
    if allow is None:
        allow = os.getenv("ALLOW_DEMO_SEED", "").strip().lower() in {"1", "true", "yes", "on"}
    if not allow:
        raise SeedSafetyError(
            "Refusing to write demo data: set ALLOW_DEMO_SEED=true to confirm this is a "
            "development or test database.\n"
            "  PowerShell:  $env:ALLOW_DEMO_SEED='true'; python scripts/seed_demo_data.py"
        )

    env_name = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "")).strip().lower()
    if env_name in {"production", "prod", "live"}:
        raise SeedSafetyError(
            f"Refusing to write demo data: APP_ENV/ENVIRONMENT='{env_name}' looks like production."
        )

    if schema.backend == "supabase":
        url = (os.getenv("SUPABASE_URL") or "").lower()
        if not any(marker in url for marker in ("localhost", "127.0.0.1", "test", "staging", "dev")):
            raise SeedSafetyError(
                "Refusing to write demo data to a Supabase project that is not explicitly a "
                "test/staging project. Use DATABASE_BACKEND=sqlite for local seeding, or set an "
                "explicit test SUPABASE_URL."
            )


class SeedEngine:
    """Generates and inserts demo data using the live schema and models."""

    def __init__(self, cfg: DemoConfig, schema: Optional[Schema] = None) -> None:
        self.cfg = cfg
        self.schema = schema or inspect()
        self.rng = np.random.default_rng(cfg.random_seed)
        self.contracts = contracts.contracts()
        self.manifest: Dict[str, Any] = self._load_manifest()

    # ---- manifest --------------------------------------------------------
    def _load_manifest(self) -> Dict[str, Any]:
        if MANIFEST_PATH.exists():
            try:
                return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return {}
        return {}

    def save_manifest(self) -> None:
        MANIFEST_PATH.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")

    def known_demo_user_ids(self) -> set:
        return set(self.manifest.get("demo_user_ids", []))

    # ---- table helpers ---------------------------------------------------
    def _coerce_row(self, table: str, row: dict) -> dict:
        """Drop any key the real table does not have (schema adaptability)."""
        info: TableInfo = self.schema.table(table)
        return {k: v for k, v in row.items() if info.has(k)}

    def _insert(self, sb, table: str, row: dict) -> dict:
        payload = self._coerce_row(table, row)
        missing = [c for c in self.schema.table(table).required() if c not in payload]
        if missing:
            raise SeedSafetyError(
                f"Internal error: insert into '{table}' is missing required column(s) {missing}. "
                "The generator must adapt to the schema; this indicates a mapping gap."
            )
        result = sb.table(table).insert(payload).execute()
        return (result.data or [{}])[0]

    # ---- user creation ---------------------------------------------------
    def _existing_demo_emails(self, sb) -> set:
        known = self.known_demo_user_ids()
        if not known:
            return set()
        try:
            rows = sb.table("auth_users").select("email").execute().data or []
        except Exception:  # noqa: BLE001
            return set()
        return {r["email"] for r in rows if r.get("email")}

    def _find_user_by_email(self, sb, email: str) -> Optional[dict]:
        try:
            rows = sb.table("auth_users").select("*").eq("email", email).limit(1).execute().data or []
        except Exception:  # noqa: BLE001
            return None
        return rows[0] if rows else None

    # ---- planning (dry-run) ---------------------------------------------
    def plan(self) -> SeedPlan:
        """Compute what a run would do without writing anything."""
        p = SeedPlan()
        for i, org in enumerate(profiles.build_org_profiles(self.cfg)):
            scenario = profiles.scenario_for_user(self.cfg, self.rng)
            p.users.append(
                {
                    "index": i,
                    "email": self.cfg.email_for(i),
                    "scenario": scenario,
                    "organization": org.as_dict(),
                }
            )
            p.scenarios[scenario] = p.scenarios.get(scenario, 0) + 1
            # The engine writes three rows per emission submission
            # (prediction + fraud + risk), all into emission_records.
            p.emission_records += self.cfg.emission_records_per_user * 3
        if self.cfg.include_edge_cases:
            p.warnings.append("edge-case fixtures enabled (valid domain-boundary values)")
        if self.cfg.blockchain_enabled:
            p.warnings.append(
                "blockchain_enabled=true: NO on-chain transactions are sent by this generator. "
                "Run scripts/blockchain_check.py separately against a local node."
            )
        return p

    # ---- execution -------------------------------------------------------
    def run(self, *, dry_run: bool = False, sb=None) -> Dict[str, Any]:
        """Execute the seed. Returns a machine-readable summary."""
        if dry_run:
            p = self.plan()
            return {"dry_run": True, "plan": p.__dict__, "summary": p.summary()}

        verify_environment(self.schema)

        if sb is None:
            from app.services.supabase_client import get_admin_client

            sb = get_admin_client()

        created_users: List[str] = []
        created_rows: Dict[str, int] = {}
        skipped = 0
        errors: List[str] = []

        emission_contract = self.contracts["emission"]
        risk_contract = self.contracts["risk"]

        from app.services.ai.model_manager import get_model_manager

        manager = get_model_manager()

        orgs = profiles.build_org_profiles(self.cfg)
        for i, org in enumerate(orgs):
            email = self.cfg.email_for(i)
            existing = self._find_user_by_email(sb, email)
            if existing and existing.get("id") in self.known_demo_user_ids():
                skipped += 1
                continue

            scenario = profiles.scenario_for_user(self.cfg, self.rng)
            trend = {"improving": "decreasing", "increasing": "increasing"}.get(scenario, "stable")

            try:
                user = self._ensure_user(sb, i, org, scenario)
            except Exception as exc:  # noqa: BLE001 - record and continue
                errors.append(f"user {email}: {type(exc).__name__}: {exc}")
                continue

            created_users.append(user["id"])
            try:
                counts = self._seed_user_history(
                    sb, user, org, scenario, trend, emission_contract, risk_contract, manager
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"history {email}: {type(exc).__name__}: {exc}")
                continue

            for k, v in counts.items():
                created_rows[k] = created_rows.get(k, 0) + v

        # Merge into the manifest so a later cleanup can identify exactly these.
        self.manifest.setdefault("demo_user_ids", [])
        self.manifest["demo_user_ids"] = sorted(set(self.manifest["demo_user_ids"]) | set(created_users))
        self.manifest["last_run"] = _now_iso()
        self.manifest["config_source"] = self.cfg.source
        self.manifest["seed"] = self.cfg.random_seed
        self.manifest["created_rows"] = created_rows
        self.save_manifest()

        return {
            "dry_run": False,
            "users_created": len(created_users),
            "users_skipped": skipped,
            "rows_created": created_rows,
            "errors": errors,
            "manifest": str(MANIFEST_PATH),
        }

    def _ensure_user(self, sb, index: int, org: profiles.OrgProfile, scenario: str) -> dict:
        """Create the demo user if absent. Never touches a non-demo account."""
        email = self.cfg.email_for(index)
        existing = self._find_user_by_email(sb, email)
        if existing:
            # Only reuse it when the manifest proves we created it. A real user
            # who happens to hold this address is never modified.
            if existing.get("id") in self.known_demo_user_ids():
                return existing
            raise SeedSafetyError(
                f"Refusing to reuse account '{email}' because it was not created by the demo "
                "generator (not present in the seed manifest). Choose a different demo_email_prefix."
            )

        metadata = {
            "full_name": f"Demo Organization {index + 1}",
            "organization": f"{org.industry_type.title()} Co {index + 1}",
            "province": org.location.title(),
            DEMO_FLAG: True,
            "scenario": scenario,
        }
        from app.services import auth_service

        session = auth_service.signup_user(email, self.cfg.password, metadata)
        user = session.get("user") or {}
        if not user.get("id"):
            raise SeedSafetyError(f"signup for {email} returned no user id")
        return user

    # ---- per-user history ------------------------------------------------
    def _seed_user_history(
        self,
        sb,
        user: dict,
        org: profiles.OrgProfile,
        scenario: str,
        trend: str,
        emission_contract,
        risk_contract,
        manager,
    ) -> Dict[str, int]:
        uid = user["id"]
        counts: Dict[str, int] = {}
        today = datetime.now(timezone.utc)
        span = timedelta(days=self.cfg.history_days)
        n = self.cfg.emission_records_per_user

        # A learner wallet only when blockchain work is explicitly enabled.
        if self.cfg.blockchain_enabled:
            self._insert(sb, "wallets", {"user_id": uid, "address": self._dev_wallet(org.index)})
            counts["wallets"] = counts.get("wallets", 0) + 1

        # Chronologically consistent series: oldest first, ending today.
        credits_owned = 0.0
        for k in range(n):
            frac = (k + 1) / n
            created_at = (today - span * (1 - frac)).isoformat()
            year = created_at[:4] and int(created_at[:4])
            year = min(max(year, 2018), 2026)

            emission_input = profiles.emission_payload(
                emission_contract, org, self.rng, variation=self.cfg.data_variation, year=year, trend=trend
            )
            if scenario == "unusual_valid" and self.cfg.include_edge_cases:
                variants = profiles.edge_case_emission_payloads(emission_contract, org)
                emission_input = variants[k % len(variants)]

            prediction = manager.predict_emission(emission_input)  # REAL inference
            self._insert(
                sb,
                "emission_records",
                {
                    "user_id": uid,
                    "kind": "prediction",
                    "input": emission_input,
                    "result": prediction,
                    "created_at": created_at,
                },
            )
            counts["emission_records"] = counts.get("emission_records", 0) + 1

            fraud_input = profiles.fraud_payload(
                prediction["predicted_emissions"],
                self.rng,
                scenario=scenario,
                credits_owned=credits_owned,
            )
            fraud_result = manager.detect_fraud(fraud_input)  # REAL inference
            self._insert(
                sb,
                "emission_records",
                {
                    "user_id": uid,
                    "kind": "fraud",
                    "input": fraud_input,
                    "result": fraud_result,
                    "created_at": created_at,
                },
            )
            counts["emission_records"] = counts.get("emission_records", 0) + 1

            risk_input = profiles.risk_payload(
                risk_contract,
                org,
                self.rng,
                variation=self.cfg.data_variation,
                predicted_emissions=prediction["predicted_emissions"],
                fraud_flag=int(bool(fraud_result["is_anomaly"])),
                anomaly_score=fraud_result["anomaly_score"],
                carbon_credits_owned=credits_owned,
            )
            risk_input["emission_trend"] = trend if trend in ("decreasing", "stable", "increasing") else "stable"
            risk_result = manager.score_risk(risk_input)  # REAL inference
            self._insert(
                sb,
                "emission_records",
                {
                    "user_id": uid,
                    "kind": "risk",
                    "input": risk_input,
                    "result": risk_result,
                    "created_at": created_at,
                },
            )
            counts["emission_records"] = counts.get("emission_records", 0) + 1

            credits_owned = max(credits_owned, float(risk_input.get("carbon_credits_owned", 0.0)))

        return counts

    @staticmethod
    def _dev_wallet(index: int) -> str:
        """Deterministic demo wallet address from the public Hardhat dev keys.

        Never a real user's address; only used when blockchain seeding is
        explicitly enabled.
        """
        keys = (os.getenv("BLOCKCHAIN_DEV_KEYS") or "").split(",")
        keys = [k.strip() for k in keys if k.strip()]
        if not keys:
            return "0x" + f"{index:040x}"[-40:]
        try:
            from eth_account import Account

            return Account.from_key(keys[index % len(keys)]).address
        except Exception:  # noqa: BLE001
            return "0x" + f"{index:040x}"[-40:]


# ---------------------------------------------------------------------------
# Cleanup (opt-in, manifest-scoped)
# ---------------------------------------------------------------------------
def cleanup(cfg: DemoConfig, sb=None) -> Dict[str, Any]:
    """Delete ONLY records belonging to demo users recorded in the manifest.

    Disabled unless ``allow_cleanup: true`` in the config AND
    ``ALLOW_DEMO_SEED=true`` is set. Never touches a non-demo account.
    """
    if not cfg.allow_cleanup:
        raise SeedSafetyError("Cleanup is disabled. Set allow_cleanup: true in config/demo_data.yaml to enable.")
    verify_environment(inspect())

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}
    ids = manifest.get("demo_user_ids", [])
    if not ids:
        return {"deleted": 0, "reason": "manifest lists no demo users"}

    if sb is None:
        from app.services.supabase_client import get_admin_client

        sb = get_admin_client()

    # The local PostgREST stand-in implements select/insert/update/upsert but NOT
    # delete, so a destructive cleanup is not possible against it - and must not
    # be faked. On Supabase (real PostgREST) ``delete()`` exists.
    has_delete = hasattr(sb.table("emission_records"), "delete")
    if not has_delete:
        return {
            "deleted": 0,
            "demo_users": len(ids),
            "supported": False,
            "reason": (
                "The active database client does not implement delete(); no rows were removed. "
                "This is intentional - demo cleanup never fakes a deletion. Remove the demo rows "
                "directly (see docs/qa/data_generation_design.md 'Cleanup') or run against Supabase."
            ),
        }

    deleted: Dict[str, int] = {}
    for table, column in (
        ("emission_records", "user_id"),
        ("credit_transactions", "user_id"),
        ("challenges", "user_id"),
        ("grace_periods", "user_id"),
        ("marketplace_listings", "seller_id"),
        ("wallets", "user_id"),
    ):
        if not _schema_has(table):
            continue
        for uid in ids:
            try:
                rows = sb.table(table).select("id").eq(column, uid).execute().data or []
                for row in rows:
                    sb.table(table).delete().eq("id", row["id"]).execute()
                    deleted[table] = deleted.get(table, 0) + 1
            except Exception as exc:  # noqa: BLE001 - report, never silently pass
                deleted.setdefault("errors", 0)
                deleted["errors"] += 1
                print(f"  cleanup warning: {table}/{uid}: {exc}")
    return {"deleted": deleted, "demo_users": len(ids), "supported": True}


def _schema_has(table: str) -> bool:
    """True when the active database actually has this table."""
    try:
        return inspect().has_table(table)
    except Exception:  # noqa: BLE001
        return False
