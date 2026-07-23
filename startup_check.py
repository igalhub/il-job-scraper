import asyncio
import logging
import os
import sys

import httpx

from config.validation import is_placeholder_value
from storage.db import init_db, verify_db_write

logger = logging.getLogger(__name__)

# ── Config schema ─────────────────────────────────────────────────────────────

_FLOAT = (float, int)  # YAML parses "1" as int; accept both where float is expected

_REQUIRED: dict[str, dict[str, type | tuple]] = {
    "schedule": {"run_days": list, "run_time": str},
    "telegram": {"alert_threshold": _FLOAT, "digest_top_n": int},
    "geo": {"country": str, "preferred_region": str},
    "scraping": {
        "max_concurrent_companies": int,
        "max_playwright_pages": int,
        "max_linkedin_results_per_query": int,
        "request_delay_min": _FLOAT,
        "request_delay_max": _FLOAT,
        "max_companies_total": int,
    },
    "scoring": {"model": str, "max_tokens": int, "batch_size": int, "default_score": _FLOAT},
    "ranking": {
        "recency_daily_decay": _FLOAT,
        "recency_floor": _FLOAT,
        "central_region_boost": _FLOAT,
    },
    "expiry": {"missed_runs_threshold": int},
    "cleanup": {"default_age_days": int, "eligible_statuses": list},
    "apify": {"cost_per_result": _FLOAT, "min_balance_usd": _FLOAT},
    "notifications": {"channels": list},
    "db": {"path": str, "retry_attempts": int, "retry_delay_ms": int},
}


def validate_settings(settings: dict) -> tuple[list[str], list[str]]:
    """Validate settings dict against _REQUIRED schema.

    Returns (errors, warnings).
    - errors: missing sections/keys or wrong types → caller should abort
    - warnings: unknown sections or keys → log and continue (forward compatibility)
    """
    errors: list[str] = []
    warnings: list[str] = []

    for section in settings:
        if section not in _REQUIRED:
            warnings.append(f"Unknown config section '{section}' — ignoring")

    for section, fields in _REQUIRED.items():
        if section not in settings:
            errors.append(f"Missing required config section '{section}'")
            continue

        section_data = settings[section]
        if not isinstance(section_data, dict):
            errors.append(
                f"Config section '{section}' must be a mapping, "
                f"got {type(section_data).__name__}"
            )
            continue

        for key in section_data:
            if key not in fields:
                warnings.append(f"Unknown config key '{section}.{key}' — ignoring")

        for key, expected in fields.items():
            if key not in section_data:
                errors.append(f"Missing required config key '{section}.{key}'")
                continue
            value = section_data[key]
            if not isinstance(value, expected):
                type_name = (
                    expected.__name__
                    if isinstance(expected, type)
                    else "/".join(t.__name__ for t in expected)
                )
                errors.append(
                    f"Config key '{section}.{key}' must be {type_name}, "
                    f"got {type(value).__name__} ({value!r})"
                )

    return errors, warnings


# ── Env vars ──────────────────────────────────────────────────────────────────

REQUIRED_ENV_VARS = [
    "APIFY_TOKEN",
    "ANTHROPIC_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
]


async def _check_telegram(bot_token: str, chat_id: str, timeout: int = 10) -> tuple[bool, str]:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                url,
                json={"chat_id": chat_id, "text": "✅ IL Job Scraper startup check OK"},
            )
        if resp.status_code == 200:
            return True, "OK"
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except httpx.TimeoutException:
        return False, "Timeout connecting to Telegram API"
    except httpx.RequestError as e:
        return False, f"Request error: {e}"


async def _check_apify(token: str, timeout: int = 10) -> tuple[bool, str]:
    url = "https://api.apify.com/v2/users/me"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
        if resp.status_code == 200:
            data = resp.json()
            username = data.get("data", {}).get("username", "unknown")
            return True, f"Authenticated as {username}"
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except httpx.TimeoutException:
        return False, "Timeout connecting to Apify API"
    except httpx.RequestError as e:
        return False, f"Request error: {e}"


