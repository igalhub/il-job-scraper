import logging
import tempfile
from pathlib import Path

from logging_config import log_scrape_error, setup_logging


def test_setup_logging_adds_handlers() -> None:
    root = logging.getLogger()
    original_handlers = root.handlers[:]
    try:
        with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as f:
            log_path = f.name
        setup_logging(log_file=log_path)
        assert len(root.handlers) >= 2  # console + file
    finally:
        root.handlers = original_handlers


def test_log_scrape_error_writes_to_file() -> None:
    with tempfile.NamedTemporaryFile(suffix=".log", delete=False, mode="w") as f:
        log_path = f.name

    setup_logging(log_file=log_path)

    try:
        log_scrape_error("careers_agent", "Acme Corp", ValueError("timeout"), log_file=log_path)
        with open(log_path) as f:
            content = f.read()
        assert "careers_agent" in content
        assert "Acme Corp" in content
        assert "ValueError" in content
    finally:
        Path(log_path).unlink(missing_ok=True)
