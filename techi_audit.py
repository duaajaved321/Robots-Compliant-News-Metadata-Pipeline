"""Polite TECHi.com article metadata reader with robots.txt compliance and SHA-256 disk cache.

Usage:
    python techi_audit.py
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import html as html_lib
import json
import re
import sys
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from parsers import parse_article_date

ROBOTS_URL = "https://www.techi.com/robots.txt"
USER_AGENT = "PKHostingAssessmentReader/1.0 (+https://techabout.com; polite-metadata-audit)"
DEFAULT_OUTPUT = "techi_articles.csv"
DEFAULT_CACHE_DIR = ".cache"
DEFAULT_LIMIT = 20
MIN_REQUEST_INTERVAL_SEC = 1.1
REQUEST_TIMEOUT_SEC = 15

ARTICLE_COLUMNS: tuple[str, ...] = (
    "url",
    "slug",
    "title",
    "category",
    "author_handle",
    "date_text",
    "date_iso",
)

# Sitemap filenames that hold non-article taxonomies/pages rather than published posts
_NON_ARTICLE_SITEMAP_TOKENS: tuple[str, ...] = (
    "category",
    "tag",
    "author",
    "page-sitemap",
    "attachment",
    "video",
    "image",
    "product",
)

# Non-article URL path prefixes to skip when selecting article candidates
_SKIP_PATH_PREFIXES: tuple[str, ...] = (
    "/category/",
    "/tag/",
    "/author/",
    "/page/",
    "/wp-",
    "/feed",
    "/about",
    "/contact",
    "/privacy",
    "/terms",
    "/advertise",
    "/editorial",
    "/search",
)

_MEDIA_EXTENSIONS: tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".pdf",
    ".xml",
    ".gz",
    ".zip",
    ".mp4",
)


@dataclass
class CachedResponse:
    """HTTP payload stored in or loaded from .cache/<sha256>.json."""

    url: str
    status_code: int
    text: str
    fetched_date: str
    from_cache: bool


class PoliteFetcher:
    """HTTP GET helper with SHA-256 disk caching and >= 1.0s rate limiting."""

    def __init__(
        self,
        cache_dir: str | Path = DEFAULT_CACHE_DIR,
        user_agent: str = USER_AGENT,
        min_interval_sec: float = MIN_REQUEST_INTERVAL_SEC,
        timeout_sec: int = REQUEST_TIMEOUT_SEC,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.user_agent = user_agent
        self.min_interval_sec = max(1.0, min_interval_sec)
        self.timeout_sec = timeout_sec
        self._last_network_ts: float | None = None
        self.network_requests = 0
        self.cache_hits = 0

        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def fetch(self, url: str) -> CachedResponse | None:
        """Return CachedResponse from disk if cached; otherwise rate-limit and fetch."""
        cache_file = self._cache_path(url)
        if cache_file.is_file():
            try:
                payload = json.loads(cache_file.read_text(encoding="utf-8"))
                self.cache_hits += 1
                return CachedResponse(
                    url=payload["url"],
                    status_code=int(payload["status_code"]),
                    text=payload["text"],
                    fetched_date=payload.get("fetched_date") or date.today().isoformat(),
                    from_cache=True,
                )
            except (OSError, KeyError, ValueError, json.JSONDecodeError):
                # Corrupted cache entry: fall through to fresh network request
                pass

        # Enforce polite >= 1.0s delay between live network calls
        if self._last_network_ts is not None:
            elapsed = time.monotonic() - self._last_network_ts
            if elapsed < self.min_interval_sec:
                time.sleep(self.min_interval_sec - elapsed)

        try:
            resp = self._session.get(url, timeout=self.timeout_sec)
            self._last_network_ts = time.monotonic()
            self.network_requests += 1
        except requests.RequestException as exc:
            self._last_network_ts = time.monotonic()
            print(f"[warn] Network error fetching {url}: {exc}", file=sys.stderr)
            return None

        if resp.status_code != 200:
            print(f"[warn] HTTP {resp.status_code} for {url}", file=sys.stderr)
            return None

        # Handle gzip-compressed sitemap XML if served with raw .gz bytes
        if url.lower().endswith(".gz") or resp.content[:2] == b"\x1f\x8b":
            try:
                body_text = gzip.decompress(resp.content).decode("utf-8", errors="replace")
            except OSError:
                body_text = resp.text
        else:
            resp.encoding = resp.apparent_encoding or "utf-8"
            body_text = resp.text

        fetched_today = date.today().isoformat()
        cache_payload = {
            "url": url,
            "status_code": resp.status_code,
            "fetched_date": fetched_today,
            "text": body_text,
        }
        try:
            cache_file.write_text(json.dumps(cache_payload, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            print(f"[warn] Could not write cache file {cache_file}: {exc}", file=sys.stderr)

        return CachedResponse(
            url=url,
            status_code=resp.status_code,
            text=body_text,
            fetched_date=fetched_today,
            from_cache=False,
        )


def parse_robots_txt(
    robots_text: str,
    robots_url: str = ROBOTS_URL,
) -> tuple[urllib.robotparser.RobotFileParser, list[str]]:
    """Build RobotFileParser and extract declared Sitemap URLs dynamically."""
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robots_url)
    rp.parse(robots_text.splitlines())

    sitemaps: list[str] = []
    seen: set[str] = set()

    for sm in rp.site_maps() or []:
        sm_clean = sm.strip()
        if sm_clean and sm_clean not in seen:
            seen.add(sm_clean)
            sitemaps.append(sm_clean)

    # Fallback regex scan in case of non-standard casing/spacing in robots.txt
    for line in robots_text.splitlines():
        match = re.match(r"^\s*sitemap\s*:\s*(\S+)", line, flags=re.IGNORECASE)
        if match:
            sm_clean = match.group(1).strip()
            if sm_clean and sm_clean not in seen:
                seen.add(sm_clean)
                sitemaps.append(sm_clean)

    return rp, sitemaps


def _local_tag(tag: str) -> str:
    """Strip XML namespace URI from an ElementTree tag."""
    return tag.rsplit("}", 1)[-1].lower()


def parse_sitemap_xml(xml_text: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Parse an XML sitemap or sitemap index.

    Returns (child_sitemaps, article_urls), where each item is (loc_url, lastmod_text).
    """
    child_sitemaps: list[tuple[str, str]] = []
    url_entries: list[tuple[str, str]] = []

    cleaned_xml = xml_text.lstrip("\ufeff \t\r\n")
    try:
        root = ET.fromstring(cleaned_xml)
    except ET.ParseError:
        # Graceful BeautifulSoup fallback if XML has minor entity quirks
        soup = BeautifulSoup(cleaned_xml, "html.parser")
        for sm in soup.find_all("sitemap"):
            loc = sm.find("loc")
            lastmod = sm.find("lastmod")
            if loc and loc.get_text(strip=True):
                child_sitemaps.append(
                    (loc.get_text(strip=True), lastmod.get_text(strip=True) if lastmod else "")
                )
        for u in soup.find_all("url"):
            loc = u.find("loc")
            lastmod = u.find("lastmod")
            if loc and loc.get_text(strip=True):
                url_entries.append(
                    (loc.get_text(strip=True), lastmod.get_text(strip=True) if lastmod else "")
                )
        return child_sitemaps, url_entries

    root_name = _local_tag(root.tag)
    if root_name == "sitemapindex":
        for child in root:
            if _local_tag(child.tag) != "sitemap":
                continue
            loc_val = ""
            lastmod_val = ""
            for sub in child:
                sub_name = _local_tag(sub.tag)
                if sub_name == "loc" and sub.text:
                    loc_val = sub.text.strip()
                elif sub_name == "lastmod" and sub.text:
                    lastmod_val = sub.text.strip()
            if loc_val:
                child_sitemaps.append((loc_val, lastmod_val))
    elif root_name == "urlset":
        for child in root:
            if _local_tag(child.tag) != "url":
                continue
            loc_val = ""
            lastmod_val = ""
            for sub in child:
                sub_name = _local_tag(sub.tag)
                if sub_name == "loc" and sub.text:
                    loc_val = sub.text.strip()
                elif sub_name == "lastmod" and sub.text:
                    lastmod_val = sub.text.strip()
            if loc_val:
                url_entries.append((loc_val, lastmod_val))

    return child_sitemaps, url_entries


