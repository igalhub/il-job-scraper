"""Shared placeholder-value detection for env-var/API-key configuration checks.

Exact-match only against known .env.example placeholder strings — no substring/prefix
heuristic, so a real key can never be misflagged (ILS-038, generalizing the ILS-033
Firecrawl incident where a leftover placeholder passed a bare truthiness check).
"""

_PLACEHOLDER_VALUES = {
    "your_token_here",
    "your_key_here",
    "your_bot_token_here",
    "your_chat_id_here",
}


def is_placeholder_value(value: str | None) -> bool:
    """True if value is unset, empty, or an unedited .env.example placeholder."""
    if not value:
        return True
    return value in _PLACEHOLDER_VALUES
