"""
Scrape LinkedIn public company pages for People & Culture data.
Strategy: Selenium + selenium-stealth (free). Falls back gracefully on block/CAPTCHA.
Output: .tmp/linkedin_{company}.json per company.
"""
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()

EXECUTIVE_TITLES = {
    "ceo", "chief executive", "president", "coo", "chief operating",
    "cto", "chief technology", "cpo", "chief product", "cfo", "chief financial",
    "chro", "chief human resources", "chief people", "cmo", "chief marketing",
    "cso", "chief strategy", "general counsel", "evp", "svp",
}

DEPT_KEYWORDS = {
    "Engineering": ["engineer", "developer", "architect", "devops", "sre", "data scientist", "ml", "ai"],
    "Sales": ["sales", "account executive", "business development", "revenue"],
    "Marketing": ["marketing", "brand", "content", "seo", "growth", "demand"],
    "Operations": ["operations", "ops", "supply chain", "logistics", "program manager"],
    "Product": ["product manager", "product owner", "ux", "design", "researcher"],
    "Finance": ["finance", "accounting", "financial", "controller", "treasury"],
    "HR/People": ["hr", "human resources", "recruiter", "people", "talent acquisition"],
    "Legal": ["legal", "counsel", "compliance", "attorney"],
    "Customer Success": ["customer success", "support", "customer experience", "cx"],
}


def _random_sleep(lo=5, hi=12):
    time.sleep(random.uniform(lo, hi))


