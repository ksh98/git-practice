"""Logging helpers: file + console output with optional GUI signal handler.

The logger itself is Qt-free.  The GUI attaches its own ``logging.Handler`` (a
thin wrapper around a Qt signal) at runtime so log records can be shown in the
per-step log windows -- see ``gui/worker.py``.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logger(
    name: str = "report_gen",
    log_dir: Optional[str | Path] = None,
    level: str | int = "INFO",
    to_console: bool = True,
) -> logging.Logger:
    """Create (or reconfigure) a logger writing to a timestamped file.

    Args:
        name: Logger name.
        log_dir: Directory for the ``{timestamp}.log`` file; ``None`` disables
            file logging (console only).
        level: Log level name or numeric level.
        to_console: Whether to also emit to ``stderr``.

    Returns:
        The configured :class:`logging.Logger`.
    """
    logger = logging.getLogger(name)
    logger.setLevel(_coerce_level(level))
    # Remove pre-existing handlers so repeated calls don't duplicate output.
    for handler in list(logger.handlers):
        logger.removeHandler(handler)

    formatter = logging.Formatter(_LOG_FORMAT, _DATE_FORMAT)

    if to_console:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)

    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_handler = logging.FileHandler(log_dir / f"{stamp}.log", encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    logger.propagate = False
    return logger


def set_level(logger: logging.Logger, level: str | int) -> None:
    """Change the level of ``logger`` and all its handlers."""
    lvl = _coerce_level(level)
    logger.setLevel(lvl)
    for handler in logger.handlers:
        handler.setLevel(lvl)


def _coerce_level(level: str | int) -> int:
    """Convert a level name or number to a numeric logging level."""
    if isinstance(level, int):
        return level
    return getattr(logging, str(level).upper(), logging.INFO)
