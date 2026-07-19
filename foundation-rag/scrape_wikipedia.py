"""
scrape_wikipedia.py — pull dark real-world data from Wikipedia.

Covers four domains via category traversal:
  - True Crime
  - Historical Atrocities
  - Criminal Organizations
  - Cults & Extremism

Usage:
    python scrape_wikipedia.py
    python scrape_wikipedia.py --depth 3 --chunk-size 350

Saves to: wiki_data.json  (checkpointed every SAVE_EVERY pages)
Resume:   wiki_scrape_progress.json  (auto on restart)
"""

import argparse
import json
import os
import re
import time
import sys
import requests

API_URL       = "https://en.wikipedia.org/w/api.php"
OUTPUT_FILE   = "wiki_data.json"
PROGRESS_FILE = "wiki_scrape_progress.json"

REQUEST_DELAY  = 0.5
MAX_RETRIES    = 5
RETRY_DELAY    = 6.0
SAVE_EVERY     = 300
CHUNK_SIZE     = 350
OVERLAP        = 50
MAX_CAT_DEPTH  = 3       # how deep to recurse into subcategories
BATCH_SIZE     = 50      # pages per wikitext fetch

# ── Category definitions ──────────────────────────────────────────────────────
# Each top-level category will be recursed up to MAX_CAT_DEPTH levels deep.

CATEGORIES = {
    "true_crime": [
        "Serial killers",
        "Mass murderers",
        "Rampage killers",
        "Murderers",
        "Unsolved murders",
        "Kidnapping",
        "Human cannibalism",
        "Torture",
        "Criminal trials",
        "Crimes by type",
        "Contract killing",
        "Spree killers",
        "School shootings",
        "Bombing incidents",
        "Arson",
        "Assassination",
    ],
    "historical_atrocities": [
        "Genocides",
        "War crimes",
        "Massacres",
        "Human subject research",
        "Medical torture",
        "Crimes against humanity",
        "Ethnic cleansing",
        "Forced disappearances",
        "Holocaust",
        "Concentration camps",
        "Chemical warfare",
        "Biological warfare",
        "Nuclear and radiation accidents and incidents",
    ],
    "criminal_organizations": [
        "Criminal organizations",
        "Drug trafficking organizations",
        "Organized crime groups",
        "Terrorist organizations",
        "Street gangs",
        "Mafia",
        "Yakuza",
        "Triads",
        "Drug cartels",
        "Human trafficking",
        "Arms trafficking",
        "Money laundering",
    ],
    "cults_extremism": [
        "Cults",
        "Doomsday cults",
        "New religious movements",
        "Religious violence",
        "Extremist organizations",
        "Terrorist incidents",
        "Mass suicides",
        "Mind control",
        "Cult leaders",
        "Hate groups",
    ],
}

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "DarkArchiveResearch/1.0 (educational; nizamudeen5619@gmail.com) python-requests/2.31",
})

# ── API helpers ───────────────────────────────────────────────────────────────

