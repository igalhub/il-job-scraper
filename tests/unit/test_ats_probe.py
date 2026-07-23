"""
Unit tests for scrapers/ats_probe.py's pure slug-variant generation logic.
No network calls — see tests/integration/test_ats_probe_network.py for the authenticity checks.
"""
from scrapers.ats_probe import generate_slug_variants, _name_matches, _extract_title


def test_raw_linkedin_slug_included() -> None:
    variants = generate_slug_variants({"name": "Cato Networks", "linkedin_slug": "cato-networks"})
    assert "cato-networks" in variants


def test_hyphen_stripped_variant() -> None:
    variants = generate_slug_variants({"name": "Cato Networks", "linkedin_slug": "cato-networks"})
    assert "catonetworks" in variants


def test_lowercase_no_spaces_variant() -> None:
    variants = generate_slug_variants({"name": "Redis Labs", "linkedin_slug": "redis-labs"})
    assert "redislabs" in variants


def test_first_word_only_variant() -> None:
    variants = generate_slug_variants({"name": "Redis Labs", "linkedin_slug": "redis-labs"})
    assert "redis" in variants


def test_common_suffix_stripped_variant() -> None:
    # "Labs" is a known common suffix — stripped form should also be generated
    variants = generate_slug_variants({"name": "Redis Labs", "linkedin_slug": "redis-labs"})
    assert "redis" in variants  # first-word and suffix-stripped both produce "redis" here


def test_no_duplicate_variants() -> None:
    variants = generate_slug_variants({"name": "Wiz", "linkedin_slug": "wiz-io"})
    assert len(variants) == len(set(variants))


def test_dotted_company_name_preserved() -> None:
    # monday.com's real slug is "monday.com" — the dot must survive lowercase-no-spaces filtering
    variants = generate_slug_variants({"name": "monday.com", "linkedin_slug": "monday-com"})
    assert "monday.com" in variants


def test_missing_linkedin_slug_does_not_crash() -> None:
    variants = generate_slug_variants({"name": "Some Company"})
    assert "somecompany" in variants


def test_single_word_name_no_suffix_stripping_attempted() -> None:
    variants = generate_slug_variants({"name": "Wiz", "linkedin_slug": "wiz-io"})
    # "Wiz" has only one word — no suffix-stripped variant should be added beyond what
    # first-word/lowercase-no-space already produce
    assert variants.count("wiz") == 1


# ── Name-matching helper ────────────────────────────────────────────────────

def test_name_matches_exact() -> None:
    assert _name_matches("Payoneer", "Payoneer")


def test_name_matches_substring_in_page_title() -> None:
    assert _name_matches("Snyk", "Snyk Jobs")


def test_name_matches_rejects_unrelated_name() -> None:
    assert not _name_matches("Payoneer", "Jobs")


def test_name_matches_rejects_empty_candidate() -> None:
    assert not _name_matches("Payoneer", "")


# ── Title extraction ─────────────────────────────────────────────────────────

def test_extract_title_basic() -> None:
    html = "<html><head><title>Snyk Jobs</title></head><body></body></html>"
    assert _extract_title(html) == "Snyk Jobs"


def test_extract_title_missing_returns_empty() -> None:
    html = "<html><head></head><body>no title here</body></html>"
    assert _extract_title(html) == ""
