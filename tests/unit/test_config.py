from config.loader import (
    get_active_companies,
    get_greenhouse_companies,
    get_lever_companies,
    get_linkedin_only_companies,
    get_linkedin_urls,
    get_role_keywords,
    get_seniority_rules,
    load_companies,
    load_roles,
    load_settings,
)


def test_load_companies_returns_list() -> None:
    companies = load_companies()
    assert isinstance(companies, list)
    assert len(companies) >= 42  # seed list has 42 companies


def test_all_companies_have_name() -> None:
    for c in load_companies():
        assert "name" in c and c["name"]


def test_linkedin_only_companies_tagged() -> None:
    linkedin_only = get_linkedin_only_companies()
    # Brief specifies these 5 as linkedin_only
    expected = {"Check Point", "CyberArk", "Amdocs", "NICE Systems", "Akamai Israel"}
    assert expected.issubset(set(linkedin_only))


def test_greenhouse_companies_have_slug() -> None:
    gh = get_greenhouse_companies()
    assert len(gh) >= 5
    for c in gh:
        assert c.get("greenhouse_slug")


def test_lever_companies_have_slug() -> None:
    lv = get_lever_companies()
    for c in lv:
        assert c.get("lever_slug")


def test_load_roles_has_all_categories() -> None:
    roles = load_roles().get("roles", {})
    expected = {
        "devops_engineer", "junior_platform_engineer", "sre",
        "cloud_support", "it_operations", "release_engineer",
        "jira_admin", "technical_support",
    }
    assert expected.issubset(set(roles.keys()))


def test_jira_admin_seniority_is_senior_only() -> None:
    rules = get_seniority_rules()
    assert rules["jira_admin"] == ["senior"]


def test_devops_seniority_is_junior_mid() -> None:
    rules = get_seniority_rules()
    assert set(rules["devops_engineer"]) == {"junior", "mid"}


def test_role_keywords_not_empty() -> None:
    keywords = get_role_keywords()
    for cat, kws in keywords.items():
        assert len(kws) >= 1, f"{cat} has no keywords"


def test_load_settings_has_required_keys() -> None:
    settings = load_settings()
    assert "schedule" in settings
    assert "scraping" in settings
    assert "scoring" in settings
    assert settings["schedule"]["run_days"] == ["sunday", "tuesday", "thursday"]


def test_get_active_companies_all_active() -> None:
    active = get_active_companies()
    assert all(c.get("active", True) is not False for c in active)


# ── LinkedIn NOT-keyword quoting (ILS-021) ──────────────────────────────────
# Live verification found LinkedIn job search silently ignores unquoted NOT terms
# (bare `NOT Senior` returns the identical result set as no NOT clause at all).
# These guard against a future edit accidentally dropping the quotes.

def test_junior_mid_urls_use_quoted_not_terms() -> None:
    urls = get_linkedin_urls()
    junior_mid_roles = ["devops_engineer", "junior_platform_engineer", "sre"]
    for role in junior_mid_roles:
        url = urls[role]["url"]
        for term in ["Senior", "Principal", "Staff", "Sr."]:
            quoted = f"NOT%20%22{term}%22"
            assert quoted in url, f"{role} URL missing quoted NOT term {term!r}: {url}"


def test_junior_mid_urls_have_no_bare_not_terms() -> None:
    urls = get_linkedin_urls()
    junior_mid_roles = ["devops_engineer", "junior_platform_engineer", "sre"]
    for role in junior_mid_roles:
        url = urls[role]["url"]
        for term in ["NOT%20Senior%20", "NOT%20Principal%20", "NOT%20Staff%20", "NOT%20Sr%20"]:
            assert term not in url, f"{role} URL has a bare (unquoted) NOT term: {url}"


def test_any_and_senior_role_urls_have_no_not_terms() -> None:
    urls = get_linkedin_urls()
    no_not_roles = [
        "cloud_support", "it_operations", "release_engineer",
        "technical_support", "jira_admin",
    ]
    for role in no_not_roles:
        assert "NOT" not in urls[role]["url"]
