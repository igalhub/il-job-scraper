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
