"""
scrape_scp_wiki.py — scrape scp-wiki.wikidot.com (the real SCP wiki).

Strategy:
  1. Read series index pages (scp-series through scp-series-9) to collect all SCP slugs.
  2. Fetch each SCP page and extract text from #page-content.
  3. Chunk into 300-word overlapping segments.

Output: scp_data.json  (same format as before, replaces Fandom mirror data)
Resume: scp_scrape_progress.json  (auto-resume on restart)

Usage:
    python scrape_scp_wiki.py
    python scrape_scp_wiki.py --chunk-size 250
"""

import argparse
import json
import os
import re
import time
import sys
import requests
from bs4 import BeautifulSoup

BASE_URL      = "https://scp-wiki.wikidot.com"
OUTPUT_FILE   = "scp_data.json"
PROGRESS_FILE = "scp_scrape_progress.json"

REQUEST_DELAY  = 1.0    # seconds between page fetches — Wikidot/Cloudflare are strict
MAX_RETRIES    = 5
RETRY_DELAY    = 8.0
SAVE_EVERY     = 100    # checkpoint every N pages
CHUNK_SIZE     = 300
OVERLAP        = 40

# All 9 series index pages
SERIES_PAGES = [
    "scp-series",    # SCP-002 → SCP-999
    "scp-series-2",  # SCP-1000 → SCP-1999
    "scp-series-3",  # SCP-2000 → SCP-2999
    "scp-series-4",  # SCP-3000 → SCP-3999
    "scp-series-5",  # SCP-4000 → SCP-4999
    "scp-series-6",  # SCP-5000 → SCP-5999
    "scp-series-7",  # SCP-6000 → SCP-6999
    "scp-series-8",  # SCP-7000 → SCP-7999
    "scp-series-9",  # SCP-8000 → SCP-8999
]

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent"    : "Mozilla/5.0 (compatible; FoundationAI-Research/1.0; educational project)",
    "Accept"        : "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
})

# ── HTTP helper ───────────────────────────────────────────────────────────────

def fetch(url: str) -> requests.Response | None:
    for attempt in range(MAX_RETRIES):
        try:
            r = SESSION.get(url, timeout=30)
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                wait = RETRY_DELAY * (attempt + 1) * 2
                print(f"  [429 rate-limited] waiting {wait}s")
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r
        except requests.exceptions.RequestException as e:
            if attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)
                print(f"  [retry {attempt+1}/{MAX_RETRIES}] {e} — waiting {wait}s")
                time.sleep(wait)
            else:
                print(f"  [FAILED] {url}: {e}")
                return None
    return None


# ── Slug collection ───────────────────────────────────────────────────────────

def get_slugs_from_series(series_slug: str) -> list[str]:
    """Parse a series index page and return all SCP slugs found."""
    url = f"{BASE_URL}/{series_slug}"
    r   = fetch(url)
    if r is None:
        print(f"  Could not fetch {url}")
        return []

    soup  = BeautifulSoup(r.text, "lxml")
    slugs = []

    content = soup.find("div", id="page-content")
    if not content:
        return []

    for a in content.find_all("a", href=True):
        href = a["href"]
        # Match /scp-NNN or /scp-NNN-j etc.
        if re.match(r"^/scp-[\w-]+$", href, re.I):
            slug = href.lstrip("/")
            if slug not in slugs:
                slugs.append(slug)

    return slugs


def collect_all_slugs(progress: dict) -> list[str]:
    if progress.get("slugs_done"):
        slugs = progress.get("slugs", [])
        print(f"  Slugs already collected: {len(slugs)}")
        return slugs

    print("Collecting SCP slugs from series index pages...")
    all_slugs = []

    for series in SERIES_PAGES:
        print(f"  Scanning {series}...")
        slugs = get_slugs_from_series(series)
        print(f"    Found {len(slugs)} slugs")
        all_slugs.extend(slugs)
        time.sleep(REQUEST_DELAY)

    # deduplicate while preserving order
    seen = set()
    unique = []
    for s in all_slugs:
        if s not in seen:
            seen.add(s)
            unique.append(s)

    progress["slugs"]      = unique
    progress["slugs_done"] = True
    print(f"  Total unique slugs: {len(unique)}")
    return unique


# ── Page content extraction ───────────────────────────────────────────────────

SKIP_SELECTORS = [
    ".licensebox", ".footer-wikiwalk-nav", "#toc", ".collapsible-block-folded",
    "script", "style", "table.wiki-content-table",
]

