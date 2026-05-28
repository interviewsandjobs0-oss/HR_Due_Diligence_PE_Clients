"""
Generate a PE-ready PDF deck from master_dataset.json and chart PNGs.
Uses ReportLab Platypus — pure Python, no system deps.
Output: .tmp/pe_hr_diligence_{target}_{date}.pdf
"""
import json
import os
from datetime import datetime
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()

# ReportLab imports
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    FrameBreak,
    HRFlowable,
    Image,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.frames import Frame

# Brand colors
PE_BLUE = colors.HexColor("#1B3A6B")
PE_LIGHT = colors.HexColor("#EBF3FB")
GRAY_LIGHT = colors.HexColor("#F9FAFB")
GRAY_MED = colors.HexColor("#6B7280")
GRAY_DARK = colors.HexColor("#1F2937")
GREEN = colors.HexColor("#166534")
GREEN_BG = colors.HexColor("#DCFCE7")
RED = colors.HexColor("#991B1B")
RED_BG = colors.HexColor("#FEE2E2")
AMBER = colors.HexColor("#92400E")
AMBER_BG = colors.HexColor("#FEF3C7")

PAGE_W, PAGE_H = landscape(letter)
MARGIN = 0.5 * inch


def _styles():
    base = getSampleStyleSheet()

    def s(name, **kw):
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "title": s("title", fontSize=32, textColor=colors.white, fontName="Helvetica-Bold", alignment=TA_CENTER, spaceAfter=6),
        "subtitle": s("subtitle", fontSize=14, textColor=colors.HexColor("#B0CFE0"), fontName="Helvetica", alignment=TA_CENTER),
        "section_header": s("sec_hdr", fontSize=16, textColor=PE_BLUE, fontName="Helvetica-Bold", spaceBefore=12, spaceAfter=6),
        "sub_header": s("sub_hdr", fontSize=12, textColor=PE_BLUE, fontName="Helvetica-Bold", spaceBefore=8, spaceAfter=4),
        "body": s("body", fontSize=9.5, textColor=GRAY_DARK, leading=14),
        "body_sm": s("body_sm", fontSize=8.5, textColor=GRAY_DARK, leading=12),
        "note": s("note", fontSize=8, textColor=GRAY_MED, leading=11, fontName="Helvetica-Oblique"),
        "red_flag": s("red_flag", fontSize=9.5, textColor=RED, fontName="Helvetica-Bold"),
        "green_flag": s("green_flag", fontSize=9.5, textColor=GREEN, fontName="Helvetica-Bold"),
        "amber_flag": s("amber_flag", fontSize=9.5, textColor=AMBER, fontName="Helvetica-Bold"),
        "metric_label": s("metric_label", fontSize=9, textColor=GRAY_MED, fontName="Helvetica-Bold"),
        "metric_value": s("metric_value", fontSize=13, textColor=PE_BLUE, fontName="Helvetica-Bold"),
        "footer": s("footer", fontSize=7.5, textColor=GRAY_MED, alignment=TA_CENTER),
        "watermark": s("watermark", fontSize=11, textColor=GRAY_MED, fontName="Helvetica-Oblique"),
    }


def _add_page_template(doc):
    """Register a landscape letter page template with header bar and footer."""
    def header_footer(canvas, doc):
        canvas.saveState()
        # Blue header band
        canvas.setFillColor(PE_BLUE)
        canvas.rect(0, PAGE_H - 0.4 * inch, PAGE_W, 0.4 * inch, fill=1, stroke=0)

        # Header text
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(colors.white)
        canvas.drawString(MARGIN, PAGE_H - 0.27 * inch, "PE HUMAN CAPITAL DUE DILIGENCE")
        canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 0.27 * inch, f"CONFIDENTIAL — {doc.report_date}")

        # Footer
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRAY_MED)
        canvas.drawString(MARGIN, 0.25 * inch, "Confidential. For authorized recipient use only. Data sourced from publicly available information.")
        canvas.drawCentredString(PAGE_W / 2, 0.25 * inch, f"Page {doc.page}")
        canvas.drawRightString(PAGE_W - MARGIN, 0.25 * inch, "Prepared by automated PE HR due diligence system")

        canvas.restoreState()

    frame = Frame(
        MARGIN,
        0.5 * inch,
        PAGE_W - 2 * MARGIN,
        PAGE_H - 0.4 * inch - 0.6 * inch,
        id="main",
    )
    tmpl = PageTemplate(id="main", frames=[frame], onPage=header_footer)
    doc.addPageTemplates([tmpl])


