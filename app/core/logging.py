"""Structured logging setup for the forensics backend."""

import logging
import sys


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root logger formatting and log level."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    # Reduce noisy third-party engine logs unless explicitly debugging
    logging.getLogger("uvicorn.access").setLevel(numeric_level)
