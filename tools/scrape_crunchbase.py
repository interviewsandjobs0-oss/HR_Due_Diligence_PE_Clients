"""
Scrape Crunchbase public company pages for funding stage, founding year, employee range.
Uses __NEXT_DATA__ JSON extraction — no paid API needed.
Output: .tmp/crunchbase_{company}.json per company.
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
from dotenv import load_dotenv
from fake_useragent import UserAgent

load_dotenv()

EMPLOYEE_RANGE_MAP = {
    "1-10": 5,
    "11-50": 30,
    "51-100": 75,
    "101-250": 175,
    "251-500": 375,
    "501-1000": 750,
    "1001-5000": 3000,
    "5001-10000": 7500,
    "10001+": 12000,
}


def _session() -> requests.Session:
    ua = UserAgent()
    s = requests.Session()
    s.headers.update({
        "User-Agent": ua.random,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return s


def _extract_next_data(html: str) -> dict:
    m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # Also try window.__NEXT_DATA__
    m2 = re.search(r'window\.__NEXT_DATA__\s*=\s*(\{.*?\});', html, re.DOTALL)
    if m2:
        try:
            return json.loads(m2.group(1))
        except json.JSONDecodeError:
            pass
    return {}


def scrape_crunchbase(company_slug: str, session: requests.Session) -> tuple[dict, str]:
    data = {
        "funding_stage": None,
        "total_funding_usd": None,
        "founding_year": None,
        "employee_range": None,
        "employee_estimate": None,
        "hq_location": None,
        "description": None,
        "website": None,
        "linkedin_url": None,
    }

    url = f"https://www.crunchbase.com/organization/{company_slug}"
    try:
        r = session.get(url, timeout=20)
        time.sleep(random.uniform(4, 7))

        if r.status_code == 404:
            return data, "not_found"
        if r.status_code != 200:
            return data, f"http_{r.status_code}"

        nd = _extract_next_data(r.text)

        # Navigate Crunchbase's Next.js data structure
        try:
            props = nd.get("props", {}).get("pageProps", {})
            entity = props.get("entity", {}) or props.get("organization", {})

            # Try cards structure
            cards = entity.get("cards", {})
            overview = cards.get("overview_fields2") or cards.get("overview_fields") or {}
            funding = cards.get("funding_rounds_summary") or {}

            data["funding_stage"] = (
                overview.get("funding_stage", {}).get("value")
                or overview.get("last_funding_type")
            )
            data["founding_year"] = (
                overview.get("founded_on", {}).get("value", "")[:4]
                or overview.get("founded_on")
            )
            data["employee_range"] = (
                overview.get("num_employees_enum", {}).get("value")
                or overview.get("employee_count_range")
            )
            data["hq_location"] = overview.get("location_identifiers", [{}])[0].get("value") if overview.get("location_identifiers") else None
            data["description"] = (entity.get("short_description") or "")[:300]
            data["website"] = overview.get("website", {}).get("value")

            total_raised = funding.get("funding_total", {})
            if isinstance(total_raised, dict):
                data["total_funding_usd"] = total_raised.get("value_usd")
            elif isinstance(total_raised, (int, float)):
                data["total_funding_usd"] = total_raised

        except (KeyError, AttributeError, IndexError):
            pass

        # Fallback: regex on raw HTML
        if not data["funding_stage"]:
            m = re.search(r'"fundingStage"\s*:\s*"([^"]+)"', r.text)
            if m:
                data["funding_stage"] = m.group(1)

        if not data["founding_year"]:
            m = re.search(r'"founded"\s*:\s*"?(\d{4})"?', r.text, re.I)
            if m:
                data["founding_year"] = m.group(1)

        if not data["employee_range"]:
            m = re.search(r'"numEmployeesEnum"\s*:\s*"([^"]+)"', r.text)
            if m:
                data["employee_range"] = m.group(1)

        # Map range to midpoint estimate
        if data["employee_range"]:
            for k, v in EMPLOYEE_RANGE_MAP.items():
                if k in data["employee_range"]:
                    data["employee_estimate"] = v
                    break

    except Exception as e:
        return data, f"error: {e}"

    status = "success" if any(v is not None for v in data.values()) else "failed"
    return data, status


def scrape_company(company_name: str, company_slug: str, output_dir: str):
    print(f"[crunchbase] Scraping {company_name}...")
    session = _session()
    data, status = scrape_crunchbase(company_slug, session)

    result = {
        "company": company_name,
        "source": "crunchbase",
        "status": status,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "data": data,
        "errors": [] if status == "success" else [status],
        "manual_required_fields": [k for k, v in data.items() if v is None],
    }

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"crunchbase_{company_name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"[crunchbase] Wrote {out_path} (status={result['status']})")


@click.command()
@click.option("--companies", required=True, help="Comma-separated company name slugs")
@click.option(
    "--crunchbase-slugs",
    default="",
    help="Comma-separated Crunchbase slugs if different from company names",
)
@click.option("--output-dir", default=".tmp", show_default=True)
def main(companies: str, crunchbase_slugs: str, output_dir: str):
    company_list = [c.strip() for c in companies.split(",") if c.strip()]
    slug_list = [s.strip() for s in crunchbase_slugs.split(",") if s.strip()]
    for idx, company in enumerate(company_list):
        slug = slug_list[idx] if idx < len(slug_list) else company
        scrape_company(company, slug, output_dir)
        time.sleep(random.uniform(3, 6))


if __name__ == "__main__":
    main()
