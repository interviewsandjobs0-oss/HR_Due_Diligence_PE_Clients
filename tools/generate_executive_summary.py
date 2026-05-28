"""
Generate a PE-quality narrative executive summary using Claude API.
Reads master_dataset.json, sends structured data to Claude, writes executive_summary.txt.
Falls back to rule-based bullet list if API call fails.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()


def _format_metrics_for_prompt(target_company: dict, all_companies: list[dict]) -> str:
    """Format key metrics into a clean text block for the Claude prompt."""
    m = target_company["metrics"]
    scores = target_company["scores"]
    company = target_company["company"]

    lines = [
        f"TARGET COMPANY: {company.upper()}",
        "",
        "=== ORGANIZATIONAL HEALTH ===",
        f"Headcount: {m.get('headcount') or m.get('headcount_range') or 'N/A'}",
        f"YoY Headcount Growth: {m.get('yoy_growth_pct')}% (Score: {scores.get('yoy_growth_pct', 'N/A')})",
        f"Founding Year: {m.get('founding_year') or 'N/A'}",
        f"Funding Stage: {m.get('funding_stage') or 'N/A'}",
        f"HQ Location: {m.get('hq_location') or 'N/A'}",
        "",
        "=== CULTURE & ENGAGEMENT (Glassdoor) ===",
        f"Overall Rating: {m.get('overall_rating') or 'N/A'} / 5.0 (Score: {scores.get('overall_rating', 'N/A')})",
        f"Culture Score: {m.get('culture_rating') or 'N/A'} / 5.0",
        f"Work-Life Balance: {m.get('work_life_rating') or 'N/A'} / 5.0",
        f"Senior Leadership: {m.get('leadership_rating') or 'N/A'} / 5.0",
        f"Comp & Benefits: {m.get('comp_benefits_rating') or 'N/A'} / 5.0",
        f"Career Opportunities: {m.get('career_opps_rating') or 'N/A'} / 5.0",
        f"CEO Approval: {m.get('ceo_approval_pct') or 'N/A'}%",
        f"Would Recommend to Friend: {m.get('recommend_pct') or 'N/A'}%",
        f"Total Reviews: {m.get('review_count') or 'N/A'}",
        f"Top Employee Pros: {', '.join(m.get('top_pros', [])) or 'N/A'}",
        f"Top Employee Cons: {', '.join(m.get('top_cons', [])) or 'N/A'}",
        "",
        "=== TALENT & HIRING ===",
        f"Open Roles: {m.get('open_jobs_count') or 'N/A'}",
        f"Hiring Ratio (open/headcount): {m.get('hiring_ratio_pct') or 'N/A'}%",
        f"Hiring Intensity by Dept: {json.dumps(m.get('open_jobs_by_dept') or {})}",
        "",
        "=== LEADERSHIP ===",
        "C-Suite (sample): " + (', '.join([str(l.get('name','')) + ' (' + str(l.get('title','')) + ')' for l in (m.get('leadership') or [])[:5]]) or 'N/A'),
        f"Estimated Female Leadership %: {m.get('female_leadership_pct') or 'N/A'}% (name-inference, directional only)",
        "",
        "=== REPUTATION & NEWS (Last 90 Days) ===",
        f"News Articles Found: {m.get('news_article_count', 0)}",
        f"Negative News %: {m.get('negative_news_pct') or 'N/A'}%",
    ]

    # Add competitor comparison table
    lines.append("")
    lines.append("=== COMPETITOR BENCHMARKS ===")
    header_cols = ["Company", "Glassdoor", "CEO Appr%", "Headcount", "Growth%", "Open Jobs"]
    lines.append(" | ".join(f"{c:<18}" for c in header_cols))
    lines.append("-" * 90)
    for co in all_companies:
        cm = co["metrics"]
        row = [
            co["company"],
            str(cm.get("overall_rating") or "N/A"),
            str(cm.get("ceo_approval_pct") or "N/A"),
            str(cm.get("headcount") or cm.get("headcount_range") or "N/A"),
            str(cm.get("yoy_growth_pct") or "N/A"),
            str(cm.get("open_jobs_count") or "N/A"),
        ]
        lines.append(" | ".join(f"{v:<18}" for v in row))

    return "\n".join(lines)


def call_claude(metrics_text: str, target: str, flags: dict, api_key: str) -> str:
    import anthropic

    red_flags_text = "\n".join(
        f"- [{f['category']}] {f['finding']}" for f in flags.get("red_flags", [])
    )
    green_flags_text = "\n".join(
        f"- [{f['category']}] {f['finding']}" for f in flags.get("green_flags", [])
    )

    prompt = f"""You are a senior PE associate writing a People & Culture due diligence brief for an investment committee.

