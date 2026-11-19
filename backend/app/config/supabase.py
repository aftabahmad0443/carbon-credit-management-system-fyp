"""Supabase configuration (existing import path preserved).

The shared client used to be created here at import time. It is now provided by
``app.services.supabase_client`` so that authenticated requests get their own
client. ``from app.config.supabase import supabase`` still resolves.
"""

from app.core.config import get_settings  # re-exported for existing callers
from app.services.supabase_client import (
    SupabaseNotConfigured,
    create_supabase_client,
    get_admin_client,
    ping,
)

settings = get_settings()

try:
    supabase = get_admin_client()
except SupabaseNotConfigured:
    # Import must not crash the whole app when credentials are missing; the
    # health endpoints report the problem instead.
    supabase = None
__all__ = [
    "supabase",
    "settings",
    "create_supabase_client",
    "get_admin_client",
    "supabase",
    "ping",
    "SupabaseNotConfigured",
]