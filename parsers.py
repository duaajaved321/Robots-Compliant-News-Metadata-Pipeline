"""Article date parser and normalizer for TECHi.com metadata extraction."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional


def parse_article_date(raw_text: Optional[str], reference_date: Optional[date] = None) -> str:
    """Parse absolute or relative article dates (e.g., 'Updated 6 days ago') into YYYY-MM-DD.

    Returns an empty string if *raw_text* cannot be parsed.
    """
    if not raw_text:
        return ""

    ref = reference_date or date.today()
    text = re.sub(r"\s+", " ", raw_text.strip())
    if not text:
        return ""

    # 1. Check for embedded ISO 8601 date/timestamp (e.g., 2026-11-25T14:22:00+00:00)
    iso_prefix = re.search(r"(?:^|\b)(\d{4}-\d{2}-\d{2})(?=[T\s]|$|\b)", text)
    if iso_prefix:
        try:
            return date.fromisoformat(iso_prefix.group(1)).isoformat()
        except ValueError:
            pass

    # Strip leading editorial prefixes like 'Updated:', 'Published on', 'Last updated'
    stripped = re.sub(
        r"^(?:last\s+updated|updated|published|posted)(?:\s+on)?\s*:?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    lower = stripped.lower()
    if lower in {"today", "just now", "now"}:
        return ref.isoformat()
    if lower == "yesterday":
        return (ref - timedelta(days=1)).isoformat()

    # 2. Relative expressions: '6 days ago', '2 hours ago', 'a week ago', 'an hour ago'
    rel_match = re.search(
        r"\b(\d+|a|an)\s+(second|sec|minute|min|hour|hr|day|week|month|year)s?\s+ago\b",
        lower,
    )
    if rel_match:
        qty_token, unit = rel_match.groups()
        qty = 1 if qty_token in {"a", "an"} else int(qty_token)
        if unit in {"second", "sec", "minute", "min", "hour", "hr"}:
            return ref.isoformat()
        if unit == "day":
            return (ref - timedelta(days=qty)).isoformat()
        if unit == "week":
            return (ref - timedelta(weeks=qty)).isoformat()
        if unit == "month":
            return (ref - timedelta(days=30 * qty)).isoformat()
        if unit == "year":
            return (ref - timedelta(days=365 * qty)).isoformat()

    # 3. Common written article dates (with or without ordinal suffixes like 'Aug 14th, 2026')
    cleaned_written = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", stripped, flags=re.IGNORECASE)
    # Remove trailing time component after year if present (e.g. 'Nov 25, 2026 10:30 AM')
    year_trim = re.match(r"^([A-Za-z]+\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]+\.?\s+\d{4})", cleaned_written)
    candidates = [cleaned_written]
    if year_trim:
        candidates.insert(0, year_trim.group(1).replace(".", ""))

    article_formats = (
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%d %b, %Y",
        "%d %B, %Y",
        "%m/%d/%Y",
        "%d/%m/%Y",
    )
    for candidate in candidates:
        cand = candidate.replace(".", "").strip()
        for fmt in article_formats:
            try:
                return datetime.strptime(cand, fmt).date().isoformat()
            except ValueError:
                continue

    return ""
