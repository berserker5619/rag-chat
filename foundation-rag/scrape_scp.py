"""
scrape_scp.py — scrape the SCP Foundation Fandom wiki into scp_data.json.

Usage:
    python scrape_scp.py
    python scrape_scp.py --chunk-size 300

The Fandom mirror (scp-foundation.fandom.com) uses the standard MediaWiki API
so the existing scraper pattern works as-is. Adjust REQUEST_DELAY if you get
429s — Fandom is more aggressive than other wikis.
"""

import argparse
import json
import os
import re
import time
import sys
import requests

WIKI_URL = "https://scp-foundation.fandom.com"

BATCH_SIZE     = 50
TITLES_PER_REQ = 500
SAVE_EVERY     = 200
REQUEST_DELAY  = 0.8      # Fandom rate-limits aggressively — be polite
MAX_RETRIES    = 5
RETRY_DELAY    = 6.0
CHUNK_SIZE     = 300      # SCP entries are dense; smaller chunks = sharper retrieval
OVERLAP        = 40

OUTPUT_FILE   = "scp_data.json"
PROGRESS_FILE = "scp_scrape_progress.json"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "FoundationAI-Bot/1.0 (educational project; not for commercial use)"
})

SKIP_PREFIXES = [
    "Template:", "Category:", "File:", "User:",
    "Talk:", "Help:", "MediaWiki:", "Special:",
    "User talk:", "Template talk:", "Forum:", "Blog:",
    "Foundation:", "SCP Wiki:", "SCiPNET:",
]

# ── Text cleaning ─────────────────────────────────────────────────────────────

def clean_wiki_text(text: str) -> str:
    while "{{" in text:
        start = text.find("{{")
        depth = 0
        end   = start
        for i in range(start, len(text)):
            if text[i:i+2] == "{{":
                depth += 1
            elif text[i:i+2] == "}}":
                depth -= 1
                if depth == 0:
                    end = i + 2
                    break
        text = text[:start] + " " + text[end:]

    text = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]+(?:\s([^\]]+))?\]", r"\1", text)
    text = re.sub(r"<[^>]+>",  "", text)
    text = re.sub(r"={2,}(.+?)={2,}", r"\n\n\1\n\n", text)
    text = re.sub(r"'{2,}", "", text)
    text = re.sub(r"^\s*[|!].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\|-.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\{[|].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[|]\}.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[\[Category:[^\]]*\]\]", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*/>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def chunk_text(title: str, text: str) -> list[dict]:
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


def should_skip(title: str, wikitext: str) -> bool:
    if any(title.startswith(p) for p in SKIP_PREFIXES):
        return True
    t = wikitext.strip().lower()
    if t.startswith("#redirect") or t.startswith("# redirect"):
        return True
    return False


# ── MediaWiki API helpers ─────────────────────────────────────────────────────

def api_get(params: dict) -> dict:
    url = f"{WIKI_URL}/api.php"
    params["format"] = "json"
    for attempt in range(MAX_RETRIES):
        try:
            r = SESSION.get(url, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)
                print(f"  [retry {attempt+1}/{MAX_RETRIES}] {e} — waiting {wait}s")
                time.sleep(wait)
            else:
                raise


def get_all_titles(progress: dict) -> list[str]:
    titles = progress.get("titles", [])
    if progress.get("titles_done"):
        print(f"  Titles already fetched: {len(titles)}")
        return titles

    print("Fetching all page titles from scp-foundation.fandom.com...")
    params = {
        "action"        : "query",
        "list"          : "allpages",
        "aplimit"       : TITLES_PER_REQ,
        "apfilterredir" : "nonredirects",
        "apnamespace"   : 0,
    }
    if "titles_continue" in progress:
        params["apcontinue"] = progress["titles_continue"]

    while True:
        data  = api_get(params)
        batch = [p["title"] for p in data["query"]["allpages"]]
        titles.extend(batch)
        print(f"  {len(titles)} titles so far...", end="\r")
        time.sleep(REQUEST_DELAY)

        if "continue" not in data:
            break
        params["apcontinue"] = data["continue"]["apcontinue"]
        progress["titles_continue"] = params["apcontinue"]

    progress["titles"]      = titles
    progress["titles_done"] = True
    print(f"\n  Total titles: {len(titles)}")
    return titles


def fetch_pages_batch(titles: list[str]) -> dict[str, str]:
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
        rev = revisions[0]
        wikitext = (
            rev.get("slots", {}).get("main", {}).get("*")
            or rev.get("*", "")
            or ""
        )
        result[title] = wikitext
    return result


# ── Main ──────────────────────────────────────────────────────────────────────

def scrape():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            progress = json.load(f)
        print(f"Resuming from checkpoint — {progress.get('pages_done', 0)} pages done")
    else:
        progress = {}

    all_chunks: list[dict] = []
    if os.path.exists(OUTPUT_FILE) and progress.get("pages_done", 0) > 0:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            all_chunks = json.load(f)
        print(f"Loaded {len(all_chunks)} existing chunks")

    titles      = get_all_titles(progress)
    done_titles = set(progress.get("done_titles", []))
    remaining   = [t for t in titles if t not in done_titles]
    print(f"\n{len(remaining)} pages left to process\n")

    pages_done    = progress.get("pages_done", 0)
    pages_skipped = 0
    chunk_id_base = len(all_chunks)

    for batch_start in range(0, len(remaining), BATCH_SIZE):
        batch_titles = remaining[batch_start : batch_start + BATCH_SIZE]

        try:
            pages = fetch_pages_batch(batch_titles)
        except Exception as e:
            print(f"\n  ERROR fetching batch at {batch_start}: {e}")
            time.sleep(10)
            continue

        for title, wikitext in pages.items():
            if should_skip(title, wikitext):
                pages_skipped += 1
                done_titles.add(title)
                continue

            clean = clean_wiki_text(wikitext)
            if len(clean.split()) < 30:
                pages_skipped += 1
                done_titles.add(title)
                continue

            text_chunks = chunk_text(title, clean)
            for j, chunk in enumerate(text_chunks):
                all_chunks.append({
                    "id"    : f"scp_{title}_{chunk_id_base + j}",
                    "text"  : chunk,
                    "source": title,
                    "anime" : "scp",
                })
            chunk_id_base += len(text_chunks)
            pages_done    += 1
            done_titles.add(title)

        print(
            f"  [{pages_done}/{len(titles)}] "
            f"+{len(batch_titles)} pages | "
            f"{len(all_chunks)} chunks | "
            f"skipped {pages_skipped}"
        )

        if pages_done % SAVE_EVERY == 0 or batch_start + BATCH_SIZE >= len(remaining):
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                json.dump(all_chunks, f, ensure_ascii=False, indent=2)
            progress["pages_done"]  = pages_done
            progress["done_titles"] = list(done_titles)
            with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
                json.dump(progress, f, ensure_ascii=False)
            print(f"  Checkpoint saved — {len(all_chunks)} chunks")

        time.sleep(REQUEST_DELAY)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

    print(f"\nDONE")
    print(f"  Pages processed : {pages_done}")
    print(f"  Pages skipped   : {pages_skipped}")
    print(f"  Total chunks    : {len(all_chunks)}")
    print(f"  Saved to        : {OUTPUT_FILE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape SCP Foundation Fandom wiki")
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE,
                        help=f"Words per chunk (default: {CHUNK_SIZE})")
    args = parser.parse_args()
    CHUNK_SIZE = args.chunk_size
    scrape()