def is_candidate_article_url(url: str) -> bool:
    """Heuristic filter so we inspect published articles rather than taxonomy/static pages."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")

    if parsed.scheme not in {"http", "https"}:
        return False

    if host != "techi.com" and not host.endswith(".techi.com"):
        return False

    path = parsed.path or "/"
    lower_path = path.lower()
    if lower_path in {"", "/"}:
        return False
    if any(lower_path.startswith(prefix) for prefix in _SKIP_PATH_PREFIXES):
        return False
    if any(lower_path.endswith(ext) for ext in _MEDIA_EXTENSIONS):
        return False

    segments = [seg for seg in path.split("/") if seg]
    if not segments:
        return False

    # Article slugs almost always contain hyphens (multi-word headlines)
    slug = segments[-1]
    return "-" in slug and len(slug) >= 6


def _prioritize_sitemaps(sitemaps: Iterable[tuple[str, str]]) -> list[str]:
    """Rank post/news sitemaps ahead of taxonomy/page sitemaps, newest lastmod first."""

    def sort_key(item: tuple[str, str]) -> tuple[int, str]:
        sm_url, lastmod = item
        lower = sm_url.lower()
        if any(tok in lower for tok in _NON_ARTICLE_SITEMAP_TOKENS):
            bucket = 2
        elif any(tok in lower for tok in ("post", "news", "article")):
            bucket = 0
        else:
            bucket = 1
        # Negate/invert lastmod via descending sort on second pass
        return (bucket, lastmod)

    items = list(sitemaps)
    # Sort by lastmod descending first, then by bucket ascending (stable sort)
    items.sort(key=lambda x: x[1], reverse=True)
    items.sort(key=lambda x: sort_key(x)[0])
    return [url for url, _ in items]


def discover_article_urls(
    fetcher: PoliteFetcher,
    rp: urllib.robotparser.RobotFileParser,
    seed_sitemaps: list[str],
    target_candidates: int = 40,
) -> list[str]:
    """Traverse robots.txt sitemaps dynamically to collect allowed article URLs."""
    queue = list(seed_sitemaps)
    visited_sitemaps: set[str] = set()
    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    while queue and len(candidates) < target_candidates:
        sm_url = queue.pop(0)
        if sm_url in visited_sitemaps:
            continue
        visited_sitemaps.add(sm_url)

        if not rp.can_fetch(USER_AGENT, sm_url):
            print(f"[skip] Disallowed by robots.txt: {sm_url}", file=sys.stderr)
            continue

        resp = fetcher.fetch(sm_url)
        if resp is None:
            continue

        child_sitemaps, url_entries = parse_sitemap_xml(resp.text)
        if child_sitemaps:
            prioritized = _prioritize_sitemaps(child_sitemaps)
            for child_url in prioritized:
                if child_url not in visited_sitemaps:
                    queue.append(child_url)

        if url_entries:
            # Prefer most recently modified articles within the sitemap
            url_entries.sort(key=lambda item: item[1], reverse=True)
            for loc_url, lastmod in url_entries:
                if loc_url in seen_urls:
                    continue
                if not is_candidate_article_url(loc_url):
                    continue
                if not rp.can_fetch(USER_AGENT, loc_url):
                    continue
                seen_urls.add(loc_url)
                candidates.append((loc_url, lastmod))
                if len(candidates) >= target_candidates:
                    break

    return [u for u, _ in candidates]


def _iter_jsonld_objects(soup: BeautifulSoup) -> Iterable[dict[str, Any]]:
    """Yield flattened dict nodes from all application/ld+json script blocks."""
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        stack: list[Any] = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, dict):
                yield node
                if "@graph" in node and isinstance(node["@graph"], list):
                    stack.extend(node["@graph"])
            elif isinstance(node, list):
                stack.extend(node)


def _extract_handle_from_url(author_url: str) -> str:
    """Extract author handle slug from URLs like https://www.techi.com/author/jane-doe/."""
    if not author_url:
        return ""
    path = urlparse(author_url).path
    match = re.search(r"/(?:author|writers?|profile|team|users?)/([^/?#]+)", path, flags=re.I)
    if match:
        return match.group(1).strip().lstrip("@")
    return ""