def _init_driver(cookie: str | None):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from selenium_stealth import stealth
    from webdriver_manager.chrome import ChromeDriverManager

    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument(f"--window-size={random.randint(1200,1920)},{random.randint(800,1080)}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)

    stealth(
        driver,
        languages=["en-US", "en"],
        vendor="Google Inc.",
        platform="Win32",
        webgl_vendor="Intel Inc.",
        renderer="Intel Iris OpenGL Engine",
        fix_hairline=True,
    )

    if cookie:
        driver.get("https://www.linkedin.com")
        _random_sleep(2, 4)
        driver.add_cookie({"name": "li_at", "value": cookie, "domain": ".linkedin.com"})

    return driver


def _extract_headcount(text: str) -> tuple[int | None, str | None]:
    """Parse '5,001-10,000 employees' → (7500, '5001-10000')."""
    m = re.search(r"([\d,]+)\s*[-–]\s*([\d,]+)\s*employees?", text, re.I)
    if m:
        lo = int(m.group(1).replace(",", ""))
        hi = int(m.group(2).replace(",", ""))
        return (lo + hi) // 2, f"{lo}-{hi}"
    m2 = re.search(r"([\d,]+)\+\s*employees?", text, re.I)
    if m2:
        val = int(m2.group(1).replace(",", ""))
        return val, f"{val}+"
    return None, None


def _classify_dept(title: str) -> str:
    t = title.lower()
    for dept, keywords in DEPT_KEYWORDS.items():
        if any(k in t for k in keywords):
            return dept
    return "Other"


def _is_executive(title: str) -> bool:
    t = title.lower()
    return any(k in t for k in EXECUTIVE_TITLES)


def scrape_company(driver, slug: str, cookie: str | None) -> dict:
    from selenium.webdriver.common.by import By

    data = {
        "headcount": None,
        "headcount_range": None,
        "yoy_growth_pct": None,
        "open_jobs_count": None,
        "open_jobs_by_dept": {},
        "leadership": [],
        "top_skills_in_demand": [],
        "estimated_leadership_gender": None,
        "followers": None,
        "specialties": [],
        "description_snippet": None,
    }

    try:
        url = f"https://www.linkedin.com/company/{slug}/about/"
        driver.get(url)
        _random_sleep(6, 10)
        html = driver.page_source

        if "authwall" in html.lower() or "join linkedin" in html.lower():
            return data, "authwall"

        headcount_match = _extract_headcount(html)
        data["headcount"], data["headcount_range"] = headcount_match

        followers_m = re.search(r"([\d,]+)\s*followers?", html, re.I)
        if followers_m:
            data["followers"] = int(followers_m.group(1).replace(",", ""))

        spec_m = re.findall(r'"specialties"\s*:\s*"([^"]+)"', html)
        if spec_m:
            data["specialties"] = [s.strip() for s in spec_m[0].split(",")][:8]

    except Exception as e:
        return data, f"about_page_error: {e}"

    # Job postings page
    try:
        jobs_url = f"https://www.linkedin.com/jobs/search/?f_C={slug}&position=1&pageNum=0"
        driver.get(jobs_url)
        _random_sleep(5, 9)
        html = driver.page_source

        count_m = re.search(r"([\d,]+)\s*results?", html, re.I)
        if count_m:
            data["open_jobs_count"] = int(count_m.group(1).replace(",", ""))

        job_titles = re.findall(r'class="base-search-card__title"[^>]*>([^<]+)<', html)
        if not job_titles:
            job_titles = re.findall(r'"jobTitle"\s*:\s*"([^"]+)"', html)

        dept_counts: dict[str, int] = {}
        skills: list[str] = []
        for title in job_titles:
            dept = _classify_dept(title)
            dept_counts[dept] = dept_counts.get(dept, 0) + 1
        data["open_jobs_by_dept"] = dept_counts

    except Exception:
        pass

    # People page for leadership (requires login cookie)
    if cookie:
        try:
            people_url = f"https://www.linkedin.com/company/{slug}/people/"
            driver.get(people_url)
            _random_sleep(6, 11)
            html = driver.page_source

            names = re.findall(r'"firstName":"([^"]+)","lastName":"([^"]+)"', html)
            titles = re.findall(r'"title":"([^"]+)"', html)

            executives = []
            for i, t in enumerate(titles):
                if _is_executive(t):
                    name = f"{names[i][0]} {names[i][1]}" if i < len(names) else "Unknown"
                    executives.append({"name": name, "title": t, "tenure_start_year": None})

            data["leadership"] = executives[:12]

        except Exception:
            pass

    return data, "success"


def estimate_gender(leadership: list[dict]) -> dict | None:
    """Estimate leadership gender using first names. Clearly labelled as estimated."""
    try:
        import gender_guesser.detector as gender

        d = gender.Detector()
        counts = {"male": 0, "female": 0, "unknown": 0}
        for person in leadership:
            first_name = person.get("name", "").split()[0] if person.get("name") else ""
            if not first_name:
                counts["unknown"] += 1
                continue
            result = d.get_gender(first_name)
            if result in ("male", "mostly_male"):
                counts["male"] += 1
            elif result in ("female", "mostly_female"):
                counts["female"] += 1
            else:
                counts["unknown"] += 1

        total = sum(counts.values())
        if total == 0:
            return None
        return {
            "female_pct": round(counts["female"] / total * 100, 1),
            "male_pct": round(counts["male"] / total * 100, 1),
            "unknown_pct": round(counts["unknown"] / total * 100, 1),
            "note": "Estimated via first-name inference — treat as directional only",
        }
    except Exception:
        return None


def scrape_all(companies: list[str], output_dir: str, cookie: str | None):
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    driver = None
    try:
        driver = _init_driver(cookie)

        for company in companies:
            print(f"[linkedin] Scraping {company}...")
            data, status = scrape_company(driver, company, cookie)

            if data.get("leadership"):
                data["estimated_leadership_gender"] = estimate_gender(data["leadership"])

            result = {
                "company": company,
                "source": "linkedin",
                "status": status if status == "success" else "partial",
                "collected_at": datetime.now(timezone.utc).isoformat(),
                "data": data,
                "errors": [] if status == "success" else [status],
                "manual_required_fields": (
                    ["headcount", "leadership", "open_jobs_count"]
                    if "authwall" in status
                    else []
                ),
            }

            out_path = Path(output_dir) / f"linkedin_{company}.json"
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
            print(f"[linkedin] Wrote {out_path} (status={result['status']})")

            if company != companies[-1]:
                _random_sleep(8, 15)

    finally:
        if driver:
            driver.quit()


@click.command()
@click.option("--companies", required=True, help="Comma-separated LinkedIn company slugs")
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    cookie = os.getenv("LINKEDIN_SESSION_COOKIE")
    if not cookie:
        print("[linkedin] WARNING: No LINKEDIN_SESSION_COOKIE set — leadership/headcount data will be limited.")
    scrape_all(company_list, output_dir, cookie)


if __name__ == "__main__":
    main()
