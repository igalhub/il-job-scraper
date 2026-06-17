import yaml
from pathlib import Path
from functools import lru_cache

CONFIG_DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def load_companies() -> list[dict]:
    with open(CONFIG_DIR / "companies.yaml", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("companies", [])


@lru_cache(maxsize=1)
def load_roles() -> dict:
    with open(CONFIG_DIR / "roles.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_settings() -> dict:
    with open(CONFIG_DIR / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_active_companies() -> list[dict]:
    return [c for c in load_companies() if c.get("active", True) is not False]


def get_greenhouse_companies() -> list[dict]:
    return [c for c in load_companies() if c.get("greenhouse_slug")]


def get_lever_companies() -> list[dict]:
    return [c for c in load_companies() if c.get("lever_slug")]


def get_linkedin_only_companies() -> list[str]:
    return [c["name"] for c in load_companies() if c.get("scraper") == "linkedin_only"]


def get_role_keywords() -> dict[str, list[str]]:
    """Return {role_category: [keywords]} for all roles."""
    roles = load_roles().get("roles", {})
    return {cat: cfg["keywords"] for cat, cfg in roles.items()}


def get_seniority_rules() -> dict[str, list[str]]:
    """Return {role_category: [allowed_seniority_levels]} for all roles."""
    roles = load_roles().get("roles", {})
    return {cat: cfg["seniority"] for cat, cfg in roles.items()}


@lru_cache(maxsize=1)
def get_linkedin_urls() -> dict[str, dict]:
    """Return {role_category: {"url": ..., "label": ...}} from linkedin_urls.yaml."""
    with open(CONFIG_DIR / "linkedin_urls.yaml", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data.get("urls", {})
