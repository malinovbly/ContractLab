"""Bounded JSON logs; third-party HTTP request logging is never enabled."""

import logging
from logging.handlers import RotatingFileHandler

from contractlab.settings import settings


def configure_logging(component: str) -> None:
    handler = RotatingFileHandler(
        settings().directory / (component + ".jsonl"),
        maxBytes=5 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
