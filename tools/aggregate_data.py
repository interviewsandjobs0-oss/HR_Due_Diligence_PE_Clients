"""
Aggregate all per-source JSON files into a master dataset.
Computes benchmarks, scoring, and rule-based red/green flags.
Output: .tmp/master_dataset.json
"""
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()

SOURCES = ["linkedin", "glassdoor", "indeed", "news", "careers", "crunchbase"]

# Scoring rubric — returns "red", "yellow", or "green"
def score_metric(metric: str, value) -> str | None:
    if value is None:
        return None
    thresholds = {
        "overall_rating":       (3.5, 4.0),
        "culture_rating":       (3.3, 3.9),
        "leadership_rating":    (3.3, 3.9),
        "work_life_rating":     (3.3, 3.9),
        "comp_benefits_rating": (3.3, 3.9),
        "career_opps_rating":   (3.3, 3.9),
        "ceo_approval_pct":     (50, 75),
        "yoy_growth_pct":       (0, 15),
        "hiring_ratio_pct":     (1, 5),
        "negative_news_pct":    None,  # inverted
        "female_leadership_pct": (20, 35),
    }
    if metric == "negative_news_pct":
        if value > 30:
            return "red"
        elif value > 15:
            return "yellow"
        else:
            return "green"

    t = thresholds.get(metric)
    if t is None:
        return None
    lo, hi = t
    if value < lo:
        return "red"
    elif value < hi:
        return "yellow"
    else:
        return "green"


def load_company_data(company: str, tmp_dir: str) -> dict:
    """Load all source JSON files for a company and merge."""
    merged: dict = {"company": company}
    for source in SOURCES:
        path = Path(tmp_dir) / f"{source}_{company}.json"
        if path.exists():
            try:
                with open(path, encoding="utf-8") as f:
                    content = json.load(f)
                merged[source] = content.get("data") or {}
                merged[f"{source}_status"] = content.get("status", "unknown")
            except Exception:
                merged[source] = {}
                merged[f"{source}_status"] = "parse_error"
        else:
            merged[source] = {}
            merged[f"{source}_status"] = "not_collected"
    return merged


def extract_key_metrics(company_data: dict) -> dict:
    """Flatten to a single dict of key metrics used for scoring and charts."""
    li = company_data.get("linkedin") or {}
    gd = company_data.get("glassdoor") or {}
    ind = company_data.get("indeed") or {}
    news = company_data.get("news") or {}
    careers = company_data.get("careers") or {}
    cb = company_data.get("crunchbase") or {}

    headcount = li.get("headcount") or cb.get("employee_estimate")
    open_jobs = (
        li.get("open_jobs_count")
        or careers.get("total_open_roles")
        or ind.get("indeed_open_jobs")
    )
    hiring_ratio = (
        round(open_jobs / headcount * 100, 1)
        if (open_jobs and headcount and headcount > 0)
        else None
    )

    neg_sentiment = news.get("sentiment_breakdown", {}).get("negative", {})
    neg_pct = neg_sentiment.get("pct") if neg_sentiment else None

    gender = li.get("estimated_leadership_gender") or {}
    female_pct = gender.get("female_pct")

    # Merge job dept counts from multiple sources
    jobs_by_dept: dict[str, int] = {}
    for src in [li.get("open_jobs_by_dept", {}), careers.get("roles_by_dept", {}), ind.get("indeed_jobs_by_dept", {})]:
        for dept, cnt in src.items():
            jobs_by_dept[dept] = jobs_by_dept.get(dept, 0) + cnt

    return {
        # Org health
        "headcount": headcount,
        "headcount_range": li.get("headcount_range") or cb.get("employee_range"),
        "yoy_growth_pct": li.get("yoy_growth_pct"),
        "followers": li.get("followers"),
        # Hiring
        "open_jobs_count": open_jobs,
        "hiring_ratio_pct": hiring_ratio,
        "open_jobs_by_dept": jobs_by_dept,
        # Culture
        "overall_rating": gd.get("overall_rating"),
        "culture_rating": gd.get("culture_rating"),
        "work_life_rating": gd.get("work_life_rating"),
        "leadership_rating": gd.get("leadership_rating"),
        "comp_benefits_rating": gd.get("comp_benefits_rating"),
        "career_opps_rating": gd.get("career_opps_rating"),
        "ceo_approval_pct": gd.get("ceo_approval_pct"),
        "recommend_pct": gd.get("recommend_pct"),
        "review_count": gd.get("review_count") or ind.get("indeed_review_count"),
        "ceo_name": gd.get("ceo_name"),
        "top_pros": gd.get("top_pros_themes", []),
        "top_cons": gd.get("top_cons_themes", []),
        # News
        "news_article_count": news.get("article_count", 0),
        "negative_news_pct": neg_pct,
        "top_articles": news.get("top_articles", []),
        # Leadership
        "leadership": li.get("leadership", []),
        "female_leadership_pct": female_pct,
        # Company profile
        "founding_year": cb.get("founding_year"),
        "funding_stage": cb.get("funding_stage"),
        "total_funding_usd": cb.get("total_funding_usd"),
        "hq_location": cb.get("hq_location"),
        "specialties": li.get("specialties", []),
        # Indeed
        "indeed_rating": ind.get("indeed_rating"),
        "indeed_review_count": ind.get("indeed_review_count"),
    }


