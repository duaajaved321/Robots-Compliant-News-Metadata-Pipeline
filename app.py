from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import streamlit as st

from techi_audit import DEFAULT_CACHE_DIR, DEFAULT_OUTPUT, run_audit

st.set_page_config(page_title="TECHi Polite Metadata Reader", page_icon="📰", layout="wide")

st.title("📰 Robots-Compliant News Metadata Pipeline")
st.caption("Checks robots.txt, discovers sitemaps dynamically, enforces >= 1.1s rate limiting & SHA-256 caching, and extracts article metadata.")

csv_path = Path(DEFAULT_OUTPUT)

st.sidebar.header("Audit Controls")
limit = st.sidebar.slider("Max articles", min_value=5, max_value=25, value=20, step=5)
run_live = st.sidebar.button("Fetch Fresh Articles", type="primary")

if run_live or not csv_path.is_file():
    with st.spinner("Reading robots.txt, sitemaps, and article metadata..."):
        try:
            articles = run_audit(output_csv=csv_path, cache_dir=DEFAULT_CACHE_DIR, limit=limit)
            st.success(f"Done! Extracted {len(articles)} articles.")
        except Exception as exc:
            st.error(f"Could not fetch live articles: {exc}")
            articles = []
else:
    with csv_path.open("r", encoding="utf-8") as f:
        articles = list(csv.DictReader(f))

if articles:
    authors = Counter(r["author_handle"] for r in articles if r.get("author_handle"))
    categories = Counter(r["category"] for r in articles if r.get("category"))
    dates = sorted({r["date_iso"] for r in articles if r.get("date_iso")})

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Articles", len(articles))
    m2.metric("Authors", len(authors))
    m3.metric("Top Category", categories.most_common(1)[0][0] if categories else "N/A")
    m4.metric("Date Span", f"{dates[0]} to {dates[-1]}" if dates else "N/A")

    query = st.text_input("Search by headline or author", placeholder="e.g., Nvidia, omer-sheikh")
    filtered = [
        r for r in articles
        if not query
        or query.lower() in r.get("title", "").lower()
        or query.lower() in r.get("author_handle", "").lower()
    ]

    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True,
        column_config={"url": st.column_config.LinkColumn("Article URL")},
    )
    st.download_button("Download techi_articles.csv", data=csv_path.read_bytes(), file_name="techi_articles.csv", mime="text/csv")
