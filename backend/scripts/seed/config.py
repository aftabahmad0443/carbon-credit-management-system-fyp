"""Load and validate the demo-data profile (``config/demo_data.yaml``).

CLI overrides are merged on top of the file so the user can change volume or the
scenario mix without editing any code:

    python scripts/seed_demo_data.py --count 10 --scenario anomaly

Every field has a safe default, so a missing config file is not fatal.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_CONFIG = REPO_ROOT / "config" / "demo_data.yaml"

KNOWN_SCENARIOS = ("normal", "improving", "increasing", "anomalous", "unusual_valid", "incomplete")


@dataclass
class DemoConfig:
    random_seed: int = 20261009
    users: int = 6
    emission_records_per_user: int = 4
    history_days: int = 120
    scenarios: Dict[str, float] = field(
        default_factory=lambda: {
            "normal": 0.30,
            "improving": 0.25,
            "increasing": 0.20,
            "anomalous": 0.15,
            "unusual_valid": 0.05,
            "incomplete": 0.05,
        }
    )
    optional_field_frequency: float = 0.7
    data_variation: float = 0.35
    include_edge_cases: bool = True
    blockchain_enabled: bool = False
    organization_profiles: List[dict] = field(default_factory=list)
    demo_email_prefix: str = "demo.qa"
    demo_email_domain: str = "example.com"
    allow_cleanup: bool = False
    band_boundaries: List[int] = field(default_factory=lambda: [0, 30, 31, 50, 51, 70, 71, 100])

    #: Where the run actually read its configuration from (for the manifest).
    source: str = ""

    # ---- derived helpers -------------------------------------------------
    def email_for(self, index: int) -> str:
        """Stable, reproducible demo email (never a random address)."""
        return f"{self.demo_email_prefix}{index:02d}@{self.demo_email_domain}"

    @property
    def password(self) -> str:
        """Fixed demo password.

        Demo-only credentials. Recognisable and intentionally documented so the
        seeded accounts can be identified and removed. Overridable via
        ``DEMO_PASSWORD`` for a throwaway environment.
        """
        return os.getenv("DEMO_PASSWORD", "DemoPassword123")

    def normalized_scenarios(self) -> Dict[str, float]:
        total = sum(max(0.0, v) for v in self.scenarios.values())
        if total <= 0:
            return {k: 1.0 / len(KNOWN_SCENARIOS) for k in KNOWN_SCENARIOS}
        return {k: max(0.0, v) / total for k, v in self.scenarios.items()}


def _coerce(data: dict) -> DemoConfig:
    cfg = DemoConfig()
    for key, value in (data or {}).items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    return cfg


def load_config(
    path: Optional[str] = None,
    *,
    count: Optional[int] = None,
    records_per_user: Optional[int] = None,
    scenario: Optional[str] = None,
    seed: Optional[int] = None,
    blockchain: Optional[bool] = None,
) -> DemoConfig:
    """Load the YAML profile (if any) and apply CLI overrides."""
    config_path = Path(path) if path else DEFAULT_CONFIG
    data: dict = {}
    source = "built-in defaults"
    if config_path.exists():
        try:
            import yaml

            data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            source = str(config_path)
        except Exception as exc:  # noqa: BLE001 - fall back to defaults loudly
            print(f"WARNING: could not read {config_path}: {exc}. Using defaults.")
    else:
        print(f"NOTE: {config_path} not found. Using built-in defaults.")

    cfg = _coerce(data)
    cfg.source = source

    if count is not None:
        cfg.users = int(count)
    if records_per_user is not None:
        cfg.emission_records_per_user = int(records_per_user)
    if seed is not None:
        cfg.random_seed = int(seed)
    if blockchain is not None:
        cfg.blockchain_enabled = bool(blockchain)
    if scenario:
        key = scenario.strip().lower()
        if key not in KNOWN_SCENARIOS:
            raise ValueError(f"Unknown scenario '{scenario}'. Choose from: {', '.join(KNOWN_SCENARIOS)}")
        cfg.scenarios = {key: 1.0}

    _validate(cfg)
    return cfg


def _validate(cfg: DemoConfig) -> None:
    if cfg.users < 1:
        raise ValueError("users must be >= 1")
    if cfg.emission_records_per_user < 1:
        raise ValueError("emission_records_per_user must be >= 1")
    if cfg.history_days < 1:
        raise ValueError("history_days must be >= 1")
    if not 0.0 <= cfg.optional_field_frequency <= 1.0:
        raise ValueError("optional_field_frequency must be between 0 and 1")
    if cfg.data_variation < 0:
        raise ValueError("data_variation must be >= 0")
    for key in cfg.scenarios:
        if key not in KNOWN_SCENARIOS:
            raise ValueError(f"Unknown scenario key '{key}'. Choose from: {', '.join(KNOWN_SCENARIOS)}")
