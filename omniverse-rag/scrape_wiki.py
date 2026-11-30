"""
Full-wiki, resumable, continuity-aware Fandom scraper for Omniverse.

Usage:
  python scrape_wiki.py --universe starwars            # full wiki (resumable!)
  python scrape_wiki.py --universe marvel              # full wiki
  python scrape_wiki.py --universe dc                  # full wiki
  python scrape_wiki.py --universe starwars --limit 500 --fresh

Features:
  - `--limit 0` (default): scrapes the entire wiki until completion.
  - Checkpoints every 250 pages to `{universe}_scrape_progress.json` and appends
    chunks to `{universe}_chunks.jsonl` so you can stop/restart anytime with zero
    data loss. Builds final `{universe}_data.json` on completion.
  - Exponential backoff retries on 429 / 5xx / network timeouts.
  - Live terminal progress bar + SSE browser dashboard at http://127.0.0.1:8090.
"""

import os
import re
import json
import time
import argparse
import requests

from config import SUPPORTED_UNIVERSES, CHUNK_SIZE
from continuity import infer_continuity_from_title
from progress_ui import ProgressTracker

BATCH_SIZE    = 50     # MediaWiki max titles per API request
SAVE_EVERY    = 250    # checkpoint frequency (pages)
REQUEST_DELAY = 0.35   # polite delay between batches
MAX_RETRIES   = 5

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Omniverse-Bot/1.0 (educational project)"
})