def api_get(params: dict, retries: int = MAX_RETRIES) -> dict:
    params["format"] = "json"
    for attempt in range(retries):
        try:
            r = SESSION.get(API_URL, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            if attempt < retries - 1:
                wait = RETRY_DELAY * (attempt + 1)
                print(f"  [retry {attempt+1}] {e} — waiting {wait:.0f}s", flush=True)
                time.sleep(wait)
            else:
                raise
    return {}


# ── Category traversal ────────────────────────────────────────────────────────

def get_category_members(cat_title: str) -> tuple[list[str], list[str]]:
    """Return (article_titles, subcategory_titles) for a category."""
    articles = []
    subcats  = []
    params = {
        "action" : "query",
        "list"   : "categorymembers",
        "cmtitle": f"Category:{cat_title}",
        "cmlimit": 500,
        "cmtype" : "page|subcat",
    }
    while True:
        data    = api_get(params)
        members = data.get("query", {}).get("categorymembers", [])
        for m in members:
            if m["ns"] == 0:
                articles.append(m["title"])
            elif m["ns"] == 14:
                subcat = m["title"].replace("Category:", "")
                subcats.append(subcat)
        if "continue" not in data:
            break
        params["cmcontinue"] = data["continue"]["cmcontinue"]
        time.sleep(REQUEST_DELAY * 0.5)
    return articles, subcats


def collect_articles(top_categories: list[str], max_depth: int) -> list[str]:
    """Recursively collect all article titles from categories up to max_depth."""
    visited_cats = set()
    all_articles = []

    def recurse(cat: str, depth: int):
        if depth > max_depth or cat in visited_cats:
            return
        visited_cats.add(cat)

        try:
            articles, subcats = get_category_members(cat)
        except Exception as e:
            print(f"  [warn] Category '{cat}' failed: {e}", flush=True)
            return

        all_articles.extend(articles)
        time.sleep(REQUEST_DELAY)

        for subcat in subcats:
            recurse(subcat, depth + 1)

    for cat in top_categories:
        print(f"  Traversing: {cat}", flush=True)
        recurse(cat, 0)
        print(f"  -> {len(all_articles)} articles so far", flush=True)

    # Deduplicate preserving order
    seen = set()
    unique = []
    for a in all_articles:
        if a not in seen:
            seen.add(a)
            unique.append(a)
    return unique


# ── Wikitext fetching ─────────────────────────────────────────────────────────

def fetch_wikitext_batch(titles: list[str]) -> dict[str, str]:
    """Fetch raw wikitext for up to BATCH_SIZE titles at once."""
    params = {
        "action"  : "query",
        "prop"    : "revisions",
        "rvprop"  : "content",
        "rvslots" : "main",
        "titles"  : "|".join(titles),
    }
    data  = api_get(params)
    pages = data.get("query", {}).get("pages", {})
    result = {}
    for page_id, page in pages.items():
        if page_id == "-1":
            continue
        title     = page.get("title", "")
        revisions = page.get("revisions", [])
        if not revisions:
            continue
        rev      = revisions[0]
        wikitext = (
            rev.get("slots", {}).get("main", {}).get("*")
            or rev.get("*", "")
            or ""
        )
        result[title] = wikitext
    return result


# ── Text cleaning ─────────────────────────────────────────────────────────────

def clean_wikitext(text: str) -> str:
    # Remove templates {{...}}
    prev = None
    while prev != text:
        prev = text
        depth = 0
        result = []
        i = 0
        while i < len(text):
            if text[i:i+2] == "{{":
                depth += 1
                i += 2
            elif text[i:i+2] == "}}":
                depth = max(0, depth - 1)
                i += 2
            elif depth == 0:
                result.append(text[i])
                i += 1
            else:
                i += 1
        text = "".join(result)

    text = re.sub(r"\[\[(?:File|Image|Media):[^\]]*\]\]", "", text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]+(?:\s([^\]]+))?\]", r"\1", text)
    text = re.sub(r"<ref[^>]*/?>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*/>", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"={2,}(.+?)={2,}", r"\n\n\1\n\n", text)
    text = re.sub(r"'{2,}", "", text)
    text = re.sub(r"^\s*[|!].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\|-.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[\{\|].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[\|]\}.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[\[Category:[^\]]*\]\]", "", text)
    text = re.sub(r"thumb\|[^\n]*", "", text)
    text = re.sub(r"^\s*#REDIRECT.*$", "", text, flags=re.MULTILINE | re.I)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def should_skip(title: str, wikitext: str) -> bool:
    t = wikitext.strip().lower()
    if t.startswith("#redirect"):
        return True
    skip_prefixes = ["Wikipedia:", "Template:", "Category:", "File:", "Help:", "Portal:"]
    if any(title.startswith(p) for p in skip_prefixes):
        return True
    return False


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
            current_section = f"{title} — {para.strip()}"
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


# ── Main ──────────────────────────────────────────────────────────────────────

