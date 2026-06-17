"""
Unit tests for startup_check.py — env var validation, DB check, and Playwright check.
Network calls and DB operations are mocked. Playwright test runs for real.
"""
from unittest.mock import AsyncMock, patch

import pytest

from startup_check import _check_env_vars, _check_playwright, run_startup_checks


def test_missing_apify_token_exits_with_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """APIFY_TOKEN unset → _check_env_vars flags it as MISSING."""
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    results = {name: (ok, msg) for name, ok, msg in _check_env_vars()}
    assert results["Env: APIFY_TOKEN"][0] is False
    assert "MISSING" in results["Env: APIFY_TOKEN"][1]


def test_missing_telegram_token_exits_with_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """TELEGRAM_BOT_TOKEN unset → _check_env_vars flags it as MISSING."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    results = {name: (ok, msg) for name, ok, msg in _check_env_vars()}
    assert results["Env: TELEGRAM_BOT_TOKEN"][0] is False
    assert "MISSING" in results["Env: TELEGRAM_BOT_TOKEN"][1]


@pytest.mark.asyncio
async def test_db_write_check_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    """verify_db_write returning True → run_startup_checks returns True (no DB failure)."""
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")

    with patch("dotenv.load_dotenv"), \
         patch("startup_check.init_db"), \
         patch("startup_check.verify_db_write", return_value=True), \
         patch("startup_check._check_telegram", new_callable=AsyncMock, return_value=(True, "OK")), \
         patch("startup_check._check_apify", new_callable=AsyncMock, return_value=(True, "OK")):
        result = await run_startup_checks(skip_playwright=True)

    assert result is True


@pytest.mark.asyncio
async def test_playwright_check_passes() -> None:
    """_check_playwright succeeds when Playwright + Chromium are installed."""
    ok, msg = await _check_playwright()
    assert ok is True, f"Playwright check failed: {msg}"
