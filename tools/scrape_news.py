"""
Collect recent news (last 90 days) about each company's people, culture, layoffs, leadership.
Primary: Google News RSS (no API key needed).
Secondary: NewsAPI.org free tier if NEWSAPI_KEY is set (100 req/day).
Output: .tmp/news_{company}.json per company.
"""
import json
import os
import random
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

import click
import feedparser
import requests
from dotenv import load_dotenv

load_dotenv()

HR_KEYWORDS = [
    "layoff", "culture", "CEO", "employees", "award", "hiring", "fired",
    "workforce", "leadership", "talent", "glassdoor", "best place to work",
    "diversity", "inclusion", "strike", "union", "attrition", "retention",
]

NEGATIVE_SIGNALS = {
    "layoff", "fired", "lawsuit", "toxic", "scandal", "strike", "burnout",
    "exodus", "departure", "resign", "cuts", "discrimination", "harassment",
}
POSITIVE_SIGNALS = {
    "award", "best place", "culture", "diversity", "innovative", "expansion",
    "promotion", "recognition", "growth", "launch", "record", "milestone",
}


def classify_sentiment(headline: str) -> str:
    h = headline.lower()
    if any(w in h for w in NEGATIVE_SIGNALS):
        return "negative"
    if any(w in h for w in POSITIVE_SIGNALS):
        return "positive"
    return "neutral"


def fetch_google_news_rss(company_name: str, days_back: int = 90) -> list[dict]:
    """Fetch from Google News RSS — free, no key required."""
    query = f'"{company_name}" ({" OR ".join(HR_KEYWORDS[:8])})'
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"

    try:
        feed = feedparser.parse(url)
        cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)

        articles = []
        for entry in feed.entries[:30]:
            try:
                pub = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                if pub < cutoff:
                    continue
                headline = re.sub(r"\s*-\s*[^-]+$", "", entry.title).strip()
                articles.append({
                    "title": headline,
                    "url": entry.link,
                    "published": pub.isoformat(),
                    "source": entry.get("source", {}).get("title", "Google News"),
                    "sentiment": classify_sentiment(headline),
                })
            except Exception:
                continue

        return articles
    except Exception as e:
        print(f"[news] Google RSS failed for {company_name}: {e}")
        return []


def fetch_newsapi(company_name: str, api_key: str, days_back: int = 90) -> list[dict]:
    """Fetch from NewsAPI.org (free tier: 100 req/day, limited to last 30 days on free)."""
    from_date = (datetime.now(timezone.utc) - timedelta(days=min(days_back, 30))).strftime("%Y-%m-%d")
    query = f'"{company_name}" AND ({" OR ".join(HR_KEYWORDS[:6])})'

    try:
        r = requests.get(
            "https://newsapi.org/v2/everything",
            params={
                "q": query,
                "from": from_date,
                "sortBy": "publishedAt",
                "language": "en",
                "pageSize": 20,
                "apiKey": api_key,
            },
            timeout=15,
        )
        time.sleep(random.uniform(1, 2))

        if r.status_code != 200:
            return []

        data = r.json()
        articles = []
        for a in data.get("articles", []):
            headline = a.get("title", "")
            articles.append({
                "title": headline,
                "url": a.get("url"),
                "published": a.get("publishedAt"),
                "source": a.get("source", {}).get("name", "NewsAPI"),
                "sentiment": classify_sentiment(headline),
            })
        return articles
    except Exception as e:
        print(f"[news] NewsAPI failed for {company_name}: {e}")
        return []


def deduplicate(articles: list[dict]) -> list[dict]:
    seen: set[str] = set()
    unique = []
    for a in articles:
        key = a["title"][:60].lower().strip()
        if key not in seen:
            seen.add(key)
            unique.append(a)
    return unique


def summarize(articles: list[dict]) -> dict:
    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    for a in articles:
        sentiment_counts[a["sentiment"]] = sentiment_counts.get(a["sentiment"], 0) + 1

    total = len(articles)
    return {
        "article_count": total,
        "sentiment_breakdown": {
            k: {"count": v, "pct": round(v / total * 100, 1) if total else 0}
            for k, v in sentiment_counts.items()
        },
        "top_articles": sorted(articles, key=lambda x: x["published"], reverse=True)[:5],
    }


def scrape_company(company_name: str, output_dir: str):
    print(f"[news] Fetching news for {company_name}...")
    newsapi_key = os.getenv("NEWSAPI_KEY")

    articles = fetch_google_news_rss(company_name)
    time.sleep(random.uniform(2, 4))

    if newsapi_key:
        api_articles = fetch_newsapi(company_name, newsapi_key)
        articles = deduplicate(articles + api_articles)
    else:
        articles = deduplicate(articles)

    summary = summarize(articles)

    result = {
        "company": company_name,
        "source": "news",
        "status": "success" if articles else "partial",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "data": summary,
        "errors": [] if articles else ["No articles found"],
        "manual_required_fields": [],
    }

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out_path = Path(output_dir) / f"news_{company_name}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(f"[news] Wrote {out_path} ({summary['article_count']} articles, status={result['status']})")


@click.command()
@click.option("--companies", required=True, help="Comma-separated company names")
@click.option("--output-dir", default=".tmp", show_default=True)
@click.option("--days-back", default=90, show_default=True, help="How many days of news to fetch")
def main(companies: str, output_dir: str, days_back: int):
    for company in [c.strip() for c in companies.split(",") if c.strip()]:
        scrape_company(company, output_dir)
        time.sleep(random.uniform(2, 4))


if __name__ == "__main__":
    main()