def scrape(max_depth: int = MAX_CAT_DEPTH):
    # Load progress
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            progress = json.load(f)
        print(f"Resuming — {progress.get('pages_done', 0)} pages done", flush=True)
    else:
        progress = {}

    # Load existing chunks
    all_chunks: list[dict] = []
    if os.path.exists(OUTPUT_FILE) and progress.get("pages_done", 0) > 0:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            all_chunks = json.load(f)
        print(f"Loaded {len(all_chunks)} existing chunks", flush=True)

    # Step 1: collect all article titles across all domains
    if not progress.get("articles_done"):
        print("\nCollecting articles from Wikipedia categories...", flush=True)
        all_articles = []
        domain_counts = {}

        for domain, cats in CATEGORIES.items():
            print(f"\n[{domain}]", flush=True)
            articles = collect_articles(cats, max_depth)
            domain_counts[domain] = len(articles)
            all_articles.extend(articles)
            print(f"  {domain}: {len(articles)} articles", flush=True)

        # Global dedup
        seen = set()
        unique = []
        for a in all_articles:
            if a not in seen:
                seen.add(a)
                unique.append(a)

        progress["articles"]      = unique
        progress["articles_done"] = True
        progress["domain_counts"] = domain_counts

        print(f"\nTotal unique articles: {len(unique)}", flush=True)
        for d, c in domain_counts.items():
            print(f"  {d}: {c}", flush=True)
    else:
        print(f"Articles already collected: {len(progress['articles'])}", flush=True)

    articles     = progress["articles"]
    done_titles  = set(progress.get("done_titles", []))
    remaining    = [a for a in articles if a not in done_titles]
    pages_done   = progress.get("pages_done", 0)
    pages_skipped = 0
    chunk_id_base = len(all_chunks)

    print(f"\n{len(remaining)} pages left to fetch\n", flush=True)

    # Step 2: fetch in batches
    for batch_start in range(0, len(remaining), BATCH_SIZE):
        batch = remaining[batch_start : batch_start + BATCH_SIZE]

        try:
            pages = fetch_wikitext_batch(batch)
        except Exception as e:
            print(f"  [ERROR] batch at {batch_start}: {e}", flush=True)
            time.sleep(10)
            continue

        for title, wikitext in pages.items():
            if should_skip(title, wikitext):
                pages_skipped += 1
                done_titles.add(title)
                continue

            clean = clean_wikitext(wikitext)
            if len(clean.split()) < 50:
                pages_skipped += 1
                done_titles.add(title)
                continue

            text_chunks = chunk_text(title, clean)
            for j, chunk in enumerate(text_chunks):
                all_chunks.append({
                    "id"    : f"wiki_{chunk_id_base + j}",
                    "text"  : chunk,
                    "source": title,
                    "domain": _domain_for(title, progress.get("domain_counts", {}), articles),
                })
            chunk_id_base += len(text_chunks)
            pages_done    += 1
            done_titles.add(title)

        print(
            f"  [{pages_done}/{len(articles)}] "
            f"chunks: {len(all_chunks):,} | "
            f"skipped: {pages_skipped} | "
            f"last: {list(pages.keys())[-1][:50] if pages else '—'}",
            flush=True,
        )

        if pages_done % SAVE_EVERY == 0 or batch_start + BATCH_SIZE >= len(remaining):
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                json.dump(all_chunks, f, ensure_ascii=False, indent=2)
            progress["pages_done"]  = pages_done
            progress["done_titles"] = list(done_titles)
            with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
                json.dump(progress, f, ensure_ascii=False)
            print(f"  [checkpoint] {len(all_chunks):,} chunks saved", flush=True)

        time.sleep(REQUEST_DELAY)

    # Final save
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

    print(f"\nDONE", flush=True)
    print(f"  Pages processed : {pages_done:,}", flush=True)
    print(f"  Pages skipped   : {pages_skipped:,}", flush=True)
    print(f"  Total chunks    : {len(all_chunks):,}", flush=True)
    print(f"  Output          : {OUTPUT_FILE}", flush=True)


def _domain_for(title: str, domain_counts: dict, articles: list) -> str:
    return "mixed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape Wikipedia dark-domain articles")
    parser.add_argument("--depth",      type=int, default=MAX_CAT_DEPTH,
                        help=f"Category recursion depth (default: {MAX_CAT_DEPTH})")
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE,
                        help=f"Words per chunk (default: {CHUNK_SIZE})")
    args = parser.parse_args()
    MAX_CAT_DEPTH = args.depth
    CHUNK_SIZE    = args.chunk_size
    scrape(max_depth=MAX_CAT_DEPTH)