Below is quantitative data scraped from LinkedIn, Glassdoor, Indeed, news, and Crunchbase for the target company ({target.upper()}) and its 3 competitors.

{metrics_text}

IDENTIFIED FLAGS:
RED FLAGS (risks):
{red_flags_text or "None identified"}

GREEN FLAGS (strengths):
{green_flags_text or "None identified"}

Write a 3-paragraph executive summary suitable for an investment committee memorandum. Use professional PE language (not academic or overly cautious). Be direct and specific — cite actual numbers.

Paragraph 1: Overall people & culture health verdict. Is this company's HR posture an asset or liability to the acquisition thesis? Lead with the most important finding.

Paragraph 2: Key risks. What should the PE firm investigate further in due diligence? What could impair value post-acquisition?

Paragraph 3: Competitive position. How does the target compare to peers on talent, culture, and hiring velocity? Any competitive advantages or disadvantages?

IMPORTANT FORMATTING RULES:
- Do NOT use bullet points — write in flowing paragraphs only
- Do NOT include headers or section titles
- Keep each paragraph to 4-6 sentences
- Be specific: cite numbers, company names, metric comparisons
- End with a one-sentence summary verdict (e.g., "On balance, [company] presents a [strong/moderate/weak] people & culture profile for this transaction.")"""

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text.strip()


def fallback_summary(target_metrics: dict, flags: dict, target: str) -> str:
    """Rule-based fallback if Claude API is unavailable."""
    m = target_metrics
    red = flags.get("red_flags", [])
    green = flags.get("green_flags", [])

    lines = [
        f"EXECUTIVE SUMMARY — {target.upper()} People & Culture Due Diligence",
        f"Data collected: {datetime.now().strftime('%B %d, %Y')}",
        "",
        f"Overall Glassdoor Rating: {m.get('overall_rating') or 'N/A'} / 5.0",
        f"CEO Approval: {m.get('ceo_approval_pct') or 'N/A'}%",
        f"Headcount: {m.get('headcount') or m.get('headcount_range') or 'N/A'}",
        f"YoY Growth: {m.get('yoy_growth_pct') or 'N/A'}%",
        "",
        "KEY RISKS:",
    ]
    for f in red:
        lines.append(f"  • [{f['category']}] {f['finding']}")
    if not red:
        lines.append("  • No critical risks identified from available data")

    lines.append("")
    lines.append("KEY STRENGTHS:")
    for f in green:
        lines.append(f"  • [{f['category']}] {f['finding']}")
    if not green:
        lines.append("  • Limited data available for strength assessment")

    return "\n".join(lines)


@click.command()
@click.option("--data", required=True, help="Path to master_dataset.json")
@click.option("--output-dir", default=".tmp", show_default=True)
def main(data: str, output_dir: str):
    api_key = os.getenv("ANTHROPIC_API_KEY")

    with open(data, encoding="utf-8") as f:
        dataset = json.load(f)

    target = dataset["target"]
    companies = dataset["companies"]
    target_record = next((c for c in companies if c["company"] == target), companies[0])
    flags = dataset.get("target_flags", {})

    metrics_text = _format_metrics_for_prompt(target_record, companies)

    if api_key:
        print("[exec_summary] Calling Claude API for narrative summary...")
        try:
            summary_text = call_claude(metrics_text, target, flags, api_key)
            used_ai = True
        except Exception as e:
            print(f"[exec_summary] Claude API error ({e}) — using rule-based fallback")
            summary_text = fallback_summary(target_record["metrics"], flags, target)
            used_ai = False
    else:
        print("[exec_summary] No ANTHROPIC_API_KEY — using rule-based fallback")
        summary_text = fallback_summary(target_record["metrics"], flags, target)
        used_ai = False

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / "executive_summary.txt"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(summary_text)

    meta_path = Path(output_dir) / "executive_summary_meta.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.now(timezone.utc).isoformat(), "used_ai": used_ai}, f)

    print(f"[exec_summary] Wrote {out_path} (AI={used_ai})")


if __name__ == "__main__":
    main()
