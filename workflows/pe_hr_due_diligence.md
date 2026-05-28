# PE Human Capital Due Diligence — Master Workflow

## Objective
Scrape open-source People & Culture data for a target company and 3 competitors, generate a PE-quality PDF deck with charts and a Claude-written executive summary, upload to Google Drive, and email to the configured recipient.

## Audience
Private equity investment teams evaluating HR health during acquisition due diligence.

## Required Inputs (Claude prompts interactively)
- `TARGET_COMPANY`: LinkedIn/Glassdoor slug of the acquisition target (e.g., `stripe`)
- `COMPETITOR_1`, `COMPETITOR_2`, `COMPETITOR_3`: Slugs of 3 peer companies
- `GLASSDOOR_IDS`: Optional — Glassdoor numeric IDs for each (auto-discovered if omitted)
- `RECIPIENT_EMAIL`: Where to send the final PDF (set via `RECIPIENT_EMAIL` in `.env`)

## Environment Setup (one-time)
```bash
# 1. Create virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # Mac/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy and fill .env
copy .env.example .env
# Edit .env: add ANTHROPIC_API_KEY and LINKEDIN_SESSION_COOKIE

# 4. Get LinkedIn session cookie (required for leadership data)
#    Open Chrome → linkedin.com → DevTools → Application → Cookies → li_at → copy value
#    Paste into .env as LINKEDIN_SESSION_COOKIE=<value>
```

## Getting LinkedIn Session Cookie (Step-by-step)
1. Log in to LinkedIn in Chrome
2. Press F12 → Application tab → Cookies → https://www.linkedin.com
3. Find the cookie named `li_at` → copy its Value
4. Paste into `.env`: `LINKEDIN_SESSION_COOKIE=<paste here>`
5. This cookie expires when you log out — refresh it periodically

## Execution Steps

### Step 0: Interactive Setup (Claude prompts)
Claude will ask:
- Target company slug (e.g., `stripe`)
- 3 competitor slugs
- Whether Glassdoor IDs are known (auto-discovery works for most companies)
- Confirm recipient email

### Step 1: LinkedIn Data Collection
```bash
python tools/scrape_linkedin.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Writes: `.tmp/linkedin_{company}.json` for each company
- Expected time: 5–20 min with Selenium (anti-bot delays), ~30 sec with Proxycurl
- If blocked: partial data written with `status: partial` — pipeline continues

### Step 2: Glassdoor Data Collection
```bash
python tools/scrape_glassdoor.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Uses `__NEXT_DATA__` JSON extraction — no Selenium needed
- Writes: `.tmp/glassdoor_{company}.json`
- Auto-discovers Glassdoor IDs if not supplied
- Expected time: 3–10 min (rate limit sleeps)

### Step 3: Indeed Data Collection
```bash
python tools/scrape_indeed.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Uses curl-cffi browser TLS impersonation
- Writes: `.tmp/indeed_{company}.json`
- Expected time: 2–5 min

### Step 4: News Collection
```bash
python tools/scrape_news.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Google News RSS (always free) + NewsAPI if key present
- Writes: `.tmp/news_{company}.json`
- Expected time: 1–3 min

