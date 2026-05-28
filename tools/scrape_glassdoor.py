"""
Scrape Glassdoor company data using __NEXT_DATA__ JSON extraction.
No JS rendering needed — Glassdoor embeds pre-rendered data in a <script> tag.
Output: .tmp/glassdoor_{company}.json per company.
"""
import json
import os
import random
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import click
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from fake_useragent import UserAgent

load_dotenv()

REVIEW_NEGATIVE_WORDS = {
    "management", "work-life", "balance", "burnout", "layoffs", "toxic",
    "micromanage", "overwork", "underpay", "politics", "bureaucracy",
    "slow", "disorganized", "unclear", "chaos", "high turnover", "pressure",
}
REVIEW_POSITIVE_WORDS = {
    "culture", "benefits", "salary", "team", "flexibility", "remote",
    "growth", "learning", "smart", "innovative", "supportive", "transparent",
    "diverse", "inclusive", "mission", "equity", "leadership", "collaborative",
}


def _session() -> requests.Session:
    ua = UserAgent()
    s = requests.Session()
    s.headers.update({
        "User-Agent": ua.random,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": "https://www.google.com/",
    })
    return s


def _extract_next_data(html: str) -> dict:
    """Extract __NEXT_DATA__ JSON blob embedded in Glassdoor page."""
    m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}


def find_glassdoor_id(company_name: str, session: requests.Session) -> tuple[str | None, str | None]:
    """Auto-discover Glassdoor company ID and slug from search."""
    try:
        url = f"https://www.glassdoor.com/Search/results.htm?keyword={requests.utils.quote(company_name)}"
        r = session.get(url, timeout=15)
        time.sleep(random.uniform(3, 6))

        # Try __NEXT_DATA__ first
        nd = _extract_next_data(r.text)
        try:
            results = nd["props"]["pageProps"]["searchResults"]["employers"]["results"]
            if results:
                first = results[0]
                return str(first.get("id")), first.get("shortName") or first.get("name")
        except (KeyError, TypeError):
            pass

        # Fallback: regex on URL patterns like /Overview/Working-at-Stripe-EI_IE671474
        m = re.search(r"EI_IE(\d+)", r.text)
        slug_m = re.search(r"/Overview/Working-at-([^-\s]+)-EI_IE", r.text)
        if m:
            return m.group(1), slug_m.group(1) if slug_m else company_name
    except Exception as e:
        print(f"[glassdoor] Could not find ID for {company_name}: {e}")
    return None, None


def scrape_overview(company_name: str, glassdoor_id: str, session: requests.Session) -> dict:
    data = {
        "overall_rating": None,
        "culture_rating": None,
        "work_life_rating": None,
        "leadership_rating": None,
        "comp_benefits_rating": None,
        "career_opps_rating": None,
        "ceo_approval_pct": None,
        "recommend_pct": None,
        "review_count": None,
        "ceo_name": None,
    }

    try:
        url = f"https://www.glassdoor.com/Overview/Working-at-{company_name}-EI_IE{glassdoor_id}.htm"
        r = session.get(url, timeout=20)
        time.sleep(random.uniform(4, 8))

        nd = _extract_next_data(r.text)

        # Navigate the nested structure — Glassdoor's schema varies but these paths are stable
        try:
            employer = (
                nd.get("props", {})
                .get("pageProps", {})
                .get("employerReviews", {})
                .get("employer", {})
            )
            if not employer:
                employer = (
                    nd.get("props", {})
                    .get("pageProps", {})
                    .get("overview", {})
                    .get("employer", {})
                )

            data["overall_rating"] = employer.get("ratings", {}).get("overallRating")
            data["review_count"] = employer.get("numberOfRatings")
            data["ceo_name"] = (
                employer.get("ceo", {}).get("name")
                if employer.get("ceo")
                else None
            )

            ratings = employer.get("ratings", {})
            data["culture_rating"] = ratings.get("cultureAndValues")
            data["work_life_rating"] = ratings.get("workLife") or ratings.get("workLifeBalance")
            data["leadership_rating"] = ratings.get("seniorManagement") or ratings.get("managementRating")
            data["comp_benefits_rating"] = ratings.get("compensationAndBenefits")
            data["career_opps_rating"] = ratings.get("careerOpportunities")
            data["ceo_approval_pct"] = (
                ratings.get("ceoRating", 0) * 100
                if isinstance(ratings.get("ceoRating"), float)
                else ratings.get("ceoApproval")
            )
            data["recommend_pct"] = (
                ratings.get("recommendToFriend", 0) * 100
                if isinstance(ratings.get("recommendToFriend"), float)
                else ratings.get("recommendToFriendRating")
            )
        except (KeyError, AttributeError):
            pass

        # Fallback: parse HTML directly for overall rating if __NEXT_DATA__ missing
        if data["overall_rating"] is None:
            soup = BeautifulSoup(r.text, "lxml")
            rating_el = soup.find(attrs={"data-test": "rating-info"}) or soup.find(
                class_=re.compile(r"rating|ratingNum", re.I)
            )
            if rating_el:
                m = re.search(r"(\d\.\d)", rating_el.get_text())
                if m:
                    data["overall_rating"] = float(m.group(1))

    except Exception as e:
        return data, f"overview_error: {e}"

    return data, "success"


