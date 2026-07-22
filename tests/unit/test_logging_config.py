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


def test_log_scrape_error_never_leaks_authorization_header() -> None:
    """ILS-036: log_scrape_error() must only ever surface the exception message
    (str(exc)), never full request/response detail — a fake Authorization header
    value must never appear in the resulting log output. Cheap insurance against a
    future change that logs a full request/response object instead of just the
    exception message."""
    import httpx

    with tempfile.NamedTemporaryFile(suffix=".log", delete=False, mode="w") as f:
        log_path = f.name

    setup_logging(log_file=log_path)

    fake_key = "sk-ant-fakekey-XYZ123456789"
    request = httpx.Request(
        "GET",
        "https://api.example.com/v1/resource",
        headers={"Authorization": f"Bearer {fake_key}"},
    )
    response = httpx.Response(401, request=request, text="Unauthorized")

    try:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            log_scrape_error("test_agent", "Test Co", exc, log_file=log_path)
        with open(log_path) as f:
            content = f.read()
        assert fake_key not in content
        assert "Bearer" not in content
    finally:
        Path(log_path).unlink(missing_ok=True)
