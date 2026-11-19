"""Database access (existing import path preserved).

``url``, ``key`` and ``supabase`` are kept available for compatibility, but the
client is now created lazily and can be scoped to a single user session.
"""

from app.core.config import get_settings
from app.services.supabase_client import (
    SupabaseNotConfigured,
    create_supabase_client,
    get_admin_client,
    ping,
)

settings = get_settings()
url = settings.supabase_url
key = settings.supabase_key

try:
    supabase = get_admin_client()
except SupabaseNotConfigured:
    supabase = None
__all__ = [
    "supabase",
    "url",
    "key",
    "settings",
    "create_supabase_client",
    "get_admin_client",
    "ping",
    "SupabaseNotConfigured",
]