def compute_scores(metrics: dict) -> dict:
    """Compute red/yellow/green scores for each scoreable metric."""
    scoreable = [
        "overall_rating", "culture_rating", "leadership_rating",
        "work_life_rating", "comp_benefits_rating", "career_opps_rating",
        "ceo_approval_pct", "yoy_growth_pct", "hiring_ratio_pct",
        "negative_news_pct", "female_leadership_pct",
    ]
    return {m: score_metric(m, metrics.get(m)) for m in scoreable}


def generate_flags(target_metrics: dict, target_scores: dict, all_companies: list[dict]) -> dict:
    """Generate red/green/amber PE-relevant flags with evidence."""
    red_flags = []
    green_flags = []
    amber_flags = []

    def _fmt(val, suffix=""):
        return f"{val}{suffix}" if val is not None else "N/A"

    m = target_metrics

    # Culture flags
    if target_scores.get("overall_rating") == "red":
        red_flags.append({
            "category": "Culture",
            "finding": f"Glassdoor rating {_fmt(m.get('overall_rating'))} is below 3.5 — high attrition risk",
            "metric": "overall_rating",
            "value": m.get("overall_rating"),
        })
    elif target_scores.get("overall_rating") == "green":
        green_flags.append({
            "category": "Culture",
            "finding": f"Glassdoor rating {_fmt(m.get('overall_rating'))} exceeds 4.0 — strong employee sentiment",
            "metric": "overall_rating",
            "value": m.get("overall_rating"),
        })

    # Leadership flags
    if target_scores.get("ceo_approval_pct") == "red":
        red_flags.append({
            "category": "Leadership",
            "finding": f"CEO approval at {_fmt(m.get('ceo_approval_pct'), '%')} — leadership credibility risk",
            "metric": "ceo_approval_pct",
            "value": m.get("ceo_approval_pct"),
        })

    # Headcount flags
    if m.get("yoy_growth_pct") is not None and m["yoy_growth_pct"] < 0:
        red_flags.append({
            "category": "Org Health",
            "finding": f"Headcount declined {abs(m['yoy_growth_pct']):.1f}% YoY — potential contraction or layoffs",
            "metric": "yoy_growth_pct",
            "value": m.get("yoy_growth_pct"),
        })
    elif m.get("yoy_growth_pct") is not None and m["yoy_growth_pct"] > 20:
        green_flags.append({
            "category": "Org Health",
            "finding": f"Headcount grew {m['yoy_growth_pct']:.1f}% YoY — strong hiring velocity",
            "metric": "yoy_growth_pct",
            "value": m.get("yoy_growth_pct"),
        })

    # News flags
    if target_scores.get("negative_news_pct") == "red":
        red_flags.append({
            "category": "Reputation",
            "finding": f"{_fmt(m.get('negative_news_pct'), '%')} of recent news is negative — reputational risk",
            "metric": "negative_news_pct",
            "value": m.get("negative_news_pct"),
        })

    # Work-life balance flag
    if target_scores.get("work_life_rating") == "red":
        red_flags.append({
            "category": "Retention Risk",
            "finding": f"Work-life balance score {_fmt(m.get('work_life_rating'))} signals burnout and attrition risk",
            "metric": "work_life_rating",
            "value": m.get("work_life_rating"),
        })

    # Cons review themes
    if m.get("top_cons") and any(w in m["top_cons"] for w in ["management", "burnout", "toxic"]):
        amber_flags.append({
            "category": "Culture Risk",
            "finding": f"Top cons in employee reviews include: {', '.join(m['top_cons'][:4])}",
            "metric": "top_cons",
            "value": m.get("top_cons"),
        })

    # Diversity flag
    if m.get("female_leadership_pct") is not None and m["female_leadership_pct"] < 20:
        amber_flags.append({
            "category": "Diversity",
            "finding": f"Estimated {m['female_leadership_pct']:.0f}% women in leadership — below benchmark (note: estimated via name inference)",
            "metric": "female_leadership_pct",
            "value": m.get("female_leadership_pct"),
        })

    return {
        "red_flags": red_flags,
        "green_flags": green_flags,
        "amber_flags": amber_flags,
    }