def _safe_img(path: str, width: float, height: float = None):
    """Return an Image or a placeholder Paragraph if file missing."""
    if path and Path(path).exists():
        try:
            img = Image(path, width=width, height=height or width * 0.5)
            img.hAlign = "CENTER"
            return img
        except Exception:
            pass
    return Paragraph("[Chart not available]", _styles()["note"])


def _score_color(score: str | None) -> colors.Color:
    return {
        "green": GREEN_BG, "red": RED_BG, "yellow": AMBER_BG
    }.get(score or "", GRAY_LIGHT)


def _score_text_color(score: str | None) -> colors.Color:
    return {"green": GREEN, "red": RED, "yellow": AMBER}.get(score or "", GRAY_MED)


def _fmt(val, suffix="", precision=1) -> str:
    if val is None:
        return "N/A"
    if isinstance(val, float):
        return f"{val:.{precision}f}{suffix}"
    return f"{val}{suffix}"


# ─── Page builders ─────────────────────────────────────────────────────────────

def page_cover(dataset: dict, ST: dict) -> list:
    target = dataset["target"].capitalize()
    date = dataset.get("generated_at", "")[:10]
    companies = [c["company"].capitalize() for c in dataset["companies"] if not c.get("is_target")]

    elements = [Spacer(1, 1.2 * inch)]
    elements.append(Paragraph(f"<b>{target}</b>", _styles()["title"]))
    elements.append(Spacer(1, 0.1 * inch))
    elements.append(Paragraph("Human Capital Due Diligence", _styles()["subtitle"]))
    elements.append(Spacer(1, 0.2 * inch))
    elements.append(Paragraph(
        f"Benchmarked against: {' | '.join(companies)}",
        ParagraphStyle("peers", fontSize=11, textColor=colors.HexColor("#B0D4E8"), alignment=TA_CENTER),
    ))
    elements.append(Spacer(1, 0.3 * inch))
    elements.append(Paragraph(date, _styles()["subtitle"]))
    elements.append(Spacer(1, 0.5 * inch))
    elements.append(Paragraph(
        "CONFIDENTIAL — DRAFT — FOR AUTHORIZED RECIPIENT USE ONLY",
        _styles()["watermark"],
    ))
    return elements


def _cover_canvas(canvas, doc):
    """Full-page dark blue cover — overrides the normal template for page 1."""
    canvas.saveState()
    canvas.setFillColor(PE_BLUE)
    canvas.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GRAY_MED)
    canvas.drawCentredString(PAGE_W / 2, 0.3 * inch, "Confidential. Data sourced from LinkedIn, Glassdoor, Indeed, Crunchbase and public news sources.")
    canvas.restoreState()


def page_executive_summary(dataset: dict, exec_summary_path: str, ST: dict) -> list:
    flags = dataset.get("target_flags", {})
    target = dataset["target"].capitalize()

    elements = [
        Paragraph("Executive Summary", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
    ]

    # Narrative summary text
    summary_text = ""
    if exec_summary_path and Path(exec_summary_path).exists():
        with open(exec_summary_path, encoding="utf-8") as f:
            summary_text = f.read().strip()

    if summary_text:
        for para in summary_text.split("\n\n"):
            if para.strip():
                elements.append(Paragraph(para.strip(), ST["body"]))
                elements.append(Spacer(1, 0.1 * inch))

    elements.append(Spacer(1, 0.15 * inch))

    # Red/Green flag boxes side by side
    def flag_table(flag_list: list, label: str, bg: colors.Color, tc: colors.Color) -> Table:
        rows = [[Paragraph(f"<b>{label}</b>", ParagraphStyle("fh", fontSize=10, textColor=tc, fontName="Helvetica-Bold"))]]
        for f in flag_list[:5]:
            rows.append([Paragraph(f"• {f['finding']}", ParagraphStyle("fb", fontSize=8.5, textColor=GRAY_DARK, leading=12))])
        if not flag_list:
            rows.append([Paragraph("None identified from available data.", ParagraphStyle("fn", fontSize=8.5, textColor=GRAY_MED, fontName="Helvetica-Oblique"))])
        t = Table(rows, colWidths=[(PAGE_W - 2 * MARGIN - 0.2 * inch) / 2])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg),
            ("BOX", (0, 0), (-1, -1), 0.5, tc),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [bg, colors.white]),
        ]))
        return t

    half_w = (PAGE_W - 2 * MARGIN - 0.2 * inch) / 2
    flag_combined = Table(
        [[
            flag_table(flags.get("red_flags", []), "⚠  KEY RISKS", RED_BG, RED),
            Spacer(0.2 * inch, 1),
            flag_table(flags.get("green_flags", []), "✓  STRENGTHS", GREEN_BG, GREEN),
        ]],
        colWidths=[half_w, 0.2 * inch, half_w],
    )
    elements.append(flag_combined)
    return elements


