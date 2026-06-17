from config.loader import (
    get_active_companies,
    get_greenhouse_companies,
    get_lever_companies,
    get_linkedin_only_companies,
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
    assert len(lv) >= 1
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