def extract_text(html: str) -> str:
    soup    = BeautifulSoup(html, "lxml")
    content = soup.find("div", id="page-content")
    if not content:
        return ""

    # Remove navigation / license / TOC elements
    for sel in SKIP_SELECTORS:
        for el in content.select(sel):
            el.decompose()

    # Get text
    text = content.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


# ── Chunking ──────────────────────────────────────────────────────────────────

def chunk_text(title: str, text: str) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks          = []
    current_section = title
    buffer          = []
    buffer_words    = 0

    for para in paragraphs:
        if len(para.split()) <= 8 and not para.endswith("."):
            if buffer:
                chunk = f"{current_section}: {' '.join(buffer)}"
                if len(chunk.split()) > 15:
                    chunks.append(chunk)
                buffer       = []
                buffer_words = 0
            current_section = f"{title} - {para.strip()}"
            continue

        words = para.split()
        buffer.extend(words)
        buffer_words += len(words)

        if buffer_words >= CHUNK_SIZE:
            chunk = f"{current_section}: {' '.join(buffer[:CHUNK_SIZE])}"
            chunks.append(chunk)
            buffer       = buffer[CHUNK_SIZE - OVERLAP:]
            buffer_words = len(buffer)

    if buffer:
        chunk = f"{current_section}: {' '.join(buffer)}"
        if len(chunk.split()) > 15:
            chunks.append(chunk)

    return chunks


# ── Main scrape loop ──────────────────────────────────────────────────────────

def scrape():
    # Load progress
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            progress = json.load(f)
        print(f"Resuming — {progress.get('pages_done', 0)} pages done")
    else:
        progress = {}

    # Load existing chunks
    all_chunks: list[dict] = []
    if os.path.exists(OUTPUT_FILE) and progress.get("pages_done", 0) > 0:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            all_chunks = json.load(f)
        print(f"Loaded {len(all_chunks)} existing chunks")

    # Step 1: collect slugs
    slugs       = collect_all_slugs(progress)
    done_slugs  = set(progress.get("done_slugs", []))
    remaining   = [s for s in slugs if s not in done_slugs]
    print(f"\n{len(remaining)} pages left to process ({len(done_slugs)} already done)\n")

    pages_done    = progress.get("pages_done", 0)
    pages_skipped = 0
    chunk_id_base = len(all_chunks)

    for i, slug in enumerate(remaining):
        url = f"{BASE_URL}/{slug}"
        r   = fetch(url)

        if r is None:
            pages_skipped += 1
            done_slugs.add(slug)
            time.sleep(REQUEST_DELAY * 0.5)
            continue

        text = extract_text(r.text)

        if len(text.split()) < 30:
            pages_skipped += 1
            done_slugs.add(slug)
            time.sleep(REQUEST_DELAY * 0.5)
            continue

        # Use the canonical title if we can find it
        soup  = BeautifulSoup(r.text, "lxml")
        title_el = soup.find("div", id="page-title")
        title    = title_el.get_text(strip=True) if title_el else slug.upper()
        if not title:
            title = slug.upper()

        text_chunks = chunk_text(title, text)
        for j, chunk in enumerate(text_chunks):
            all_chunks.append({
                "id"    : f"scp_{slug}_{chunk_id_base + j}",
                "text"  : chunk,
                "source": title,
                "anime" : "scp",
            })
        chunk_id_base += len(text_chunks)
        pages_done    += 1
        done_slugs.add(slug)

        if (i + 1) % 10 == 0 or (i + 1) == len(remaining):
            print(
                f"  [{pages_done}/{len(slugs)}] {slug[:40]:<40} | "
                f"chunks: {len(all_chunks)} | skipped: {pages_skipped}"
            )

        # Checkpoint
        if pages_done % SAVE_EVERY == 0 or (i + 1) == len(remaining):
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                json.dump(all_chunks, f, ensure_ascii=False, indent=2)
            progress["pages_done"] = pages_done
            progress["done_slugs"] = list(done_slugs)
            with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
                json.dump(progress, f, ensure_ascii=False)
            print(f"  [checkpoint] {len(all_chunks)} chunks saved")

        time.sleep(REQUEST_DELAY)

    # Final save
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

    print(f"\nDONE")
    print(f"  Pages processed : {pages_done}")
    print(f"  Pages skipped   : {pages_skipped}")
    print(f"  Total chunks    : {len(all_chunks)}")
    print(f"  Output          : {OUTPUT_FILE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape scp-wiki.wikidot.com")
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE,
                        help=f"Words per chunk (default: {CHUNK_SIZE})")
    args = parser.parse_args()
    CHUNK_SIZE = args.chunk_size
    scrape()