def _get_json(url: str, params: dict, timeout: int = 30) -> dict:
    for attempt in range(MAX_RETRIES):
        try:
            resp = SESSION.get(url, params=params, timeout=timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                wait = min(30.0, 2.0 ** (attempt + 1))
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception:
            if attempt == MAX_RETRIES - 1:
                raise
            time.sleep(min(30.0, 2.0 ** (attempt + 1)))
    return {}


# Skip pure infobox/layout metadata keys; keep ALL prose fields (characters,
# comic issues like Synopsis1/StoryTitle1, locations, teams, items, events).
_SKIP_TEMPLATE_KEYS = {
    "image", "imagesize", "imagetext", "image2", "image2size", "image2text",
    "nameref", "charref", "currentaliasref", "realnameref", "affiliationref",
    "relativesref", "baseofoperationsref", "identityref", "citizenshipref",
    "maritalstatusref", "occupationref", "educationref", "originref",
    "gallery", "sort", "sortkey", "template", "color", "header", "body",
    "quotation", "speaker", "source", "ref", "mainimage", "logo", "flag",
}

_DATABASE_TEMPLATE = re.compile(r"\{\{\s*(?:Marvel|DC)\s+Database\s*:", re.I)


def _unwrap_database_templates(text: str) -> str:
    """
    Marvel & DC Fandom wikis wrap entire articles inside `{{Marvel Database:...}}`
    or `{{DC Database:...}}` templates. Walk brace depth so top-level `| Field = ...`
    parameters are extracted cleanly without getting cut off by nested templates.
    """
    m = _DATABASE_TEMPLATE.search(text)
    if not m:
        return text

    start = m.start()
    depth = 0
    bracket_depth = 0
    params: list[str] = []
    buf_start = -1
    i = start
    n = len(text)
    end = n

    while i < n:
        pair = text[i : i + 2]
        if pair == "{{":
            depth += 1
            i += 2
            continue
        if pair == "}}":
            depth -= 1
            if depth == 0:
                if buf_start != -1:
                    params.append(text[buf_start:i])
                end = i + 2
                break
            i += 2
            continue
        if pair == "[[":
            bracket_depth += 1
            i += 2
            continue
        if pair == "]]":
            bracket_depth = max(0, bracket_depth - 1)
            i += 2
            continue
        if depth == 1 and bracket_depth == 0 and text[i] == "|":
            if buf_start != -1:
                params.append(text[buf_start:i])
            buf_start = i + 1
        i += 1

    sections: list[str] = []
    for p in params:
        if "=" not in p:
            continue
        key, val = p.split("=", 1)
        key_clean = key.strip()
        k_low = key_clean.lower()
        if not key_clean or k_low in _SKIP_TEMPLATE_KEYS or k_low.endswith(("ref", "image", "size", "link")):
            continue
        val_clean = val.strip()
        if len(val_clean) >= 12:
            sections.append(f"{key_clean}\n\n{val_clean}")

    # Preserve any prose outside the template (before/after) too
    outside = (text[:start] + "\n\n" + text[end:]).strip()
    if sections:
        return "\n\n".join(sections) + ("\n\n" + outside if outside else "")
    return text


def _clean_wikitext(text: str) -> str:
    text = _unwrap_database_templates(text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*/>", "", text)

    guard = 0
    while "{{" in text and guard < 2000:
        guard += 1
        start = text.find("{{")
        depth = 0
        end = -1
        for i in range(start, len(text)):
            if text[i : i + 2] == "{{":
                depth += 1
            elif text[i : i + 2] == "}}":
                depth -= 1
                if depth == 0:
                    end = i + 2
                    break
        if end == -1:
            text = text[:start]
            break
        text = text[:start] + " " + text[end:]

    text = re.sub(r"\[\[(?:File|Image|Category):[^\]]*\]\]", "", text, flags=re.I)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]+(?:\s([^\]]+))?\]", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"={2,}(.+?)={2,}", r"\n\n\1\n\n", text)
    text = re.sub(r"'{2,}", "", text)
    text = re.sub(r"^\s*[|!].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\{[|].*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[|]\}.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _detect_wikitext_continuity(title: str, raw_wikitext: str, universe: str) -> str:
    head = raw_wikitext[:600].lower()
    if universe == "starwars":
        if "/legends" in title.lower() or "|leg" in head or "{{legends" in head or "category:legends" in raw_wikitext.lower():
            return "legends"
        return "canon"
    if universe == "marvel":
        if "earth-199999" in head or "(earth-199999)" in title.lower():
            return "mcu"
        if "earth-1610" in head or "(earth-1610)" in title.lower():
            return "ultimate"
        return infer_continuity_from_title(title, universe)
    if universe == "dc":
        t_low = title.lower()
        if "(prime earth)" in t_low or "(new earth)" in t_low:
            return "prime-earth"
        if re.search(r"\((earth-[^)]+|injustice|dc extended universe|dceu|flashpoint|arrowverse|dark knight|dca?u)[^)]*\)", t_low):
            return "elseworlds"
        return infer_continuity_from_title(title, universe)
    return infer_continuity_from_title(title, universe)


def _chunk_words(title: str, text: str, size: int = CHUNK_SIZE, overlap: int = 50) -> list[str]:
    words = text.split()
    if len(words) < 25:
        return []
    if len(words) <= size:
        return [f"{title}: {text}"]
    out: list[str] = []
    step = max(1, size - overlap)
    for start in range(0, len(words), step):
        seg = " ".join(words[start : start + size])
        if len(seg.split()) >= 25:
            out.append(f"{title}: {seg}")
    return out


_SKIP_SUFFIXES = ("/gallery", "/quotes", "/appearances", "/trivia", "/behind the scenes", "(disambiguation)")
_SKIP_PREFIXES = ("list of ", "timeline of ", "category:", "template:")


def _is_junk_title(title: str) -> bool:
    low = title.lower().strip()
    return low.endswith(_SKIP_SUFFIXES) or low.startswith(_SKIP_PREFIXES)


def fetch_titles(domain: str, limit: int = 0, apfrom: str = "",
                 tracker: ProgressTracker | None = None) -> list[str]:
    """Fetch all non-redirect main-namespace titles (limit=0 means entire wiki)."""
    url = f"https://{domain}/api.php"
    titles: list[str] = []
    apcontinue: str | None = apfrom

    while limit == 0 or len(titles) < limit:
        batch_lim = 500 if limit == 0 else min(500, limit - len(titles))
        params: dict = {
            "action"       : "query",
            "list"         : "allpages",
            "apnamespace"  : 0,
            "apfilterredir": "nonredirects",
            "aplimit"      : batch_lim,
            "format"       : "json",
        }
        if apcontinue:
            params["apcontinue"] = apcontinue
        resp = _get_json(url, params=params, timeout=25)
        pages = resp.get("query", {}).get("allpages", [])
        titles.extend(p["title"] for p in pages if not _is_junk_title(p["title"]))
        if tracker:
            goal = f"/{limit}" if limit > 0 else " (full wiki)"
            tracker.update(current=f"Discovering titles: {len(titles)}{goal}...")
        apcontinue = resp.get("continue", {}).get("apcontinue")
        if not apcontinue:
            break
        time.sleep(0.2)
    return titles if limit == 0 else titles[:limit]


def fetch_revisions(domain: str, batch: list[str]) -> list[tuple[str, str]]:
    url = f"https://{domain}/api.php"
    params = {
        "action"       : "query",
        "prop"         : "revisions",
        "rvprop"       : "content",
        "rvslots"      : "main",
        "redirects"    : 1,
        "titles"       : "|".join(batch),
        "format"       : "json",
        "formatversion": 2,
    }
    resp = _get_json(url, params=params, timeout=35)
    pages = resp.get("query", {}).get("pages", [])
    out: list[tuple[str, str]] = []
    for p in pages:
        if p.get("missing"):
            continue
        title = p.get("title", "")
        revs = p.get("revisions") or []
        if not revs:
            continue
        raw = revs[0].get("slots", {}).get("main", {}).get("content", "")
        if title and raw and not raw.lstrip().lower().startswith("#redirect"):
            out.append((title, raw))
    return out


def scrape(universe: str, limit: int = 0, apfrom: str = "",
           fresh: bool = False, web: bool = True, port: int = 8090) -> None:
    cfg        = SUPPORTED_UNIVERSES[universe]
    domain     = cfg["wiki_domain"]
    out_file   = cfg["data_file"]
    prog_file  = f"{universe}_scrape_progress.json"
    jsonl_file = f"{universe}_chunks.jsonl"
    titles_file = f"{universe}_titles.json"

    if fresh:
        for f in (prog_file, jsonl_file, titles_file):
            if os.path.exists(f):
                os.remove(f)

    tracker = ProgressTracker("scrape", universe, total=limit, web=web, port=port)
    try:
        # Load or discover titles
        start_idx = 0
        cid = 0
        if not fresh and os.path.exists(titles_file) and os.path.exists(prog_file):
            with open(titles_file, "r", encoding="utf-8") as f:
                titles = json.load(f)
            with open(prog_file, "r", encoding="utf-8") as f:
                prog = json.load(f)
            start_idx = prog.get("next_index", 0)
            cid       = prog.get("next_cid", 0)
            tracker.set_total(len(titles), current=f"Resuming at page {start_idx}/{len(titles)}")
            tracker.update(
                completed_delta=start_idx,
                chunks_delta=cid,
                log_tag="resume",
                log_msg=f"Resumed from page {start_idx}/{len(titles)} ({cid} chunks)",
            )
            for k, v in prog.get("continuities", {}).items():
                tracker.continuities[k] = v
        else:
            titles = fetch_titles(domain, limit=limit, apfrom=apfrom, tracker=tracker)
            with open(titles_file, "w", encoding="utf-8") as f:
                json.dump(titles, f, ensure_ascii=False)
            tracker.set_total(len(titles), current=f"Scraping {len(titles)} pages from {domain}")

        pending_lines: list[str] = []
        pages_since_save = 0

        def _flush_checkpoint(next_i: int) -> None:
            nonlocal pending_lines, pages_since_save
            if pending_lines:
                with open(jsonl_file, "a", encoding="utf-8") as jf:
                    jf.writelines(pending_lines)
                pending_lines = []
            with open(prog_file, "w", encoding="utf-8") as pf:
                json.dump({
                    "next_index"  : next_i,
                    "next_cid"    : cid,
                    "total_titles": len(titles),
                    "continuities": dict(tracker.continuities),
                }, pf, indent=2)
            pages_since_save = 0

        for i in range(start_idx, len(titles), BATCH_SIZE):
            batch = titles[i : i + BATCH_SIZE]
            try:
                pages = fetch_revisions(domain, batch)
            except Exception as e:
                tracker.update(
                    completed_delta=len(batch),
                    current=f"Batch {i} failed",
                    log_tag="error",
                    log_msg=f"Batch {i} failed: {e}",
                    error=True,
                )
                pages_since_save += len(batch)
                if pages_since_save >= SAVE_EVERY:
                    _flush_checkpoint(i + len(batch))
                continue

            page_map = {t: raw for t, raw in pages}
            for title in batch:
                raw = page_map.get(title)
                if not raw:
                    tracker.update(completed_delta=1, current=title)
                    continue
                continuity = _detect_wikitext_continuity(title, raw, universe)
                cleaned = _clean_wikitext(raw)
                pieces = _chunk_words(title, cleaned)
                for piece in pieces:
                    rec = {
                        "id"        : f"{universe}_{cid}",
                        "source"    : title,
                        "universe"  : universe,
                        "continuity": continuity,
                        "text"      : piece,
                    }
                    pending_lines.append(json.dumps(rec, ensure_ascii=False) + "\n")
                    cid += 1
                tracker.update(
                    completed_delta=1,
                    chunks_delta=len(pieces),
                    continuity=continuity if pieces else None,
                    current=title,
                    log_tag=continuity,
                    log_msg=f"{title} (+{len(pieces)} chunks)" if pieces else None,
                )

            pages_since_save += len(batch)
            if pages_since_save >= SAVE_EVERY:
                _flush_checkpoint(i + len(batch))
            time.sleep(REQUEST_DELAY)

        _flush_checkpoint(len(titles))

        # Assemble final JSON file from JSONL
        tracker.update(current=f"Writing {out_file} ({cid} chunks)...")
        all_chunks: list[dict] = []
        if os.path.exists(jsonl_file):
            with open(jsonl_file, "r", encoding="utf-8") as jf:
                for line in jf:
                    if line.strip():
                        all_chunks.append(json.loads(line))
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(all_chunks, f, ensure_ascii=False)

        tracker.finish(f"Saved {len(all_chunks)} chunks -> {out_file}")
    finally:
        tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape Fandom wikis for Omniverse")
    parser.add_argument("--universe", required=True, choices=list(SUPPORTED_UNIVERSES.keys()))
    parser.add_argument("--limit", type=int, default=0, help="Max pages (0 = full wiki)")
    parser.add_argument("--apfrom", default="", help="Start alphabetical title (default: '' = very start including 0-9)")
    parser.add_argument("--fresh", action="store_true", help="Ignore existing checkpoint and start over")
    parser.add_argument("--port", type=int, default=8090, help="Live web dashboard port")
    parser.add_argument("--no-web", action="store_true", help="Disable browser progress dashboard")
    args = parser.parse_args()
    scrape(args.universe, limit=args.limit, apfrom=args.apfrom,
           fresh=args.fresh, web=not args.no_web, port=args.port)
