import logging
import sys
from pathlib import Path

LOG_FORMAT = "%(asctime)s · %(name)s · %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(log_file: str = "errors.log", level: int = logging.INFO) -> None:
    root = logging.getLogger()
    root.setLevel(level)

    if root.handlers:
        root.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    root.addHandler(console)

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    root.addHandler(file_handler)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("playwright").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)


def log_scrape_error(agent: str, company: str, exc: Exception,
                     log_file: str = "errors.log") -> None:
    """Structured error log entry: timestamp · agent · company · exception."""
    logger = logging.getLogger(agent)
    logger.error("[%s] %s — %s: %s", agent, company, type(exc).__name__, exc)
