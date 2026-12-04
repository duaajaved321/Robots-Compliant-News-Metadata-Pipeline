# TECHi.com Polite Article Metadata Reader & Sitemap Auditor

### Live Demo: https://robots-compliant-news-metadata-pipeline.streamlit.app/

Clean, modular Python 3.10+ metadata extraction pipeline for **TECHi.com** (`techi_audit.py` & `parsers.py`) featuring dynamic `robots.txt` sitemap discovery, `urllib.robotparser` compliance, `>= 1.1s` rate limiting, and SHA-256 disk caching (`.cache/`).

---

## Project Structure

```text
.
├── techi_audit.py          # CLI: discovers sitemaps from robots.txt, fetches & parses article metadata
├── parsers.py              # Relative & editorial date parser (e.g. 'Updated 6 days ago' -> YYYY-MM-DD)
├── techi_articles.csv      # Extracted metadata for 20 published TECHi.com articles
├── README.md               # Setup, usage, design decisions, and 20-article summary findings
├── requirements.txt        # Dependencies: streamlit, requests, beautifulsoup4, pytest
├── .gitignore              # Excludes .cache/, __pycache__/, .pytest_cache/, and virtual environments
└── tests/
    └── test_techi.py       # Offline unit & cache tests (zero network access required)
```

---

## Setup & Installation

Requires **Python 3.10+**.

```bash
# Optional: create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

---

## Usage

### 1. Run the TECHi.com Metadata Reader
```bash
python techi_audit.py
```
Options:
- `--limit 20` (default: `20`) — maximum published articles to collect.
- `--out techi_articles.csv` — output CSV path.
- `--cache-dir .cache` — SHA-256 disk cache folder. On reruns with warm `.cache/`, `techi_audit.py` completes instantaneously with **`network_requests=0`**.

### 2. Run Offline Unit & Cache Tests
```bash
pytest -v
# or: python -m pytest -v
```

---

## Key Design Decisions

1. **Dynamic `robots.txt` & Sitemap Discovery:**
   Reads `https://www.techi.com/robots.txt` first, enforces `urllib.robotparser` rules on every URL, and traverses declared XML sitemaps (prioritizing post/news sitemaps ordered by `lastmod`) rather than hardcoding URLs.
2. **Polite Rate Limiting (`>= 1.1s`) & Custom `User-Agent`:**
   Identifies the scraper clearly via `User-Agent` and enforces at least `1.1s` between live HTTP requests.
3. **Deterministic Cache-Anchored Relative Dates:**
   Each `.cache/<sha256>.json` entry records `fetched_date` alongside the response body. Relative timestamps such as `"Updated 6 days ago"` are evaluated against `fetched_date`, ensuring cached reruns produce identical `date_iso` values regardless of when the rerun executes.

---

## Summary Findings from the 20 TECHi.com Articles

Inspecting the 20 most recently updated articles in `techi_articles.csv`:

- **Editorial Focus & Category Distribution:** All 20 latest articles fall under **`Markets & Equities`**, covering AI infrastructure, semiconductors (`Nvidia`, `SK hynix`, `Micron`, `Marvell`, `AMD`), cloud competition (`AWS` vs. `Microsoft 365`, `Oracle`, `CoreWeave`, `Core Scientific`), and enterprise software (`Zscaler`, `CrowdStrike`, `Salesforce`, `Snowflake`, `MongoDB`).
- **Author Activity (`5` distinct `author_handle` slugs):**
  - `omer-sheikh`: **5** articles (25%)
  - `saad-warraich`: **5** articles (25%)
  - `umair-aslam`: **4** articles (20%)
  - `nouman-s-ghumman`: **4** articles (20%)
  - `zeshan`: **2** articles (10%)
- **Publication Cadence (`date_iso` span `2026-11-28` to `2026-12-01`):**
  - `2026-12-01`: 1 article | `2026-11-30`: 10 articles | `2026-11-29`: 5 articles | `2026-11-28`: 4 articles
- **Metadata Completeness:** 100% of the 20 rows expose canonical URLs, clean slugs, `<h1>` titles, categories, author slugs, raw date text, and normalized `YYYY-MM-DD` dates.
