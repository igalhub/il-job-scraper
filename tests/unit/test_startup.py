"""
Unit tests for startup_check.py — env var validation, DB check, and Playwright check.
Network calls and DB operations are mocked. Playwright test runs for real.
"""
from unittest.mock import AsyncMock, patch

import pytest

import respx
import httpx

from startup_check import _check_env_vars, _check_playwright, check_apify_balance, run_startup_checks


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


# ── check_apify_balance ───────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_check_apify_balance_ok() -> None:
    """Balance above threshold → returns (True, message containing balance amount)."""
    respx.get("https://api.apify.com/v2/users/me").mock(
        return_value=httpx.Response(200, json={"data": {"availableBalance": 5.50}})
    )
    ok, msg = await check_apify_balance(token="test-token", min_balance_usd=1.0)
    assert ok is True
    assert "5.50" in msg


@pytest.mark.asyncio
@respx.mock
async def test_check_apify_balance_low() -> None:
    """Balance below threshold → returns (False, message with both amounts)."""
    respx.get("https://api.apify.com/v2/users/me").mock(
        return_value=httpx.Response(200, json={"data": {"availableBalance": 0.25}})
    )
    ok, msg = await check_apify_balance(token="test-token", min_balance_usd=1.0)
    assert ok is False
    assert "0.25" in msg
    assert "1.00" in msg


@pytest.mark.asyncio
@respx.mock
async def test_check_apify_balance_api_unreachable() -> None:
    """Timeout → returns (True, degraded-mode message) — never aborts on connectivity issues."""
    respx.get("https://api.apify.com/v2/users/me").mock(
        side_effect=httpx.TimeoutException("timed out")
    )
    ok, msg = await check_apify_balance(token="test-token", min_balance_usd=1.0)
    assert ok is True
    assert "degraded" in msg.lower()
