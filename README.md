# HR Due Diligence (PE Clients)

Automates the full private equity human capital due diligence pipeline — from raw company slugs to a presentation-ready PDF deck — using Claude as the orchestrating agent and 12 deterministic Python tools.

---

## Architecture

The project uses the **WAT framework** (Workflows, Agent, Tools) — AI handles reasoning and orchestration while deterministic Python scripts handle execution. This keeps each layer independently testable and failures isolated.

```
Input: target company + 3 peer slugs
           │
    ┌──────┴─────────────────────────────────────────────┐
    │              Data Collection (6 scrapers)           │
    ├────────────────────────────────────────────────────┤
    │  LinkedIn  Glassdoor  Indeed  News  Crunchbase  ATS │
    └──────┬─────────────────────────────────────────────┘
           │
    aggregate_data.py  ──▶  master_dataset.json
     scoring · red/amber/green flags · peer ranks
           │
    ┌──────┴──────────────────────────┐
    │  generate_executive_summary.py  │  ◀─ Claude Sonnet API
    │  generate_charts.py             │  ◀─ Matplotlib (7 charts)
    │  generate_pdf.py                │  ◀─ ReportLab (10-page deck)
    └──────┬──────────────────────────┘
           │
    send_report.py
    ├── Google Drive MCP  (upload PDF, get shareable link)
    └── Gmail MCP         (send email with attachment)
```

**Data sources and what each scraper extracts:**

| Source | Data |
|---|---|
| LinkedIn | Headcount, leadership team, open job count, specialties |
| Glassdoor | Overall/sub-ratings, CEO approval %, review themes |
| Indeed | Ratings and review volume |
| Google News + NewsAPI | Sentiment score, negative news % |
| Greenhouse / Lever ATS | Open roles broken down by department |
| Crunchbase | Funding stage, founding year, HQ location |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Orchestration | Claude Sonnet 4.6 (via Anthropic API) |
| Scraping — LinkedIn | Selenium + selenium-stealth (headless Chrome) |
| Scraping — Glassdoor | curl-cffi (TLS fingerprint impersonation) |
| Scraping — Indeed | curl-cffi |
| Scraping — News | Google News RSS + NewsAPI |
| Scraping — Careers | requests + BeautifulSoup4 |
| Scraping — Crunchbase | requests + BeautifulSoup4 |
| Scoring & aggregation | Pure Python (custom rubric) |
| Charts | Matplotlib |
| PDF generation | ReportLab Platypus |
| Delivery | Google Drive MCP + Gmail MCP |
| CLI | Click |
| Config | python-dotenv |

---

## How to Run

**1. One-time setup**

```bash
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # Mac/Linux

pip install -r requirements.txt

cp .env.example .env           # then fill in your keys
```

Required `.env` values:
```
ANTHROPIC_API_KEY=       # from console.anthropic.com
LINKEDIN_SESSION_COOKIE= # li_at cookie from Chrome DevTools → linkedin.com
RECIPIENT_EMAIL=         # where to send the final PDF
```

**2. Run via Claude Code (recommended)**

Open this project in Claude Code and say:
> "Run the PE HR due diligence workflow for [company] vs [peer1], [peer2], [peer3]"

Claude reads `workflows/pe_hr_due_diligence.md` and orchestrates all 12 steps automatically.

**3. Run manually step by step**

```bash
python tools/scrape_linkedin.py --company tesco
python tools/scrape_glassdoor.py --company tesco --glassdoor-id 4529
python tools/scrape_indeed.py --company tesco
python tools/scrape_news.py --company tesco
python tools/scrape_careers.py --company tesco
python tools/scrape_crunchbase.py --company tesco

python tools/aggregate_data.py --target tesco --peers aldi lidl sainsburys

python tools/generate_executive_summary.py
python tools/generate_charts.py
python tools/generate_pdf.py --target tesco

python tools/send_report.py \
  --pdf .tmp/pe_hr_diligence_tesco_2026-05-28.pdf \
  --recipient "$RECIPIENT_EMAIL" \
  --target tesco \
  --data .tmp/master_dataset.json
```

**Output:** A 10-page PDF deck saved to `.tmp/` and emailed to the configured recipient, containing:
- Cover page · Executive summary (Claude-written) · Company scorecards
- 7 charts: headcount comparison, culture radar, hiring trends, risk heatmap, tenure, sentiment, scoring overview
- Red/amber/green risk register · PE investment recommendations

---

## Key Design Decisions

**WAT framework over end-to-end AI**
Each of the 12 pipeline steps is a deterministic Python script. Claude only makes decisions (which tool to call, how to handle errors); it never tries to scrape or compute directly. This matters because if each AI step is 90% reliable, a 12-step all-AI pipeline succeeds only ~28% of the time. With deterministic tools, reliability compounds upward instead of downward.

**One scraper per source**
Each data source has a dedicated script with its own anti-bot strategy. LinkedIn uses headless Chrome + stealth, Glassdoor uses TLS fingerprint impersonation, news uses RSS. Isolating them means a Cloudflare block on one source doesn't cascade to the rest.

**Claude for the executive summary only**
Claude Sonnet is called exactly once — to write a 3-paragraph PE narrative from the aggregated JSON. All scoring, ranking, and flagging is rule-based Python. This makes the scoring auditable and reproducible regardless of model changes.

**MCP for delivery, SMTP as fallback**
Google Drive and Gmail are accessed through Claude's MCP servers, keeping credentials out of the application code entirely. `send_email_smtp.py` exists as a standalone fallback for environments where MCP is unavailable.

**`.tmp/` as the processing boundary**
All intermediate data (scraped JSON, charts, PDF) lives in `.tmp/` which is gitignored. The only permanent output is what gets uploaded to Google Drive and emailed — everything local is regenerable.
