"""Application configuration loaded from environment variables."""

from dataclasses import dataclass, field
from functools import lru_cache
import os
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()

# Repository-relative default for the trained model artifacts. Resolved from this
# file's location (app/core/config.py -> app/ml_models) so model discovery works
# no matter what the process' current working directory is.
_DEFAULT_MODELS_DIR = Path(__file__).resolve().parent.parent / "ml_models"


def _split_origins(raw: str) -> List[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Secrets are read from the environment, never hardcoded."""

    supabase_url: str = ""
    supabase_key: str = ""
    jwt_secret: str = ""
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    auth_cookie_name: str = "carbon_access_token"
    refresh_cookie_name: str = "carbon_refresh_token"
    cookie_secure: bool = False
    cors_origins: List[str] = field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    request_timeout_seconds: float = 20.0
    # Directory holding the trained, pre-exported AI model artifacts (.pkl).
    # Overridable through MODEL_DIR / MODELS_DIR so deployments can mount the
    # artifacts elsewhere without touching code.
    models_dir: str = ""
    # Integrity check budget: refuse to load an artifact larger than this many
    # megabytes unless ML_MAX_MODEL_MB is raised (guards against a wrong file).
    max_model_mb: float = 512.0

    @classmethod
    def from_env(cls) -> "Settings":
        origins = _split_origins(
            os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        )
        return cls(
            supabase_url=(os.getenv("SUPABASE_URL") or "").strip().rstrip("/"),
            supabase_key=(os.getenv("SUPABASE_KEY") or "").strip(),
            jwt_secret=(os.getenv("JWT_SECRET") or "").strip(),
            access_token_minutes=int(os.getenv("ACCESS_TOKEN_MINUTES", "30")),
            refresh_token_days=int(os.getenv("REFRESH_TOKEN_DAYS", "14")),
            auth_cookie_name=os.getenv("AUTH_COOKIE_NAME", "carbon_access_token"),
            refresh_cookie_name=os.getenv("REFRESH_COOKIE_NAME", "carbon_refresh_token"),
            cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() in {"1", "true", "yes"},
            cors_origins=origins,
            request_timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "20")),
            models_dir=(os.getenv("MODEL_DIR") or os.getenv("MODELS_DIR") or "").strip(),
            max_model_mb=float(os.getenv("ML_MAX_MODEL_MB", "512")),
        )

    @property
    def models_path(self) -> Path:
        """Absolute path to the trained-model directory.

        Never depends on the caller's current working directory: the env override
        is resolved to an absolute path, and otherwise the fixed location derived
        from this source file is used.
        """
        if self.models_dir:
            return Path(self.models_dir).expanduser().resolve()
        return _DEFAULT_MODELS_DIR

    @property
    def is_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_key and self.jwt_secret)

    def missing_keys(self) -> List[str]:
        missing = []
        if not self.supabase_url:
            missing.append("SUPABASE_URL")
        if not self.supabase_key:
            missing.append("SUPABASE_KEY")
        if not self.jwt_secret:
            missing.append("JWT_SECRET")
        return missing


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
