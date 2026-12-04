# Robots-Compliant News Metadata Pipeline

A Python pipeline that discovers published articles from **TECHi.com**, checks crawl permissions, collects article metadata politely, and presents the results in an interactive Streamlit dashboard.

<p align="center">
  <a href="https://robots-compliant-news-metadata-pipeline.streamlit.app/"><strong>Live Demo</strong></a>
  &nbsp; • &nbsp;
  <a href="https://github.com/duaajaved321/Robots-Compliant-News-Metadata-Pipeline">Source Code</a>
</p>

---

## Live application

Explore the deployed dashboard: **[Open the live demo](https://robots-compliant-news-metadata-pipeline.streamlit.app/)**

## Live Demo Screenshot

![Live Demo Screenshot](<live demo ss.png>)

*The dashboard displays collected article records, summary metrics, search, and CSV download.*

## What this project does

The pipeline turns a website's published article pages into structured, searchable metadata. Instead of relying on a hardcoded list of article links, it discovers sitemap locations through `robots.txt`, traverses the sitemap structure, filters candidate article URLs, and checks crawl permissions before fetching pages.

It extracts seven fields for each article:

| Field | Description |
|---|---|
| `url` | Canonical article URL |
| `slug` | Article slug derived from the canonical URL |
| `title` | Article headline |
| `category` | Article category or section |
| `author_handle` | Normalized author handle |
| `date_text` | Original editorial date text |
| `date_iso` | Normalized date in `YYYY-MM-DD` format |

The repository includes a sample CSV containing **20 article records**.

## How the pipeline works

The flowchart below follows the main execution path in `techi_audit.py`. The Streamlit dashboard reads the resulting CSV and makes the records easier to explore.

```mermaid
flowchart TD
    A([Start audit]) --> B[Fetch robots.txt]
    B --> C[Parse crawl rules and sitemap URLs]
    C --> D[Discover sitemap and sitemap index entries]
    D --> E[Filter candidate article URLs]
    E --> F{Allowed by robots.txt?}
    F -- No --> G[Skip URL]
    F -- Yes --> H[Fetch page through polite fetcher]
    H --> I{Cached response available?}
    I -- Yes --> J[Reuse cached response]
    I -- No --> K[Wait for rate limit and make HTTP request]
    K --> L[Store response in SHA-256 cache]
    L --> M[Parse article HTML and structured data]
    J --> M
    M --> N{Headline found?}
    N -- No --> O[Skip non-article page]
    N -- Yes --> P[Normalize article metadata]
    P --> Q{Requested article limit reached?}
    Q -- No --> E
    Q -- Yes --> R[Write techi_articles.csv]
    R --> S([Audit complete])
    G --> Q
    O --> Q
    S --> T[Streamlit dashboard loads CSV]
    T --> U[Metrics, search, table and CSV download]
```

## Key features

- **Dynamic discovery:** reads sitemap directives from `robots.txt` and traverses sitemap indexes instead of relying on a fixed URL list.
- **Robots-aware crawling:** uses Python's `urllib.robotparser` to check whether sitemap and article URLs may be fetched.
- **Polite HTTP requests:** sends a descriptive User-Agent and enforces a minimum interval between live network requests.
- **Response caching:** stores fetched responses as JSON files keyed by the SHA-256 hash of each URL. Cached responses retain their fetch date.
- **Metadata extraction:** uses BeautifulSoup and available JSON-LD, canonical links, HTML elements, and metadata tags to find article fields.
- **Date normalization:** converts supported absolute and relative editorial dates into ISO format, using the cached fetch date as the reference for cached pages.
- **Interactive dashboard:** provides article metrics, headline/author search, a data table, and CSV download.
- **Offline tests:** includes unit and cache tests designed to run without making network requests.

## Technology stack

| Area | Tools |
|---|---|
| Language | Python 3.10+ |
| HTTP and crawling | Requests, urllib.robotparser |
| HTML and XML parsing | BeautifulSoup4, ElementTree |
| Data output | CSV, JSON |
| Dashboard | Streamlit |
| Caching | SHA-256 URL keys, local JSON files |
| Testing | pytest |

## Run locally

### 1. Clone the repository

```bash
git clone https://github.com/duaajaved321/Robots-Compliant-News-Metadata-Pipeline.git
cd Robots-Compliant-News-Metadata-Pipeline
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv .venv
```

Activate it:

```bash
# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Launch the dashboard

```bash
streamlit run app.py
```

### 5. Run the command-line audit (optional)

```bash
python techi_audit.py --limit 20 --out techi_articles.csv --cache-dir .cache
```

Available options:

| Option | Default | Purpose |
|---|---|---|
| `--limit` | `20` | Maximum number of articles to collect |
| `--out` | `techi_articles.csv` | Output CSV file |
| `--cache-dir` | `.cache` | Directory used for cached responses |

The Streamlit app also offers a **Fetch Fresh Articles** control to run the audit from the dashboard. The fetcher checks its cache first; cached responses may be reused rather than downloaded again.

## Run tests

```bash
python -m pytest -v
```

The test suite is intended to validate parsing, URL filtering, and caching behavior without requiring live website access.

## Project structure

```text
.
├── app.py                 # Streamlit dashboard
├── techi_audit.py         # Crawling, sitemap discovery and metadata pipeline
├── parsers.py             # Editorial and relative date parsing
├── techi_articles.csv     # Sample output: 20 article records
├── requirements.txt       # Python dependencies
├── assets/
│   └── live-demo.webp     # Dashboard screenshot
└── tests/
    └── test_techi.py      # Offline unit and cache tests
```

## Engineering decisions

**Discover before collecting.** Sitemap locations are read from the site's `robots.txt` file, so article discovery is not tied to a manually maintained URL list.

**Check permission before fetching.** Sitemap and candidate article URLs are checked with `RobotFileParser` before the pipeline requests them.

**Be considerate of the source website.** Requests use a descriptive User-Agent and a configurable minimum interval. The fetcher also uses a timeout and handles failed responses without treating them as valid article records.

**Keep reruns reproducible.** Cached response entries store the date on which the page was fetched. Relative date text can therefore be interpreted against that saved date when the response is reused.

**Keep collection separate from presentation.** The audit logic writes a CSV file; the Streamlit layer reads that output and provides the dashboard experience.

## Sample output

The included `techi_articles.csv` contains 20 records with the seven fields described above. The dashboard summarizes the loaded records by article count, distinct authors, top category, and date span, and supports searching by headline or author.

---

*Built with Python, with an emphasis on responsible web data collection, structured metadata, reproducibility, and clear presentation.*
