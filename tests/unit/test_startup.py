"""
Unit tests for startup_check.py — env var validation, DB check, and Playwright check.
Network calls and DB operations are mocked. Playwright test runs for real.
"""
from unittest.mock import AsyncMock, patch

import pytest

import respx
import httpx

from startup_check import (
    _check_env_vars,
    _check_playwright,
    check_apify_balance,
    run_startup_checks,
    validate_settings,
)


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


def test_placeholder_apify_token_flagged_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """ILS-038: an unedited .env.example placeholder now fails _check_env_vars the same way
    an unset var does, instead of passing the old bare truthiness check as "present"."""
    monkeypatch.setenv("APIFY_TOKEN", "your_token_here")
    results = {name: (ok, msg) for name, ok, msg in _check_env_vars()}
    assert results["Env: APIFY_TOKEN"][0] is False
    assert "MISSING" in results["Env: APIFY_TOKEN"][1]


@pytest.mark.asyncio
async def test_db_write_check_passes(monkeypatch: pytest.MonkeyPatch, valid_settings: dict) -> None:
    """verify_db_write returning True → run_startup_checks returns True (no DB failure)."""
    monkeypatch.setenv("APIFY_TOKEN", "test-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")

    with patch("dotenv.load_dotenv"), \
         patch("config.loader.load_settings", return_value=valid_settings), \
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


# ── validate_settings ─────────────────────────────────────────────────────────

@pytest.fixture
def valid_settings() -> dict:
    """Minimal valid settings dict matching the _REQUIRED schema."""
    return {
        "schedule": {"run_days": ["sunday", "tuesday", "thursday"], "run_time": "08:00"},
        "telegram": {"alert_threshold": 0.7, "digest_top_n": 3},
        "geo": {"country": "Israel", "preferred_region": "central"},
        "scraping": {
            "max_concurrent_companies": 5,
            "max_playwright_pages": 5,
            "max_linkedin_results_per_query": 50,
            "request_delay_min": 2.0,
            "request_delay_max": 3.0,
            "max_companies_total": 200,
        },
        "scoring": {
            "model": "claude-sonnet-4-6",
            "max_tokens": 1024,
            "batch_size": 20,
            "default_score": 0.5,
        },
        "ranking": {
            "recency_daily_decay": 0.02,
            "recency_floor": 0.5,
            "central_region_boost": 1.1,
        },
        "expiry": {"missed_runs_threshold": 3},
        "cleanup": {"default_age_days": 60, "eligible_statuses": ["rejected", "expired"]},
        "apify": {"cost_per_result": 0.001, "min_balance_usd": 1.0},
        "notifications": {"channels": ["telegram"]},
        "db": {"path": "data/il-job-scraper.db", "retry_attempts": 5, "retry_delay_ms": 500},
    }


def test_valid_config_passes_silently(valid_settings: dict) -> None:
    """A fully valid config produces no errors and no warnings."""
    errors, warnings = validate_settings(valid_settings)
    assert errors == []
    assert warnings == []


def test_missing_required_section_returns_error(valid_settings: dict) -> None:
    """Removing an entire required section → error naming that section."""
    del valid_settings["scoring"]
    errors, warnings = validate_settings(valid_settings)
    assert any("scoring" in e for e in errors)
    assert warnings == []


def test_missing_required_nested_key_returns_error(valid_settings: dict) -> None:
    """Removing a required key within a section → error naming the dotted path."""
    del valid_settings["scoring"]["model"]
    errors, warnings = validate_settings(valid_settings)
    assert any("scoring.model" in e for e in errors)


def test_wrong_type_returns_error(valid_settings: dict) -> None:
    """Setting an int field to a string → error naming the key and actual type."""
    valid_settings["scoring"]["max_tokens"] = "lots"
    errors, warnings = validate_settings(valid_settings)
    assert any("scoring.max_tokens" in e for e in errors)
    assert any("str" in e for e in errors)


def test_unknown_nested_key_returns_warning_only(valid_settings: dict) -> None:
    """An extra key inside a known section → warning only, no errors."""
    valid_settings["scoring"]["temperature"] = 0.5
    errors, warnings = validate_settings(valid_settings)
    assert errors == []
    assert any("scoring.temperature" in w for w in warnings)


def test_unknown_top_level_section_returns_warning_only(valid_settings: dict) -> None:
    """An entirely new section → warning only, no errors."""
    valid_settings["email"] = {"to": "test@example.com"}
    errors, warnings = validate_settings(valid_settings)
    assert errors == []
    assert any("email" in w for w in warnings)


@pytest.mark.asyncio
async def test_invalid_config_aborts_before_api_calls(valid_settings: dict) -> None:
    """Config validation failure → run_startup_checks returns False without touching DB or network."""
    del valid_settings["scoring"]
    with (
        patch("dotenv.load_dotenv"),
        patch("config.loader.load_settings", return_value=valid_settings),
        patch("startup_check.init_db") as mock_init_db,
        patch("startup_check.verify_db_write") as mock_verify,
    ):
        result = await run_startup_checks(skip_playwright=True)

    assert result is False
    mock_init_db.assert_not_called()
    mock_verify.assert_not_called()
