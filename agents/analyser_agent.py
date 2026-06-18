"""
Analyser Agent — on-demand job fit analysis and CV tailoring.
Called via `python main.py tailor --job-id <id>` or `--url <url>`.
Not part of the scheduled pipeline.
"""
import json
import logging
import os
import re
import sys
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

CV_STYLE: dict = {
    "font":             "Calibri",
    "name_size_pt":     21,
    "role_size_pt":     13,
    "body_size_pt":     11,
    "small_size_pt":    10,
    "sidebar_size_pt":  9,
    "sidebar_bg":       "#EBF3FB",   # light blue
    "header_colour":    "#1F4E79",   # dark blue
    "body_colour":      "#1A1A1A",   # near-black
    "subtitle_colour":  "#555555",   # grey
    "link_colour":      "#0563C1",
    # Page margins in DXA (1440 DXA = 1 inch)
    "page_margin_top":    650,
    "page_margin_bottom": 650,
    "page_margin_left":   900,
    "page_margin_right":  280,
    # Template table column widths in DXA
    "templates": {
        "infosystems": {"table": 11175, "sidebar": 3525, "content": 7650},
        "devops":      {"table": 10200, "sidebar": 3060, "content": 7140},
        "nvidia":      {"table": 9600,  "sidebar": 2900, "content": 6700},
    },
}

KNOWN_TEMPLATES = list(CV_STYLE["templates"].keys())

_TEMPLATE_SYSTEM = (
    "You are a professional CV consultant. Recommend which CV template to use for this job.\n"
    "Available templates: devops, nvidia, infosystems.\n\n"
    "Template guide:\n"
    "- devops: DevOps / Platform / SRE roles with broad infrastructure focus\n"
    "- nvidia: Roles with CI/CD, Docker, Kubernetes, or specific tech-stack emphasis\n"
    "- infosystems: Atlassian / Jira Admin / IT Operations / ISM roles\n\n"
    "Respond with ONLY a JSON object — no preamble, no markdown fences:\n"
    '{"template": "<name>", "reason": "<one sentence>"}'
)

_CONTENT_SYSTEM = (
    "You are a professional CV writer. Rewrite the candidate's CV for the specific job below.\n"
    "Keep all facts true — do not invent experience, skills, or achievements.\n"
    "Reframe and emphasise what is genuinely relevant.\n\n"
    "Return ONLY valid JSON with these exact keys:\n"
    "  role_title         (string: job title to display under candidate name)\n"
    "  summary            (string: 3-4 sentences tailored to this role)\n"
    "  sidebar_sections   (list of {heading, items: [string]})\n"
    "  work_experience    (list of {title, company, dates, bullets: [string]})\n"
    "  additional_section (optional object {heading, bullets: [string]})\n"
    "  sidebar_fixed      ({certifications: [], education: [], languages: []})\n"
    "No preamble, no markdown fences."
)


# ── Config loaders ────────────────────────────────────────────────────────────

def _load_profile(profile_path: Path | None = None) -> dict:
    path = profile_path or Path("config/profile.yaml")
    if not path.exists():
        sys.exit(
            f"Missing {path}. "
            "Copy config/profile.yaml.example to config/profile.yaml and fill in your details."
        )
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _get_template_dir() -> Path:
    tmpl_dir = Path("config/cv_templates")
    docx_files = list(tmpl_dir.glob("*.docx")) if tmpl_dir.exists() else []
    if not docx_files:
        sys.exit(
            f"No .docx template files found in {tmpl_dir}/. "
            "Add devops.docx, nvidia.docx, and/or infosystems.docx. "
            "See config/cv_templates/README.md for details."
        )
    return tmpl_dir


def _safe_slug(text: str, max_len: int = 20) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").lower()).strip("_")
    return slug[:max_len] or "unknown"


# ── Claude API calls ──────────────────────────────────────────────────────────

async def _recommend_template(
    job_description: str, profile: dict, api_key: str
) -> tuple[str, str]:
    """First Sonnet call: returns (template_name, reason)."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=api_key)
    payload = (
        f"JOB DESCRIPTION:\n{job_description[:3000]}\n\n"
        f"CANDIDATE PROFILE:\n{yaml.dump(profile, allow_unicode=True)}"
    )
    resp = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=256,
        system=_TEMPLATE_SYSTEM,
        messages=[{"role": "user", "content": payload}],
    )
    raw = resp.content[0].text.strip()
    start, end = raw.find("{"), raw.rfind("}")
    result: dict = json.loads(raw[start : end + 1])
    template = result.get("template", "devops").lower().strip()
    reason = result.get("reason", "")
    if template not in KNOWN_TEMPLATES:
        template = "devops"
    return template, reason


async def _generate_content(
    job_description: str, profile: dict, template_name: str, api_key: str
) -> dict:
    """Second Sonnet call: returns structured CV content dict."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=api_key)
    user_msg = (
        f"JOB DESCRIPTION:\n{job_description[:4000]}\n\n"
        f"CANDIDATE PROFILE:\n{yaml.dump(profile, allow_unicode=True)}\n\n"
        f"BASE TEMPLATE: {template_name}"
    )
    resp = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system=_CONTENT_SYSTEM,
        messages=[{"role": "user", "content": user_msg}],
    )
    raw = resp.content[0].text.strip()
    start, end = raw.find("{"), raw.rfind("}")
    return json.loads(raw[start : end + 1])


