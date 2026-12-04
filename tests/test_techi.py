"""Offline unit and integration tests for the TECHi.com polite metadata reader."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

# Ensure project root is importable regardless of pytest invocation directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from parsers import parse_article_date
from techi_audit import (
    PoliteFetcher,
    extract_article_metadata,
    is_candidate_article_url,
    parse_robots_txt,
    parse_sitemap_xml,
)


def test_techi_relative_and_editorial_dates() -> None:
    ref = date(2026, 8, 9)
    assert parse_article_date("Updated 6 days ago", reference_date=ref) == "2026-08-03"
    assert parse_article_date("Published 2 hours ago", reference_date=ref) == "2026-08-09"
    assert parse_article_date("Yesterday", reference_date=ref) == "2026-08-08"
    assert parse_article_date("2 weeks ago", reference_date=ref) == "2026-07-26"
    assert parse_article_date("Aug 14, 2026", reference_date=ref) == "2026-08-14"
    assert parse_article_date("2026-11-25T14:30:00+00:00", reference_date=ref) == "2026-11-25"


def test_techi_offline_parsing_and_cache(tmp_path: Path) -> None:
    robots_sample = (
        "User-agent: *\n"
        "Disallow: /wp-admin/\n"
        "Sitemap: https://www.techi.com/sitemap_index.xml\n"
    )
    rp, sitemaps = parse_robots_txt(robots_sample)
    assert sitemaps == ["https://www.techi.com/sitemap_index.xml"]
    assert rp.can_fetch("*", "https://www.techi.com/ai-chip-breakthrough-2026/") is True
    assert rp.can_fetch("*", "https://www.techi.com/wp-admin/edit.php") is False

    sitemap_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url>
        <loc>https://www.techi.com/ai-chip-breakthrough-2026/</loc>
        <lastmod>2026-08-09T10:00:00+00:00</lastmod>
      </url>
    </urlset>"""
    children, urls = parse_sitemap_xml(sitemap_xml)
    assert children == []
    assert urls[0][0] == "https://www.techi.com/ai-chip-breakthrough-2026/"

    sample_html = """
    <html>
      <head>
        <link rel="canonical" href="https://www.techi.com/ai-chip-breakthrough-2026/" />
      </head>
      <body>
        <article>
          <a rel="category tag" href="https://www.techi.com/category/artificial-intelligence/">AI</a>
          <h1>New AI Chip Breakthrough Sets Efficiency Record</h1>
          <div class="byline">
            <a href="https://www.techi.com/author/sara-khan/">Sara Khan</a>
            <span class="updated-date">Updated 6 days ago</span>
          </div>
        </article>
      </body>
    </html>
    """
    meta = extract_article_metadata(
        sample_html,
        url="https://www.techi.com/ai-chip-breakthrough-2026/",
        reference_date=date(2026, 8, 9),
    )
    assert meta["slug"] == "ai-chip-breakthrough-2026"
    assert meta["title"] == "New AI Chip Breakthrough Sets Efficiency Record"
    assert meta["category"] == "AI"
    assert meta["author_handle"] == "sara-khan"
    assert meta["date_text"] == "Updated 6 days ago"
    assert meta["date_iso"] == "2026-08-03"

    # Verify PoliteFetcher serves cached entry with zero live network calls
    fetcher = PoliteFetcher(cache_dir=tmp_path)
    target_url = "https://www.techi.com/ai-chip-breakthrough-2026/"
    cache_file = fetcher._cache_path(target_url)
    cache_file.write_text(
        json.dumps(
            {
                "url": target_url,
                "status_code": 200,
                "fetched_date": "2026-08-09",
                "text": sample_html,
            }
        ),
        encoding="utf-8",
    )
    cached = fetcher.fetch(target_url)
    assert cached is not None
    assert cached.from_cache is True
    assert fetcher.network_requests == 0
    assert fetcher.cache_hits == 1


def test_candidate_article_url_requires_techi_domain() -> None:
    assert is_candidate_article_url(
        "https://techi.com/ai-chip-breakthrough-2026/"
    )
    assert is_candidate_article_url(
        "https://www.techi.com/ai-chip-breakthrough-2026/"
    )
    assert is_candidate_article_url(
        "https://news.techi.com/ai-chip-breakthrough-2026/"
    )

    assert not is_candidate_article_url(
        "https://fake-techi.com/ai-chip-breakthrough-2026/"
    )
    assert not is_candidate_article_url(
        "https://www.techi.com.evil.org/ai-chip-breakthrough-2026/"
    )
    assert not is_candidate_article_url(
        "https://example.com/ai-chip-breakthrough-2026/"
    )