async def check_apify_balance(
    token: str, min_balance_usd: float, timeout: int = 2
) -> tuple[bool, str]:
    """
    Check Apify account prepaid balance. Returns (ok, message).
    Returns (True, ...) on any connectivity or parsing issue — never aborts on uncertainty.
    Returns (False, ...) only when balance is confirmed below threshold.
    Uses /v2/users/me which does not consume Apify credits.
    """
    if not token:
        return True, "no APIFY_TOKEN — skipping balance check"
    url = "https://api.apify.com/v2/users/me"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
        if resp.status_code != 200:
            logger.warning("[startup] Apify balance check HTTP %s — skipping", resp.status_code)
            return True, f"Apify API returned HTTP {resp.status_code} — skipping balance check"
        balance = resp.json().get("data", {}).get("availableBalance")
        if balance is None:
            logger.debug("[startup] availableBalance absent from Apify response — skipping check")
            return True, "Apify balance info unavailable — skipping threshold check"
        balance = float(balance)
        if balance < min_balance_usd:
            msg = (
                f"Apify balance ${balance:.2f} is below the ${min_balance_usd:.2f} threshold"
                f" — LinkedIn scraping may fail mid-run"
            )
            logger.error("[startup] %s", msg)
            return False, msg
        logger.info("[startup] Apify balance $%.2f (threshold $%.2f) — OK", balance, min_balance_usd)
        return True, f"Apify balance ${balance:.2f} — OK"
    except (httpx.TimeoutException, httpx.RequestError) as e:
        logger.warning("[startup] Apify balance check failed (%s) — continuing in degraded mode", e)
        return True, "Apify API unreachable — skipping balance check (degraded mode)"


async def _check_playwright(timeout: int = 30) -> tuple[bool, str]:
    try:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto("about:blank")
            await browser.close()
        return True, "Chromium launched and closed OK"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _check_env_vars() -> list[tuple[str, bool, str]]:
    results = []
    for var in REQUIRED_ENV_VARS:
        value = os.getenv(var)
        if not is_placeholder_value(value):
            results.append((f"Env: {var}", True, "present"))
        else:
            results.append((f"Env: {var}", False, "MISSING — add to .env"))
    return results


async def run_startup_checks(skip_playwright: bool = False) -> bool:
    """Run all startup checks. Returns True if all pass, False otherwise."""
    from dotenv import load_dotenv
    load_dotenv()

    from config.loader import load_settings
    config_errors, config_warnings = validate_settings(load_settings())
    for w in config_warnings:
        logger.warning("[startup] Config: %s", w)
    if config_errors:
        for e in config_errors:
            logger.error("[startup] Config: %s", e)
        logger.error("[startup] Config validation failed — fix settings.yaml and retry")
        return False

    init_db()

    checks: list[tuple[str, bool, str]] = []

    checks.extend(_check_env_vars())

    db_ok = verify_db_write()
    checks.append(("DB writable", db_ok, "OK" if db_ok else "Failed to write to DB"))

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    tg_ok, tg_msg = await _check_telegram(bot_token, chat_id)
    checks.append(("Telegram connectivity", tg_ok, tg_msg))

    apify_token = os.getenv("APIFY_TOKEN", "")
    ap_ok, ap_msg = await _check_apify(apify_token)
    checks.append(("Apify token", ap_ok, ap_msg))

    if not skip_playwright:
        pw_ok, pw_msg = await _check_playwright()
        checks.append(("Playwright", pw_ok, pw_msg))

    all_passed = True
    for name, passed, message in checks:
        icon = "✓" if passed else "✗"
        logger.info("%s %s — %s", icon, name, message)
        if not passed:
            all_passed = False

    if not all_passed:
        logger.error("Startup checks FAILED — fix the above errors before running the pipeline")
        return False

    logger.info("All startup checks passed")
    return True


def check_and_exit(skip_playwright: bool = False) -> None:
    passed = asyncio.run(run_startup_checks(skip_playwright=skip_playwright))
    if not passed:
        sys.exit(1)
