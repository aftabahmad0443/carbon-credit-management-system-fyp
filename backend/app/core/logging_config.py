"""Logging setup shared by the application and CLI entry point."""

import logging
import os

CONFIGURED = False


def configure_logging() -> None:
    global CONFIGURED
    if CONFIGURED:
        return
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    # Access tokens are never logged, but keep the HTTP layer quiet by default.
    logging.getLogger("httpx").setLevel("WARNING")
    CONFIGURED = True