def _slugify_handle(name: str) -> str:
    """Fallback handle normalizer if only a display name is available."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned


def extract_article_metadata(
    html_text: str,
    url: str,
    reference_date: date | None = None,
) -> dict[str, str]:
    """Extract structured metadata fields from a single TECHi article HTML document."""
    ref_date = reference_date or date.today()
    soup = BeautifulSoup(html_text, "html.parser")

    # Canonical URL & slug
    canonical_link = soup.find("link", attrs={"rel": lambda v: v and "canonical" in v})
    final_url = (
        canonical_link["href"].strip()
        if canonical_link and canonical_link.get("href")
        else url
    )
    path_segments = [seg for seg in urlparse(final_url).path.split("/") if seg]
    slug = path_segments[-1] if path_segments else ""
    slug = re.sub(r"\.(?:html?|php)$", "", slug, flags=re.IGNORECASE)

    # Gather JSON-LD Article / Breadcrumb / Person data
    article_ld: dict[str, Any] = {}
    breadcrumbs_ld: list[dict[str, Any]] = []
    persons_by_id: dict[str, dict[str, Any]] = {}

    for obj in _iter_jsonld_objects(soup):
        raw_type = obj.get("@type")
        types = [raw_type] if isinstance(raw_type, str) else (raw_type or [])
        types_lower = {str(t).lower() for t in types}

        if types_lower & {"newsarticle", "article", "blogposting", "reportage"} and not article_ld:
            article_ld = obj
        if "breadcrumblist" in types_lower and isinstance(obj.get("itemListElement"), list):
            breadcrumbs_ld = obj["itemListElement"]
        if "person" in types_lower and obj.get("@id"):
            persons_by_id[str(obj["@id"])] = obj

    # 1. Title
    title = ""
    h1 = soup.select_one("article h1, main h1, h1.entry-title, h1.post-title, h1")
    if h1:
        title = h1.get_text(" ", strip=True)
    if not title and isinstance(article_ld.get("headline"), str):
        title = html_lib.unescape(article_ld["headline"]).strip()
    if not title:
        og_title = soup.find("meta", attrs={"property": "og:title"}) or soup.find(
            "meta", attrs={"name": "twitter:title"}
        )
        if og_title and og_title.get("content"):
            title = re.sub(r"\s*[-|–]\s*TECHi.*$", "", og_title["content"].strip(), flags=re.I)
    if not title and soup.title:
        title = re.sub(r"\s*[-|–]\s*TECHi.*$", "", soup.title.get_text(" ", strip=True), flags=re.I)

    # 2. Category (scope DOM lookup to <article>/<main> to avoid matching global header nav links)
    category = ""
    for sel in (
        'article a[rel~="category"]',
        'a[rel="category tag"]',
        'article .entry-category a',
        'article .post-category a',
        'article .cat-links a',
        'article a[href*="/category/"]',
        'main a[href*="/category/"]',
        'article a[href*="/topics/"]',
    ):
        cat_el = soup.select_one(sel)
        if cat_el:
            txt = cat_el.get_text(" ", strip=True)
            if txt and txt.lower() not in {"home", "techi", "blog"}:
                category = html_lib.unescape(txt)
                break

    if not category:
        sec_meta = soup.find("meta", attrs={"property": "article:section"})
        if sec_meta and sec_meta.get("content"):
            category = html_lib.unescape(sec_meta["content"].strip())

    if not category and article_ld.get("articleSection"):
        sec = article_ld["articleSection"]
        if isinstance(sec, list) and sec:
            category = html_lib.unescape(str(sec[0]).strip())
        elif isinstance(sec, str):
            category = html_lib.unescape(sec.split(",")[0].strip())

    if not category and len(breadcrumbs_ld) >= 2:
        # Breadcrumb position 2 is typically the primary section/category
        for item in breadcrumbs_ld:
            if str(item.get("position")) == "2":
                inner = item.get("item")
                name = item.get("name") or (inner.get("name") if isinstance(inner, dict) else "")
                if name and str(name).strip().lower() != "home":
                    category = str(name).strip()
                    break

    if not category and len(path_segments) >= 2:
        category = path_segments[0].replace("-", " ").title()

    # 3. Author handle
    author_handle = ""
    # Prefer explicit /author/<handle>/ link inside article header/byline or page
    for sel in (
        'article a[href*="/author/"]',
        'main a[href*="/author/"]',
        'a[rel="author"]',
        '.author a[href]',
        '.byline a[href]',
        'a[href*="/author/"]',
    ):
        for a_tag in soup.select(sel):
            handle = _extract_handle_from_url(a_tag.get("href", ""))
            if handle:
                author_handle = handle
                break
        if author_handle:
            break

    # Check JSON-LD author object / Person reference
    if not author_handle and article_ld.get("author"):
        raw_authors = article_ld["author"]
        author_list = raw_authors if isinstance(raw_authors, list) else [raw_authors]
        for auth in author_list:
            if isinstance(auth, dict):
                person = persons_by_id.get(str(auth.get("@id", "")), auth)
                handle = _extract_handle_from_url(str(person.get("url", "")))
                if handle:
                    author_handle = handle
                    break
                if person.get("alternateName"):
                    author_handle = str(person["alternateName"]).strip().lstrip("@")
                    break
                if person.get("name"):
                    author_handle = _slugify_handle(str(person["name"]))
                    break
            elif isinstance(auth, str) and auth.strip():
                author_handle = _slugify_handle(auth)
                break

    if not author_handle:
        tw_creator = soup.find("meta", attrs={"name": "twitter:creator"})
        if tw_creator and tw_creator.get("content"):
            creator = tw_creator["content"].strip().lstrip("@")
            if creator.lower() not in {"techi", "techicom"}:
                author_handle = creator

    if not author_handle:
        meta_author = soup.find("meta", attrs={"name": "author"})
        if meta_author and meta_author.get("content"):
            author_handle = _slugify_handle(meta_author["content"])

    # 4. Date text & ISO date
    date_text = ""
    iso_fallback = ""

    # Look for visible relative/absolute date text in article header/byline first
    for el in soup.select(
        "article time, main time, .posted-on, .entry-date, .post-date, "
        "[class*='date'], [class*='updated'], [class*='publish'], time"
    ):
        visible = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        dt_attr = (el.get("datetime") or "").strip()
        if dt_attr and not iso_fallback:
            iso_fallback = parse_article_date(dt_attr, reference_date=ref_date)

        if visible and len(visible) <= 80:
            parsed_vis = parse_article_date(visible, reference_date=ref_date)
            if parsed_vis:
                date_text = visible
                break

    # Scan concise text nodes in article header for patterns like 'Updated 6 days ago'
    if not date_text:
        scope = soup.find("article") or soup.find("main") or soup
        for text_node in scope.find_all(string=re.compile(r"\b(?:Updated|Published)\b", re.I)):
            candidate = re.sub(r"\s+", " ", str(text_node).strip())
            if 4 <= len(candidate) <= 70:
                parsed_cand = parse_article_date(candidate, reference_date=ref_date)
                if parsed_cand:
                    date_text = candidate
                    break

    # Meta / JSON-LD timestamps as fallback
    for meta_prop in ("article:modified_time", "article:published_time", "og:updated_time"):
        m = soup.find("meta", attrs={"property": meta_prop})
        if m and m.get("content"):
            parsed_m = parse_article_date(m["content"], reference_date=ref_date)
            if parsed_m and not iso_fallback:
                iso_fallback = parsed_m
            if not date_text:
                date_text = m["content"].strip()

    for ld_key in ("dateModified", "datePublished"):
        if article_ld.get(ld_key):
            ld_val = str(article_ld[ld_key]).strip()
            parsed_ld = parse_article_date(ld_val, reference_date=ref_date)
            if parsed_ld and not iso_fallback:
                iso_fallback = parsed_ld
            if not date_text:
                date_text = ld_val

    date_iso = parse_article_date(date_text, reference_date=ref_date) if date_text else ""
    if not date_iso and iso_fallback:
        date_iso = iso_fallback

    return {
        "url": final_url,
        "slug": slug,
        "title": title,
        "category": category,
        "author_handle": author_handle,
        "date_text": date_text,
        "date_iso": date_iso,
    }


def run_audit(
    output_csv: str | Path = DEFAULT_OUTPUT,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    limit: int = DEFAULT_LIMIT,
    robots_url: str = ROBOTS_URL,
) -> list[dict[str, str]]:
    """Discover sitemaps from robots.txt, fetch up to *limit* TECHi articles, and write CSV."""
    fetcher = PoliteFetcher(cache_dir=cache_dir)

    robots_resp = fetcher.fetch(robots_url)
    if robots_resp is None:
        raise RuntimeError(f"Could not retrieve {robots_url}")

    rp, seed_sitemaps = parse_robots_txt(robots_resp.text, robots_url=robots_url)
    if not seed_sitemaps:
        raise RuntimeError(f"No Sitemap directives found in {robots_url}")

    candidate_urls = discover_article_urls(
        fetcher=fetcher,
        rp=rp,
        seed_sitemaps=seed_sitemaps,
        target_candidates=max(limit * 2, 30),
    )

    articles: list[dict[str, str]] = []
    for article_url in candidate_urls:
        if len(articles) >= limit:
            break
        if not rp.can_fetch(USER_AGENT, article_url):
            continue

        resp = fetcher.fetch(article_url)
        if resp is None:
            continue

        try:
            ref_date = date.fromisoformat(resp.fetched_date)
        except ValueError:
            ref_date = date.today()

        meta = extract_article_metadata(resp.text, url=article_url, reference_date=ref_date)
        if not meta["title"]:
            # Skip non-article pages lacking a valid headline
            continue

        articles.append(meta)

    output_path = Path(output_csv)
    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ARTICLE_COLUMNS)
        writer.writeheader()
        for row in articles:
            writer.writerow(row)

    print(
        f"TECHi Audit Complete: wrote {len(articles)} article(s) to {output_path} "
        f"(network_requests={fetcher.network_requests}, cache_hits={fetcher.cache_hits})"
    )
    return articles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Polite TECHi.com article metadata reader with robots.txt & disk caching."
    )
    parser.add_argument("--out", default=DEFAULT_OUTPUT, help="Output CSV path")
    parser.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR, help="Disk cache directory")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Max articles to collect")
    args = parser.parse_args(argv)

    try:
        run_audit(output_csv=args.out, cache_dir=args.cache_dir, limit=args.limit)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
