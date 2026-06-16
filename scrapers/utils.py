import re
import unicodedata
from datetime import datetime, timedelta, timezone

HEBREW_RE = re.compile(r"^[֐-׿\s\W]+$")


def is_hebrew_title(title: str) -> bool:
    """Return True if the job title consists entirely of Hebrew characters (+ punctuation/spaces)."""
    return bool(HEBREW_RE.match(title.strip()))


def parse_relative_date(text: str, scraped_at: datetime) -> str:
    """
    Resolve a relative date string to an ISO 8601 UTC string.
    Handles English and Hebrew variants.
    Returns scraped_at as fallback if the input is unparseable.
    Never raises.

    Examples:
      "today" / "היום"               → scraped_at
      "yesterday" / "אתמול"          → scraped_at - 1 day
      "3 days ago" / "לפני 3 ימים"   → scraped_at - 3 days
      "a week ago" / "לפני שבוע"     → scraped_at - 7 days
      "2 weeks ago" / "לפני 2 שבועות" → scraped_at - 14 days
      "a month ago" / "לפני חודש"    → scraped_at - 30 days
    """
    if not text:
        return _fmt(scraped_at)

    try:
        normalised = text.lower().strip()

        # Today
        if normalised in ("today", "היום", "just now", "just posted"):
            return _fmt(scraped_at)

        # Yesterday
        if normalised in ("yesterday", "אתמול"):
            return _fmt(scraped_at - timedelta(days=1))

        # "N days ago" / "לפני N ימים"
        m = re.search(r"(\d+)\s*(?:days?\s*ago|ימים)", normalised)
        if m:
            return _fmt(scraped_at - timedelta(days=int(m.group(1))))

        # "a day ago" / "1 day ago"
        if re.search(r"\b(?:a|1)\s+day\s+ago\b", normalised):
            return _fmt(scraped_at - timedelta(days=1))

        # "N weeks ago" / "לפני N שבועות"
        m = re.search(r"(\d+)\s*(?:weeks?\s*ago|שבועות)", normalised)
        if m:
            return _fmt(scraped_at - timedelta(weeks=int(m.group(1))))

        # "a week ago" / "week ago" / "לפני שבוע"
        if re.search(r"\b(?:a|1)?\s*week\s*ago\b|לפני\s*שבוע", normalised):
            return _fmt(scraped_at - timedelta(weeks=1))

        # "N months ago" / "לפני N חודשים"
        m = re.search(r"(\d+)\s*(?:months?\s*ago|חודשים)", normalised)
        if m:
            return _fmt(scraped_at - timedelta(days=int(m.group(1)) * 30))

        # "a month ago" / "לפני חודש"
        if re.search(r"\b(?:a|1)?\s*month\s*ago\b|לפני\s*חודש", normalised):
            return _fmt(scraped_at - timedelta(days=30))

        # Try parsing as an absolute date (e.g. "2026-06-17")
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%B %d, %Y"):
            try:
                dt = datetime.strptime(normalised, fmt)
                return _fmt(dt.replace(tzinfo=timezone.utc))
            except ValueError:
                continue

        return _fmt(scraped_at)

    except Exception:
        return _fmt(scraped_at)


def _fmt(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