def page_methodology(ST: dict) -> list:
    elements = [
        Paragraph("Methodology & Data Sources", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
    ]

    sources = [
        ["Data Source", "Metrics Collected", "Method"],
        ["LinkedIn (Public)", "Headcount, YoY growth, job count, C-suite profiles", "Selenium + stealth headers"],
        ["Glassdoor", "Overall/sub-scores, CEO approval, review themes", "__NEXT_DATA__ JSON extraction"],
        ["Indeed", "Rating, review count, open job count", "curl-cffi browser impersonation"],
        ["Google News RSS", "Recent news sentiment (90 days)", "RSS feed parsing"],
        ["Company Careers Pages", "Open roles by department, ATS type", "Direct scraping + ATS APIs"],
        ["Crunchbase", "Funding stage, founding year, employee range", "__NEXT_DATA__ JSON extraction"],
    ]

    tbl = Table(sources, colWidths=[2.2 * inch, 4.5 * inch, 2.5 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PE_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E5E7EB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRAY_LIGHT]),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(tbl)
    elements.append(Spacer(1, 0.2 * inch))
    elements.append(Paragraph(
        "<b>Important caveats:</b> Data is scraped from publicly available sources and may be incomplete or delayed. "
        "Headcount figures reflect LinkedIn's published ranges. Glassdoor scores represent employee-submitted reviews and "
        "may not reflect recent organizational changes. Gender diversity figures are estimated via first-name inference "
        "and should be treated as directional only. This report should be supplemented with management interviews and "
        "primary HR data requests during formal due diligence.",
        ST["note"],
    ))
    return elements


def _company_profile_page(co: dict, chart_paths: dict, ST: dict, is_target: bool) -> list:
    m = co["metrics"]
    scores = co["scores"]
    company = co["company"].capitalize()
    tag = " ★ TARGET" if is_target else ""

    elements = [
        Paragraph(f"{company}{tag} — People & Culture Profile", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
    ]

    # Key metrics table
    def metric_cell(label, value, score=None) -> list:
        bg = _score_color(score)
        tc = _score_text_color(score)
        return [
            Paragraph(label, ST["metric_label"]),
            Paragraph(f"<b>{value}</b>", ParagraphStyle("mv", fontSize=12, textColor=tc, fontName="Helvetica-Bold")),
        ]

    kpi_data = [
        ["Headcount", _fmt(m.get("headcount") or m.get("headcount_range")), None,
         "YoY Growth", _fmt(m.get("yoy_growth_pct"), "%"), "yoy_growth_pct"],
        ["Glassdoor Rating", _fmt(m.get("overall_rating"), " / 5"), "overall_rating",
         "CEO Approval", _fmt(m.get("ceo_approval_pct"), "%"), "ceo_approval_pct"],
        ["Open Roles", _fmt(m.get("open_jobs_count")), None,
         "Recommend %", _fmt(m.get("recommend_pct"), "%"), None],
        ["Culture Score", _fmt(m.get("culture_rating"), " / 5"), "culture_rating",
         "Work-Life Score", _fmt(m.get("work_life_rating"), " / 5"), "work_life_rating"],
        ["Founding Year", _fmt(m.get("founding_year")), None,
         "Funding Stage", _fmt(m.get("funding_stage")), None],
        ["HQ", _fmt(m.get("hq_location")), None,
         "Review Count", _fmt(m.get("review_count")), None],
    ]

    kpi_rows = []
    kpi_colors = []
    for row_data in kpi_data:
        label1, val1, score1, label2, val2, score2 = row_data
        kpi_rows.append([
            Paragraph(label1, ST["metric_label"]),
            Paragraph(f"<b>{val1}</b>", ParagraphStyle("v", fontSize=11, textColor=_score_text_color(scores.get(score1)), fontName="Helvetica-Bold")),
            Spacer(0.1 * inch, 1),
            Paragraph(label2, ST["metric_label"]),
            Paragraph(f"<b>{val2}</b>", ParagraphStyle("v", fontSize=11, textColor=_score_text_color(scores.get(score2)), fontName="Helvetica-Bold")),
        ])
        kpi_colors.append([
            _score_color(scores.get(score1)),
            _score_color(scores.get(score1)),
            colors.white,
            _score_color(scores.get(score2)),
            _score_color(scores.get(score2)),
        ])

    col_w = (PAGE_W - 2 * MARGIN) / 5
    kpi_tbl = Table(kpi_rows, colWidths=[col_w * 1.2, col_w * 1.4, col_w * 0.2, col_w * 1.2, col_w * 1.0])
    kpi_style = [
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E5E7EB")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for row_idx, row_colors_list in enumerate(kpi_colors):
        for col_idx, bg in enumerate(row_colors_list):
            kpi_style.append(("BACKGROUND", (col_idx, row_idx), (col_idx, row_idx), bg))
    kpi_tbl.setStyle(TableStyle(kpi_style))
    elements.append(kpi_tbl)
    elements.append(Spacer(1, 0.15 * inch))

    # Employee pros/cons
    pros = ", ".join(m.get("top_pros") or []) or "N/A"
    cons = ", ".join(m.get("top_cons") or []) or "N/A"
    elements.append(Paragraph(f"<b>Top Employee Pros:</b> {pros}", ST["body_sm"]))
    elements.append(Paragraph(f"<b>Top Employee Cons:</b> {cons}", ST["body_sm"]))
    elements.append(Spacer(1, 0.1 * inch))

    # Recent news
    articles = m.get("top_articles") or []
    if articles:
        elements.append(Paragraph("Recent People & Culture News:", ST["sub_header"]))
        for a in articles[:3]:
            sentiment = a.get("sentiment", "neutral")
            color_map = {"positive": GREEN, "negative": RED, "neutral": GRAY_MED}
            tc = color_map.get(sentiment, GRAY_MED)
            elements.append(Paragraph(
                f"<font color='#{tc.hexval()[2:]}'>■</font> {a.get('title', '')} <i>— {a.get('source', '')} ({(a.get('published') or '')[:10]})</i>",
                ST["body_sm"],
            ))

    return elements


def page_comparative_analysis(dataset: dict, chart_paths: dict, ST: dict) -> list:
    elements = [
        Paragraph("Comparative Analysis", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
    ]
    elements.append(_safe_img(chart_paths.get("scorecard"), PAGE_W - 2 * MARGIN - 0.1 * inch, 3.5 * inch))
    elements.append(Spacer(1, 0.2 * inch))

    # Side-by-side: radar + news sentiment
    chart_row = Table(
        [[
            _safe_img(chart_paths.get("radar"), (PAGE_W - 2 * MARGIN) / 2 - 0.1 * inch),
            _safe_img(chart_paths.get("news"), (PAGE_W - 2 * MARGIN) / 2 - 0.1 * inch),
        ]],
        colWidths=[(PAGE_W - 2 * MARGIN) / 2, (PAGE_W - 2 * MARGIN) / 2],
    )
    elements.append(chart_row)
    return elements


def page_risk_assessment(dataset: dict, ST: dict) -> list:
    flags = dataset.get("target_flags", {})
    elements = [
        Paragraph("Risk Assessment", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
    ]

    SEVERITY_MAP = {
        "Culture": "High", "Leadership": "High", "Retention Risk": "High",
        "Org Health": "Medium", "Reputation": "Medium",
        "Culture Risk": "Medium", "Diversity": "Low",
    }

    risk_rows = [["Risk Area", "Severity", "Finding", "Recommendation"]]
    risk_style = [
        ("BACKGROUND", (0, 0), (-1, 0), PE_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E5E7EB")),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRAY_LIGHT]),
    ]

    all_flags = flags.get("red_flags", []) + flags.get("amber_flags", [])
    for i, f in enumerate(all_flags[:8]):
        sev = SEVERITY_MAP.get(f["category"], "Medium")
        sev_color = RED_BG if sev == "High" else (AMBER_BG if sev == "Medium" else GREEN_BG)
        sev_tc = RED if sev == "High" else (AMBER if sev == "Medium" else GREEN)
        recs = {
            "Culture": "Commission targeted employee sentiment pulse surveys; benchmark exit interview data pre-close.",
            "Leadership": "Conduct reference checks on CEO; assess succession planning depth.",
            "Org Health": "Request detailed headcount-by-function data; verify organic vs. acquisition-driven changes.",
            "Reputation": "Investigate specific news events; assess PR/comms capability.",
            "Retention Risk": "Request voluntary attrition data by level and function; review comp benchmarking.",
            "Culture Risk": "Deep-dive 1:1 interviews with mid-level managers; review engagement survey results.",
            "Diversity": "Request self-reported D&I data; review EEO-1 filing if available.",
        }.get(f["category"], "Perform targeted due diligence interviews.")

        risk_rows.append([
            Paragraph(f["category"], ParagraphStyle("rc", fontSize=8.5, fontName="Helvetica-Bold", textColor=GRAY_DARK)),
            Paragraph(f"<b>{sev}</b>", ParagraphStyle("rs", fontSize=8.5, textColor=sev_tc, fontName="Helvetica-Bold")),
            Paragraph(f["finding"], ParagraphStyle("rf", fontSize=8.5, textColor=GRAY_DARK, leading=11)),
            Paragraph(recs, ParagraphStyle("rr", fontSize=8, textColor=GRAY_MED, leading=11)),
        ])
        row_idx = i + 1
        risk_style.append(("BACKGROUND", (1, row_idx), (1, row_idx), sev_color))

    if len(risk_rows) == 1:
        risk_rows.append(["", "", "No significant risks identified from available open-source data.", ""])

    risk_tbl = Table(risk_rows, colWidths=[1.4 * inch, 0.9 * inch, 4.5 * inch, 2.9 * inch])
    risk_tbl.setStyle(TableStyle(risk_style))
    elements.append(risk_tbl)
    return elements


def page_recommendations(dataset: dict, ST: dict) -> list:
    target = dataset["target"].capitalize()
    elements = [
        Paragraph("PE Recommendations", ST["section_header"]),
        HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8),
        Paragraph(
            f"Based on the open-source People & Culture analysis of {target} and peer benchmarks, "
            "the following actions are recommended for the investment team:",
            ST["body"],
        ),
        Spacer(1, 0.12 * inch),
    ]

    phases = [
        ("Prior to Close", PE_BLUE, [
            "Request full headcount-by-level data and voluntary/involuntary attrition rates for last 3 years",
            "Conduct structured interviews with CHRO and 2–3 functional HR business partners",
            "Request most recent all-employee engagement survey results and action plan",
            "Review total rewards benchmarking study; assess equity dilution and compensation competitiveness",
            "Obtain EEO-1 data (if US entity) to validate diversity signals from public sources",
            "Validate Glassdoor scores against management interviews — high variance is a due diligence flag",
        ]),
        ("100-Day Plan Post-Close", colors.HexColor("#065F46"), [
            "Commission baseline culture and engagement diagnostic (eNPS survey)",
            "Identify top 20 key person risks; design retention programs with vesting schedules",
            "Conduct organizational design review — assess spans of control and management layers",
            "Review and harmonize compensation bands if acquisition targets multiple entities",
            "Establish People & Culture KPI dashboard: monthly headcount, attrition, eNPS, open req age",
        ]),
        ("Ongoing Monitoring (Post-Close)", GRAY_MED, [
            "Monitor Glassdoor/Indeed rating trajectory quarterly — a declining score predicts attrition",
            "Track job postings vs. headcount to assess net hiring velocity",
            "Watch for leadership departures in the 6–18 months post-acquisition (integration risk)",
            "Re-run this automated benchmarking report quarterly to track competitive position",
        ]),
    ]

    for phase_title, color, items in phases:
        elements.append(Paragraph(f"<b>{phase_title}</b>", ParagraphStyle("ph", fontSize=11, textColor=color, fontName="Helvetica-Bold", spaceBefore=10, spaceAfter=4)))
        for item in items:
            elements.append(Paragraph(f"&nbsp;&nbsp;&nbsp;• {item}", ST["body_sm"]))
        elements.append(Spacer(1, 0.05 * inch))

    return elements


def build_pdf(
    master_data_path: str,
    charts_dir: str,
    exec_summary_path: str,
    output_path: str,
) -> str:
    with open(master_data_path, encoding="utf-8") as f:
        dataset = json.load(f)

    # Load chart paths
    chart_index_path = Path(charts_dir) / "chart_index.json"
    if chart_index_path.exists():
        with open(chart_index_path) as f:
            chart_paths = json.load(f)
    else:
        chart_paths = {}

    target = dataset["target"]
    date_str = datetime.now().strftime("%Y-%m-%d")
    ST = _styles()

    # Build document
    doc = BaseDocTemplate(
        output_path,
        pagesize=landscape(letter),
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=0.5 * inch,
        bottomMargin=0.6 * inch,
    )
    doc.report_date = datetime.now().strftime("%B %d, %Y")

    # Cover page template (full blue) + main template
    cover_frame = Frame(0, 0, PAGE_W, PAGE_H, id="cover")
    cover_tmpl = PageTemplate(id="cover", frames=[cover_frame], onPage=_cover_canvas)

    main_frame = Frame(MARGIN, 0.5 * inch, PAGE_W - 2 * MARGIN, PAGE_H - 1.1 * inch, id="main")

    def header_footer(canvas, doc):
        if doc.page == 1:
            return
        canvas.saveState()
        canvas.setFillColor(PE_BLUE)
        canvas.rect(0, PAGE_H - 0.4 * inch, PAGE_W, 0.4 * inch, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(colors.white)
        canvas.drawString(MARGIN, PAGE_H - 0.27 * inch, "PE HUMAN CAPITAL DUE DILIGENCE")
        canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 0.27 * inch, f"CONFIDENTIAL — {doc.report_date}")
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRAY_MED)
        canvas.drawString(MARGIN, 0.22 * inch, "Confidential. For authorized recipient use only. Data sourced from publicly available information.")
        canvas.drawCentredString(PAGE_W / 2, 0.22 * inch, f"Page {doc.page}")
        canvas.restoreState()

    main_tmpl = PageTemplate(id="main", frames=[main_frame], onPage=header_footer)
    doc.addPageTemplates([cover_tmpl, main_tmpl])

    companies = dataset["companies"]
    story = []

    # Page 1: Cover
    story += [NextPageTemplate("cover")] + page_cover(dataset, ST)
    story.append(NextPageTemplate("main"))
    story.append(PageBreak())

    # Page 2: Executive Summary
    story += page_executive_summary(dataset, exec_summary_path, ST)
    story.append(PageBreak())

    # Page 3: Methodology
    story += page_methodology(ST)
    story.append(PageBreak())

    # Page 4: Target company deep-dive + headcount chart
    target_co = next((c for c in companies if c["company"] == target), companies[0])
    story += _company_profile_page(target_co, chart_paths, ST, is_target=True)
    story.append(Spacer(1, 0.1 * inch))
    story.append(_safe_img(chart_paths.get("headcount"), PAGE_W - 2 * MARGIN, 2.8 * inch))
    story.append(PageBreak())

    # Charts page
    story.append(Paragraph("Target Company — Cultural Benchmarks", ST["section_header"]))
    story.append(HRFlowable(width="100%", thickness=1, color=PE_BLUE, spaceAfter=8))
    chart_row = Table(
        [[
            _safe_img(chart_paths.get("radar"), (PAGE_W - 2 * MARGIN) / 2 - 0.1 * inch),
            _safe_img(chart_paths.get("hiring"), (PAGE_W - 2 * MARGIN) / 2 - 0.1 * inch),
        ]],
        colWidths=[(PAGE_W - 2 * MARGIN) / 2, (PAGE_W - 2 * MARGIN) / 2],
    )
    story.append(chart_row)
    story.append(PageBreak())

    # Competitor profiles
    for co in companies:
        if co["company"] == target:
            continue
        story += _company_profile_page(co, chart_paths, ST, is_target=False)
        story.append(PageBreak())

    # Comparative analysis
    story += page_comparative_analysis(dataset, chart_paths, ST)
    story.append(PageBreak())

    # Risk assessment
    story += page_risk_assessment(dataset, ST)
    story.append(PageBreak())

    # Recommendations
    story += page_recommendations(dataset, ST)

    doc.build(story)
    print(f"[pdf] Generated {output_path} ({Path(output_path).stat().st_size // 1024}KB)")
    return output_path


@click.command()
@click.option("--data", required=True, help="Path to master_dataset.json")
@click.option("--charts", required=True, help="Path to charts directory")
@click.option("--exec-summary", default=".tmp/executive_summary.txt", help="Path to executive_summary.txt")
@click.option("--output", required=True, help="Output PDF path")
def main(data: str, charts: str, exec_summary: str, output: str):
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    build_pdf(data, charts, exec_summary, output)


if __name__ == "__main__":
    main()
