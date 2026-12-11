"""Logging: technical events only. Never log full paper text or full prompts."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_configured: set[str] = set()


def setup_logging(logs_dir: Path, level: int = logging.INFO) -> logging.Logger:
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("researchmate")
    key = str(logs_dir.resolve())
    if key in _configured:
        return logger
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    logger.setLevel(level)
    fh = RotatingFileHandler(logs_dir / "researchmate.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(fh)
    logger.propagate = False
    _configured.clear()
    _configured.add(key)
    return logger


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger("researchmate" + (f".{name}" if name else ""))


def clear_logs(logs_dir: Path) -> int:
    """Truncate log files. Returns number of files cleared."""
    n = 0
    for p in logs_dir.glob("researchmate.log*"):
        try:
            p.write_text("", encoding="utf-8")
            n += 1
        except OSError:
            pass
    return n


def short(text: str, n: int = 80) -> str:
    """Abbreviate user content before it goes into a log line."""
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"
