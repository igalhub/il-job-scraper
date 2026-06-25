import asyncio
import logging
import os
import sys

import httpx

from storage.db import init_db, verify_db_write

logger = logging.getLogger(__name__)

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
        if value:
            results.append((f"Env: {var}", True, "present"))
        else:
            results.append((f"Env: {var}", False, "MISSING — add to .env"))
    return results


async def run_startup_checks(skip_playwright: bool = False) -> bool:
    """Run all startup checks. Returns True if all pass, False otherwise."""
    from dotenv import load_dotenv
    load_dotenv()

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