# ── docx builder ─────────────────────────────────────────────────────────────

def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _set_cell_background(cell, hex_color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.lstrip("#").upper())
    tc_pr.append(shd)


def _set_cell_width(cell, width_dxa: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = OxmlElement("w:tcW")
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")
    tc_pr.append(tc_w)


def _add_para(
    container,
    text: str,
    size_pt: int,
    bold: bool = False,
    hex_color: str | None = None,
    space_before_pt: float = 0.0,
) -> None:
    from docx.shared import Pt, RGBColor

    para = container.add_paragraph()
    para.paragraph_format.space_before = Pt(space_before_pt)
    para.paragraph_format.space_after = Pt(0)
    run = para.add_run(text)
    run.font.name = CV_STYLE["font"]
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    if hex_color:
        r, g, b = _hex_to_rgb(hex_color)
        run.font.color.rgb = RGBColor(r, g, b)


def _build_docx(content: dict, template_name: str, output_path: Path) -> None:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches

    tmpl = CV_STYLE["templates"].get(template_name, CV_STYLE["templates"]["devops"])
    sidebar_dxa = tmpl["sidebar"]
    content_dxa = tmpl["content"]

    doc = Document()

    # Page margins
    for sec in doc.sections:
        sec.top_margin    = Inches(CV_STYLE["page_margin_top"]    / 1440)
        sec.bottom_margin = Inches(CV_STYLE["page_margin_bottom"] / 1440)
        sec.left_margin   = Inches(CV_STYLE["page_margin_left"]   / 1440)
        sec.right_margin  = Inches(CV_STYLE["page_margin_right"]  / 1440)

    # Remove the default blank paragraph Word always inserts
    for para in list(doc.paragraphs):
        para._element.getparent().remove(para._element)

    # Header block: candidate name + role title
    candidate_name = content.get("candidate_name", "")
    role_title = content.get("role_title", "")
    if candidate_name:
        _add_para(doc, candidate_name, CV_STYLE["name_size_pt"],
                  bold=True, hex_color=CV_STYLE["header_colour"])
    if role_title:
        _add_para(doc, role_title, CV_STYLE["role_size_pt"],
                  hex_color=CV_STYLE["subtitle_colour"])

    # 2-column table
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"

    # Remove all table borders
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    tbl_pr.append(borders)

    sidebar_cell = table.cell(0, 0)
    content_cell = table.cell(0, 1)
    _set_cell_width(sidebar_cell, sidebar_dxa)
    _set_cell_width(content_cell, content_dxa)
    _set_cell_background(sidebar_cell, CV_STYLE["sidebar_bg"])

    # ── Sidebar ────────────────────────────────────────────────────────────
    sc = sidebar_cell
    for idx, section in enumerate(content.get("sidebar_sections", [])):
        before = 6.0 if idx > 0 else 0.0
        _add_para(sc, section.get("heading", "").upper(), CV_STYLE["small_size_pt"],
                  bold=True, hex_color=CV_STYLE["header_colour"], space_before_pt=before)
        for item in section.get("items", []):
            _add_para(sc, f"• {item}", CV_STYLE["sidebar_size_pt"],
                      hex_color=CV_STYLE["body_colour"])

    fixed = content.get("sidebar_fixed", {})
    for label, items in [
        ("CERTIFICATIONS", fixed.get("certifications", [])),
        ("EDUCATION",      fixed.get("education", [])),
        ("LANGUAGES",      fixed.get("languages", [])),
    ]:
        if items:
            _add_para(sc, label, CV_STYLE["small_size_pt"],
                      bold=True, hex_color=CV_STYLE["header_colour"], space_before_pt=6.0)
            for item in items:
                _add_para(sc, f"• {item}", CV_STYLE["sidebar_size_pt"],
                          hex_color=CV_STYLE["body_colour"])

    # ── Main content ───────────────────────────────────────────────────────
    cc = content_cell
    summary = content.get("summary", "")
    if summary:
        _add_para(cc, "PROFILE", CV_STYLE["small_size_pt"],
                  bold=True, hex_color=CV_STYLE["header_colour"])
        _add_para(cc, summary, CV_STYLE["body_size_pt"],
                  hex_color=CV_STYLE["body_colour"])

    experiences = content.get("work_experience", [])
    if experiences:
        _add_para(cc, "EXPERIENCE", CV_STYLE["small_size_pt"],
                  bold=True, hex_color=CV_STYLE["header_colour"], space_before_pt=8.0)
        for exp in experiences:
            _add_para(cc, exp.get("title", ""), CV_STYLE["body_size_pt"],
                      bold=True, hex_color=CV_STYLE["header_colour"], space_before_pt=4.0)
            subtitle = f"{exp.get('company', '')}  |  {exp.get('dates', '')}"
            _add_para(cc, subtitle, CV_STYLE["small_size_pt"],
                      hex_color=CV_STYLE["subtitle_colour"])
            for bullet in exp.get("bullets", []):
                _add_para(cc, f"• {bullet}", CV_STYLE["body_size_pt"],
                          hex_color=CV_STYLE["body_colour"])

    additional = content.get("additional_section")
    if additional and additional.get("bullets"):
        heading = additional.get("heading", "ADDITIONAL").upper()
        _add_para(cc, heading, CV_STYLE["small_size_pt"],
                  bold=True, hex_color=CV_STYLE["header_colour"], space_before_pt=8.0)
        for bullet in additional["bullets"]:
            _add_para(cc, f"• {bullet}", CV_STYLE["body_size_pt"],
                      hex_color=CV_STYLE["body_colour"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))


# ── Main entry point ──────────────────────────────────────────────────────────

async def run(
    job_id: int | None = None,
    url: str | None = None,
    base_template: str | None = None,
    db_path: Path | None = None,
) -> Path:
    """
    Analyse a job and generate a tailored CV .docx.
    Exits with code 1 and a clear message on missing profile or templates.
    Returns the path of the generated file.
    """
    from storage.db import DB_PATH as _DB_PATH, get_job_by_id

    if db_path is None:
        db_path = _DB_PATH

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ANTHROPIC_API_KEY not set. Add it to your .env file.")

    # ── Step 1: Load job description ──────────────────────────────────────
    job_description = ""
    company_slug = "unknown"
    role_slug = "unknown"
    job_id_str = "url"
    row: dict | None = None

    if job_id is not None:
        row = get_job_by_id(job_id, db_path)
        if row is None:
            sys.exit(f"Job ID {job_id} not found in DB.")
        job_description = row.get("raw_description") or (
            f"{row.get('title', '')} at {row.get('company_name', '')}"
        )
        company_slug = _safe_slug(row.get("company_name") or "")
        role_slug = _safe_slug(row.get("title") or "")
        job_id_str = str(job_id)
    elif url is not None:
        from scrapers.playwright_scraper import scrape_with_playwright
        from bs4 import BeautifulSoup

        html = await scrape_with_playwright(url)
        soup = BeautifulSoup(html, "lxml")
        job_description = soup.get_text(separator=" ", strip=True)[:4000]
        company_slug = _safe_slug(url.split("//")[-1].replace("/", "_"))
        role_slug = "cv"

    # ── Step 2: Load profile ──────────────────────────────────────────────
    profile = _load_profile()

    # ── Step 3: Verify templates exist ───────────────────────────────────
    _get_template_dir()

    # ── Step 4: Template recommendation or --base override ───────────────
    if base_template and base_template in KNOWN_TEMPLATES:
        template_name = base_template
        print(f"Using template: {template_name} (--base override)")
    else:
        template_name, reason = await _recommend_template(job_description, profile, api_key)
        others = [t for t in KNOWN_TEMPLATES if t != template_name]
        print(f"\nTemplate recommendation: {template_name}")
        if reason:
            print(f"Reason: {reason}")

        # ── Step 5: Confirm or override ───────────────────────────────────
        prompt = f"Use '{template_name}'? [Y/n/{'/'.join(others)}] "
        choice = input(prompt).strip().lower()
        if choice in ("n", "no"):
            choice = input(f"Choose template ({'/'.join(KNOWN_TEMPLATES)}): ").strip().lower()
        if choice in KNOWN_TEMPLATES:
            template_name = choice
        # empty / Y / y → keep recommendation

    print(f"Generating tailored CV using '{template_name}' template...")

    # ── Step 6: Content generation ────────────────────────────────────────
    content = await _generate_content(job_description, profile, template_name, api_key)

    # Inject candidate name from profile (not from Claude's output)
    profile_data = profile.get("profile") or {}
    content["candidate_name"] = profile_data.get("name", "")

    # ── Step 7: Build .docx ───────────────────────────────────────────────
    output_path = Path("analyses") / f"job_{job_id_str}_{company_slug}_{role_slug}.docx"
    _build_docx(content, template_name, output_path)

    # ── Step 8: Telegram completion notification ──────────────────────────
    try:
        from notifications.telegram import send_tailor_complete

        job_title_display = (row.get("title") or "") if row else content.get("role_title") or ""
        company_display = (row.get("company_name") or "") if row else ""
        score_display: float | None = (row.get("relevance_score") or None) if row else None
        await send_tailor_complete(
            job_title=job_title_display,
            company=company_display,
            output_path=output_path,
            template=template_name,
            job_score=score_display,
            job_id=job_id,
            url=url,
            base_template=base_template,
        )
    except Exception as e:
        logger.warning("[analyser] Telegram notification failed: %s", e)

    return output_path
