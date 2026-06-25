"""
Notification router — dispatches to all configured channel implementations.

Channel selection is driven by config/settings.yaml:
    notifications:
      channels: [telegram]

Adding a new channel requires only:
  1. A new notifications/<name>.py module implementing the functions below.
  2. Adding <name> to the channels list in settings.yaml.
No call site changes needed.
"""
import importlib
import logging
from typing import Any

from config.loader import load_settings

logger = logging.getLogger(__name__)


def _channels() -> list:
    settings = load_settings()
    names = settings.get("notifications", {}).get("channels", ["telegram"])
    modules = []
    for name in names:
        try:
            modules.append(importlib.import_module(f"notifications.{name}"))
        except ImportError:
            logger.error("[router] Unknown notification channel: %s — skipping", name)
    return modules


async def send_alert(message: str, level: str = "warning") -> None:
    """Send a plain-text alert to all configured channels."""
    for ch in _channels():
        await ch.send_message(message)


async def send_digest(summary: Any) -> bool:
    """Send end-of-run digest to all configured channels."""
    return any([await ch.send_digest(summary) for ch in _channels()])


async def send_instant_alert(job: Any) -> bool:
    """Send instant high-score job alert to all configured channels."""
    return any([await ch.send_instant_alert(job) for ch in _channels()])


async def send_tailor_complete(**kwargs: Any) -> bool:
    """Send CV tailor completion notification to all configured channels."""
    return any([await ch.send_tailor_complete(**kwargs) for ch in _channels()])


async def send_test_ping() -> bool:
    """Send connectivity test ping to all configured channels."""
    return any([await ch.send_test_ping() for ch in _channels()])
