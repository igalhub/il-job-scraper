import pytest


@pytest.fixture(autouse=True)
def isolate_telegram_env(monkeypatch):
    """Strip real Telegram credentials injected by load_dotenv() at import time.

    main.py calls load_dotenv() at module level, so credentials land in
    os.environ during pytest collection before any fixture can intercept.
    Removing them before every test ensures no notification call that escapes
    a mock can reach the real Telegram API.
    """
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