def compute_peer_ranks(all_metrics: list[dict], metric_key: str) -> list[int | None]:
    """Rank 1=best among peers for a given metric."""
    values = [m.get(metric_key) for m in all_metrics]
    non_null = [(i, v) for i, v in enumerate(values) if v is not None]
    if not non_null:
        return [None] * len(values)

    # Higher is better for most metrics; lower is better for negative_news_pct
    reverse = metric_key != "negative_news_pct"
    sorted_indices = sorted(non_null, key=lambda x: x[1], reverse=reverse)
    ranks = [None] * len(values)
    for rank, (idx, _) in enumerate(sorted_indices, 1):
        ranks[idx] = rank
    return ranks


def build_master_dataset(
    companies: list[str], target: str, tmp_dir: str, output_dir: str
) -> dict:
    all_companies_raw = [load_company_data(c, tmp_dir) for c in companies]
    all_metrics = [extract_key_metrics(c) for c in all_companies_raw]

    # Compute scores for all companies
    all_scores = [compute_scores(m) for m in all_metrics]

    # Compute peer ranks for key metrics
    rank_metrics = [
        "overall_rating", "yoy_growth_pct", "hiring_ratio_pct",
        "ceo_approval_pct", "culture_rating",
    ]
    peer_ranks: dict[str, list] = {
        mk: compute_peer_ranks(all_metrics, mk) for mk in rank_metrics
    }

    target_idx = companies.index(target) if target in companies else 0
    target_flags = generate_flags(
        all_metrics[target_idx], all_scores[target_idx], all_metrics
    )

    company_records = []
    for i, company in enumerate(companies):
        company_records.append({
            "company": company,
            "is_target": company == target,
            "raw_data": all_companies_raw[i],
            "metrics": all_metrics[i],
            "scores": all_scores[i],
            "peer_ranks": {mk: peer_ranks[mk][i] for mk in rank_metrics},
        })

    dataset = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target": target,
        "companies": company_records,
        "target_flags": target_flags,
        "metadata": {
            "companies_analyzed": companies,
            "data_sources": SOURCES,
            "scoring_rubric": "Glassdoor<3.5=Red, 3.5-4.0=Yellow, >4.0=Green; Growth<0%=Red etc.",
        },
    }

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / "master_dataset.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(dataset, f, indent=2)
    print(f"[aggregate] Wrote {out_path}")
    return dataset


@click.command()
@click.option("--companies", required=True, help="Comma-separated company slugs (target first)")
@click.option("--target", required=True, help="Which company is the acquisition target")
@click.option("--tmp-dir", default=".tmp", show_default=True)
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, target: str, tmp_dir: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    build_master_dataset(company_list, target, tmp_dir, output_dir)


if __name__ == "__main__":
    main()