### Step 5: Careers Page Scraping
```bash
python tools/scrape_careers.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Detects Greenhouse/Lever ATS and uses their public APIs
- Writes: `.tmp/careers_{company}.json`
- Expected time: 2–5 min

### Step 6: Crunchbase Data
```bash
python tools/scrape_crunchbase.py --companies "TARGET,COMP1,COMP2,COMP3" --output-dir .tmp
```
- Writes: `.tmp/crunchbase_{company}.json`
- Expected time: 2–5 min

### Step 7: Data Aggregation & Scoring
```bash
python tools/aggregate_data.py --companies "TARGET,COMP1,COMP2,COMP3" --target TARGET --output-dir .tmp
```
- Merges all source JSONs → `.tmp/master_dataset.json`
- Computes benchmark scores, peer ranks, and red/green flags

### Step 8: Executive Summary (Claude API)
```bash
python tools/generate_executive_summary.py --data .tmp/master_dataset.json --output-dir .tmp
```
- Calls Claude Sonnet API to write 3-paragraph PE narrative
- Falls back to rule-based summary if no API key
- Writes: `.tmp/executive_summary.txt`

### Step 9: Chart Generation
```bash
python tools/generate_charts.py --data .tmp/master_dataset.json --output-dir .tmp/charts
```
- Generates 7 charts: headcount, radar, hiring, heatmap, tenure, sentiment, scorecard
- Writes: `.tmp/charts/*.png` + `.tmp/charts/chart_index.json`

### Step 10: PDF Generation
```bash
python tools/generate_pdf.py \
  --data .tmp/master_dataset.json \
  --charts .tmp/charts \
  --exec-summary .tmp/executive_summary.txt \
  --output ".tmp/pe_hr_diligence_TARGET_YYYY-MM-DD.pdf"
```
- Writes full PE-ready PDF (~5–12MB)
- 10-page deck: cover, exec summary, methodology, company profiles, comparative analysis, risk register, recommendations

### Step 11: Google Drive Upload (Claude runs MCP)
Claude calls `mcp__claude_ai_Google_Drive__create_file` with:
```json
{
  "name": "PE_HR_Due_Diligence_TARGET_DATE.pdf",
  "mimeType": "application/pdf",
  "content": "<base64_encoded_pdf>"
}
```
Then extracts the shareable link from the response.

### Step 12: Email Delivery (Claude runs MCP)
```bash
python tools/send_report.py \
  --pdf ".tmp/pe_hr_diligence_TARGET_DATE.pdf" \
  --recipient "$RECIPIENT_EMAIL" \
  --target TARGET \
  --data .tmp/master_dataset.json \
  --drive-link "<drive_link_from_step_11>"
```
Claude reads the JSON output and calls `mcp__claude_ai_Gmail__*` to send.

## Failure Handling

| Failure | Behavior |
|---|---|
| LinkedIn blocked/CAPTCHA | Writes partial JSON with `status: partial`. Pipeline continues with N/A for blocked fields. |
| Glassdoor ID not found | Tool tries auto-discovery from search page. If still fails, writes null Glassdoor data. |
| Any scraper throws exception | Error logged to JSON `errors` array. `aggregate_data.py` handles nulls gracefully. |
| Chart generation fails | `safe_plot()` writes a "Chart unavailable" placeholder PNG. PDF still builds. |
| Claude API unavailable | `generate_executive_summary.py` falls back to rule-based bullet list. |
| PDF > 20MB | Reduce chart DPI: re-run `generate_pdf.py` with env `PDF_LOW_RES=1`. |
| Gmail MCP fails | PDF saved to `.tmp/` — attach manually or re-run send step. |

## Data Freshness Notes
- All data is collected at runtime — freshness is guaranteed
- LinkedIn headcount numbers may lag 1–3 months (LinkedIn updates periodically)
- Glassdoor ratings are current to the day of collection
- News articles are from the last 90 days

## Key Metrics & Scoring Rubric

| Metric | Red (High Risk) | Yellow (Monitor) | Green (Strength) |
|---|---|---|---|
| Glassdoor Overall | < 3.5 | 3.5–4.0 | > 4.0 |
| CEO Approval % | < 50% | 50–75% | > 75% |
| YoY Headcount Growth | < 0% | 0–15% | > 15% |
| Open Roles / Headcount | < 1% | 1–5% | > 5% |
| Culture Sub-Score | < 3.3 | 3.3–3.9 | > 3.9 |
| Negative News % | > 30% | 15–30% | < 15% |
| Female Leadership % (est.) | < 20% | 20–35% | > 35% |

## PDF Deck Structure (10 pages)

1. **Cover** — Target company, date, peer list, confidentiality notice
2. **Executive Summary** — Claude-generated narrative + red/green flag callout boxes
3. **Methodology** — Data sources, caveats, collection date
4. **Target Deep-Dive** — KPI table, pros/cons, news, headcount chart
5. **Target Charts** — Culture radar + hiring velocity side by side
6. **Competitor 1 Profile** — Same KPI layout
7. **Competitor 2 Profile**
8. **Competitor 3 Profile**
9. **Comparative Analysis** — Full scorecard heatmap + side-by-side radar/sentiment
10. **Risk Assessment** — Structured risk register with severity ratings
11. **PE Recommendations** — Prior to close / 100-day plan / ongoing monitoring

## Self-Improvement Log
_Add learnings here when you encounter rate limits, new data patterns, or better extraction methods._

- [2026-05-15] Initial version. Glassdoor `__NEXT_DATA__` extraction avoids JS rendering.
- [2026-05-15] LinkedIn requires session cookie for headcount beyond ranges. Warn user at startup.
- [2026-05-15] Google News RSS is reliable fallback for news when NewsAPI quota is exhausted.
- [2026-05-15] Crunchbase frequently changes Next.js data structure — check `entity.cards` paths first.
