"""
Scrape Indeed company pages for review scores and job posting counts.
Uses curl-cffi for browser TLS impersonation to bypass Cloudflare.
Falls back to requests + BeautifulSoup if curl-cffi unavailable.
Output: .tmp/indeed_{company}.json per company.
"""
import json
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import click
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

DEPT_KEYWORDS = {
    "Engineering": ["engineer", "developer", "architect", "software", "devops", "data"],
    "Sales": ["sales", "account executive", "business development"],
    "Marketing": ["marketing", "brand", "content", "growth"],
    "Operations": ["operations", "ops", "program manager", "project manager"],
    "Product": ["product", "ux", "design", "researcher"],
    "Finance": ["finance", "accounting", "financial", "analyst"],
    "HR/People": ["hr", "recruiter", "people", "talent"],
    "Legal": ["legal", "counsel", "compliance"],
    "Customer Success": ["customer success", "support"],
}


def _classify_dept(title: str) -> str:
    t = title.lower()
    for dept, keywords in DEPT_KEYWORDS.items():
        if any(k in t for k in keywords):
            return dept
    return "Other"


def _get(url: str, timeout: int = 20) -> tuple[str, int]:
    """Attempt curl-cffi first, fall back to requests."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        from curl_cffi import requests as curl_requests
        r = curl_requests.get(url, headers=headers, timeout=timeout, impersonate="chrome120")
        return r.text, r.status_code
    except ImportError:
        pass
    except Exception:
        pass

    import requests
    r = requests.get(url, headers=headers, timeout=timeout)
    return r.text, r.status_code


def scrape_reviews(company_slug: str) -> dict:
    data = {
        "indeed_rating": None,
        "indeed_review_count": None,
        "indeed_ceo_approval": None,
        "indeed_recommend_pct": None,
    }

    url = f"https://www.indeed.com/cmp/{company_slug}/reviews"
    try:
        html, status_code = _get(url)
        time.sleep(random.uniform(3, 6))

        if status_code != 200:
            return data, f"http_{status_code}"

        soup = BeautifulSoup(html, "lxml")

        # Overall rating
        rating_el = (
            soup.find(attrs={"data-testid": "pdp-rating-number"})
            or soup.find(class_=re.compile(r"cmpRating|ratingNumber", re.I))
        )
        if rating_el:
            m = re.search(r"(\d\.\d)", rating_el.get_text())
            if m:
                data["indeed_rating"] = float(m.group(1))

        # Review count
        count_el = soup.find(string=re.compile(r"\d+\s*(reviews?|ratings?)", re.I))
        if count_el:
            m = re.search(r"([\d,]+)", count_el)
            if m:
                data["indeed_review_count"] = int(m.group(1).replace(",", ""))

        # Check JSON-LD for structured data
        scripts = soup.find_all("script", type="application/ld+json")
        for script in scripts:
            try:
                ld = json.loads(script.string or "")
                if isinstance(ld, dict) and "aggregateRating" in ld:
                    data["indeed_rating"] = float(ld["aggregateRating"].get("ratingValue", 0)) or data["indeed_rating"]
                    data["indeed_review_count"] = int(ld["aggregateRating"].get("reviewCount", 0)) or data["indeed_review_count"]
            except Exception:
                continue

    except Exception as e:
        return data, f"reviews_error: {e}"

    return data, "success"


def scrape_jobs(company_name: str) -> dict:
    data = {
        "indeed_open_jobs": None,
        "indeed_jobs_by_dept": {},
    }

    try:
        url = f"https://www.indeed.com/jobs?q={requests_quote(company_name)}&l="
        html, status_code = _get(url)
        time.sleep(random.uniform(2, 5))

        if status_code != 200:
            return data, f"http_{status_code}"

        # Job count
        m = re.search(r"([\d,]+)\s*jobs?", html, re.I)
        if m:
            data["indeed_open_jobs"] = int(m.group(1).replace(",", ""))

        # Job titles → departments
        soup = BeautifulSoup(html, "lxml")
        titles = []
        for el in soup.find_all(class_=re.compile(r"jobTitle|job-title|title", re.I)):
            t = el.get_text(strip=True)
            if t and len(t) < 100:
                titles.append(t)

        dept_counts: dict[str, int] = {}
        for title in titles:
            dept = _classify_dept(title)
            dept_counts[dept] = dept_counts.get(dept, 0) + 1
        data["indeed_jobs_by_dept"] = dept_counts

    except Exception as e:
        return data, f"jobs_error: {e}"

    return data, "success"


def requests_quote(s: str) -> str:
    try:
        from urllib.parse import quote_plus
        return quote_plus(s)
    except Exception:
        return s.replace(" ", "+")


def scrape_company(company_name: str, company_slug: str, output_dir: str):
    reviews_data, rev_status = scrape_reviews(company_slug)
    jobs_data, jobs_status = scrape_jobs(company_name)

    merged = {**reviews_data, **jobs_data}
    errors = []
    if rev_status != "success":
        errors.append(rev_status)
    if jobs_status != "success":
        errors.append(jobs_status)

    result = {
        "company": company_name,
        "source": "indeed",
        "status": "success" if not errors else ("partial" if merged.get("indeed_rating") or merged.get("indeed_open_jobs") else "failed"),
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "data": merged,
        "errors": errors,
        "manual_required_fields": [],
    }

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"indeed_{company_name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"[indeed] Wrote {out_path} (status={result['status']})")


@click.command()
@click.option("--companies", required=True, help="Comma-separated company name slugs (used for Indeed URLs)")
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    for company in company_list:
        print(f"[indeed] Scraping {company}...")
        scrape_company(company, company, output_dir)
        time.sleep(random.uniform(3, 6))


if __name__ == "__main__":
    main()