def scrape_review_themes(
    company_name: str, glassdoor_id: str, session: requests.Session, n_pages: int = 2
) -> dict:
    """Scrape first n pages of reviews, extract top pros/cons keywords."""
    all_pros: list[str] = []
    all_cons: list[str] = []

    for page in range(1, n_pages + 1):
        try:
            url = (
                f"https://www.glassdoor.com/Reviews/{company_name}-Reviews-E{glassdoor_id}_P{page}.htm"
                f"?sort.sortType=RD&sort.ascending=false"
            )
            r = session.get(url, timeout=20)
            time.sleep(random.uniform(5, 9))

            nd = _extract_next_data(r.text)
            try:
                reviews = (
                    nd.get("props", {})
                    .get("pageProps", {})
                    .get("reviewsList", {})
                    .get("reviews", [])
                )
                for rev in reviews:
                    if rev.get("pros"):
                        all_pros.append(rev["pros"].lower())
                    if rev.get("cons"):
                        all_cons.append(rev["cons"].lower())
            except (KeyError, AttributeError):
                soup = BeautifulSoup(r.text, "lxml")
                pros_els = soup.find_all(attrs={"data-test": "pros"})
                cons_els = soup.find_all(attrs={"data-test": "cons"})
                all_pros += [el.get_text(" ").lower() for el in pros_els]
                all_cons += [el.get_text(" ").lower() for el in cons_els]

        except Exception:
            continue

    def top_keywords(texts: list[str], vocab: set[str], n: int = 8) -> list[str]:
        tokens = " ".join(texts).split()
        counts = Counter(t for t in tokens if t in vocab)
        return [w for w, _ in counts.most_common(n)]

    return {
        "top_pros_themes": top_keywords(all_pros, REVIEW_POSITIVE_WORDS),
        "top_cons_themes": top_keywords(all_cons, REVIEW_NEGATIVE_WORDS),
        "review_pages_scraped": n_pages,
    }


def scrape_company(company_name: str, glassdoor_id: str | None, output_dir: str):
    session = _session()

    if not glassdoor_id:
        print(f"[glassdoor] Looking up Glassdoor ID for '{company_name}'...")
        glassdoor_id, slug = find_glassdoor_id(company_name, session)
        if not glassdoor_id:
            result = {
                "company": company_name,
                "source": "glassdoor",
                "status": "failed",
                "collected_at": datetime.now(timezone.utc).isoformat(),
                "data": None,
                "errors": ["Could not find Glassdoor ID"],
                "manual_required_fields": ["glassdoor_id"],
            }
            _write(result, company_name, output_dir)
            return
        print(f"[glassdoor] Found ID: {glassdoor_id}")

    overview, status = scrape_overview(company_name, glassdoor_id, session)
    themes = {}
    if status == "success" or overview.get("overall_rating"):
        themes = scrape_review_themes(company_name, glassdoor_id, session)

    merged = {**overview, **themes, "glassdoor_id": glassdoor_id}
    result = {
        "company": company_name,
        "source": "glassdoor",
        "status": "success" if overview.get("overall_rating") else "partial",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "data": merged,
        "errors": [] if status == "success" else [status],
        "manual_required_fields": (
            [k for k, v in overview.items() if v is None] if status != "success" else []
        ),
    }
    _write(result, company_name, output_dir)


def _write(result: dict, company_name: str, output_dir: str):
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"glassdoor_{company_name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"[glassdoor] Wrote {out_path} (status={result['status']})")


@click.command()
@click.option("--companies", required=True, help="Comma-separated company name slugs")
@click.option(
    "--glassdoor-ids",
    default="",
    help="Comma-separated Glassdoor numeric IDs (same order as --companies). Leave blank to auto-discover.",
)
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, glassdoor_ids: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    id_list = [i.strip() for i in glassdoor_ids.split(",") if i.strip()]

    for idx, company in enumerate(company_list):
        gd_id = id_list[idx] if idx < len(id_list) else None
        scrape_company(company, gd_id, output_dir)


if __name__ == "__main__":
    main()
