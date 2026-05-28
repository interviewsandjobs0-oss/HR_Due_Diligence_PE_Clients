"""
Scrape company careers pages for open role counts and department distribution.
Detects common ATS platforms (Greenhouse, Lever, Workday) for structured parsing.
Output: .tmp/careers_{company}.json per company.
"""
import json
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import click
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

# Well-known careers URLs — extend as needed at runtime
CAREERS_URLS: dict[str, str] = {
    "stripe": "https://stripe.com/jobs/search",
    "square": "https://careers.squareup.com/us/en/jobs",
    "brex": "https://www.brex.com/careers",
    "ramp": "https://ramp.com/careers",
    "salesforce": "https://salesforce.com/company/careers/",
    "hubspot": "https://www.hubspot.com/careers/jobs",
    "zendesk": "https://www.zendesk.com/jobs/",
    "twilio": "https://www.twilio.com/en-us/company/jobs",
    "shopify": "https://www.shopify.com/careers",
    "airbnb": "https://careers.airbnb.com",
    "uber": "https://www.uber.com/us/en/careers/list/",
    "lyft": "https://www.lyft.com/careers",
    "doordash": "https://careers.doordash.com",
    "coinbase": "https://www.coinbase.com/careers/positions",
    "robinhood": "https://careers.robinhood.com",
    "plaid": "https://plaid.com/careers/",
}

DEPT_KEYWORDS = {
    "Engineering": ["engineer", "developer", "architect", "devops", "sre", "data scientist", "machine learning", "software"],
    "Sales": ["sales", "account executive", "business development", "revenue", "partnerships"],
    "Marketing": ["marketing", "brand", "content", "seo", "growth hacker", "demand gen"],
    "Operations": ["operations", "ops", "supply chain", "logistics", "program manager", "project manager"],
    "Product": ["product manager", "product owner", "ux", "design", "user research", "designer"],
    "Finance": ["finance", "accounting", "financial analyst", "controller", "treasury"],
    "HR/People": ["hr", "human resources", "recruiter", "people ops", "talent acquisition"],
    "Legal": ["legal", "counsel", "compliance", "attorney", "paralegal"],
    "Customer Success": ["customer success", "customer support", "support specialist", "cx"],
    "Data/Analytics": ["data analyst", "analytics", "business intelligence", "data engineer"],
}

ATS_APIS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
}


def _classify_dept(title: str) -> str:
    t = title.lower()
    for dept, keywords in DEPT_KEYWORDS.items():
        if any(k in t for k in keywords):
            return dept
    return "Other"


def _get(url: str) -> tuple[str, int]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    r = requests.get(url, headers=headers, timeout=20)
    return r.text, r.status_code


def detect_ats(url: str, html: str) -> str | None:
    if "greenhouse.io" in url or "boards.greenhouse.io" in url:
        return "greenhouse"
    if "lever.co" in url:
        return "lever"
    if "workday.com" in url:
        return "workday"
    if "smartrecruiters.com" in url:
        return "smartrecruiters"
    if "ashbyhq.com" in url or "jobs.ashbyhq.com" in url:
        return "ashby"
    # Detect from embedded links in HTML
    if "greenhouse.io" in html:
        return "greenhouse"
    if "lever.co" in html:
        return "lever"
    return None


def scrape_greenhouse_api(company_slug: str) -> list[dict]:
    try:
        url = ATS_APIS["greenhouse"].format(slug=company_slug)
        html, status = _get(url)
        if status == 200:
            data = json.loads(html)
            return [{"title": j["title"], "department": j.get("departments", [{}])[0].get("name", "")} for j in data.get("jobs", [])]
    except Exception:
        pass
    return []


def scrape_lever_api(company_slug: str) -> list[dict]:
    try:
        url = ATS_APIS["lever"].format(slug=company_slug)
        html, status = _get(url)
        if status == 200:
            data = json.loads(html)
            return [{"title": j["text"], "department": j.get("categories", {}).get("department", "")} for j in data]
    except Exception:
        pass
    return []


def scrape_generic(url: str, html: str) -> list[dict]:
    """Generic fallback: extract job titles from anchor text and structured data."""
    soup = BeautifulSoup(html, "lxml")
    titles = []

    # Try JSON-LD first
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            ld = json.loads(script.string or "")
            items = ld if isinstance(ld, list) else [ld]
            for item in items:
                if item.get("@type") == "JobPosting":
                    titles.append({"title": item.get("title", ""), "department": ""})
        except Exception:
            continue

    # Look for job listing links
    if not titles:
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            text = a.get_text(strip=True)
            if (
                any(k in href.lower() for k in ["/job", "/career", "/position", "/opening"])
                and text and len(text) < 120 and len(text) > 5
            ):
                titles.append({"title": text, "department": ""})

    return titles[:200]


def scrape_company(company_name: str, careers_url: str | None, output_dir: str):
    print(f"[careers] Scraping {company_name}...")
    jobs: list[dict] = []
    ats_type = None

    if not careers_url:
        # Try to infer from known dict
        careers_url = CAREERS_URLS.get(company_name.lower().replace(" ", ""))

    if not careers_url:
        # Generic fallback: {company}.com/careers
        careers_url = f"https://{company_name.lower().replace(' ', '')}.com/careers"

    html, status_code = ("", 0)
    try:
        html, status_code = _get(careers_url)
        time.sleep(random.uniform(2, 4))
        ats_type = detect_ats(careers_url, html)
    except Exception as e:
        pass

    # Try ATS APIs for richer structured data
    if ats_type == "greenhouse":
        slug_m = re.search(r"greenhouse\.io/([^/?#]+)", careers_url + html)
        if slug_m:
            jobs = scrape_greenhouse_api(slug_m.group(1))
    elif ats_type == "lever":
        slug_m = re.search(r"lever\.co/([^/?#]+)", careers_url + html)
        if slug_m:
            jobs = scrape_lever_api(slug_m.group(1))

    if not jobs and html:
        jobs = scrape_generic(careers_url, html)

    # Classify into departments
    dept_counts: dict[str, int] = {}
    for job in jobs:
        dept = job.get("department") or _classify_dept(job.get("title", ""))
        dept_counts[dept] = dept_counts.get(dept, 0) + 1

    result = {
        "company": company_name,
        "source": "careers_page",
        "status": "success" if jobs else "partial",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "data": {
            "total_open_roles": len(jobs),
            "roles_by_dept": dept_counts,
            "ats_detected": ats_type,
            "careers_url": careers_url,
        },
        "errors": [] if jobs else [f"No jobs found at {careers_url}"],
        "manual_required_fields": [] if jobs else ["open_roles"],
    }

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"careers_{company_name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"[careers] Wrote {out_path} ({len(jobs)} roles, status={result['status']})")


@click.command()
@click.option("--companies", required=True, help="Comma-separated company name slugs")
@click.option("--careers-urls", default="", help="Comma-separated careers URLs (same order). Blank = auto-detect.")
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, careers_urls: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    url_list = [u.strip() for u in careers_urls.split(",") if u.strip()]
    for idx, company in enumerate(company_list):
        url = url_list[idx] if idx < len(url_list) else None
        scrape_company(company, url, output_dir)
        time.sleep(random.uniform(2, 4))


if __name__ == "__main__":
    main()
