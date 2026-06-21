import json
import os
import sys
import time
import argparse
import logging
import ollama
import chromadb

from config import (
    EMBEDDING_MODEL, CHROMA_DIR,
    COLLECTION_NAME, LOG_FILE, RETRY_FILE,
    SUPPORTED_UNIVERSES
)

# ─── Logger ────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
log = logging.getLogger("fix_failed")

# ─── Smart rechunk ─────────────────────────────────────────────────────────

def rechunk_smart(chunk, max_words=200, overlap=20):
    """
    Split oversized chunks into pieces well under
    the 512 token limit of nomic-embed-text.
    200 words ≈ 250 tokens — safe margin.
    Tries bullet-point splitting first, falls back
    to word-based splitting with overlap.
    """
    text    = chunk['text']
    source  = chunk['source']
    base_id = chunk['id']

    # Try splitting on bullet points first
    # These chunks are list-heavy (*)
    lines = [
        l.strip() for l in text.split('*')
        if l.strip() and len(l.strip().split()) > 5
    ]

    if len(lines) > 1:
        # Group lines into word-safe chunks
        sub_chunks = []
        buffer     = []
        buf_words  = 0

        for line in lines:
            words = line.split()
            if buf_words + len(words) > max_words:
                if buffer:
                    sub_chunks.append({
                        "id"    : f"{base_id}_fix_{len(sub_chunks)}",
                        "text"  : f"{source}: " + " | ".join(buffer),
                        "source": source
                    })
                buffer    = [line]
                buf_words = len(words)
            else:
                buffer.append(line)
                buf_words += len(words)

        if buffer:
            sub_chunks.append({
                "id"    : f"{base_id}_fix_{len(sub_chunks)}",
                "text"  : f"{source}: " + " | ".join(buffer),
                "source": source
            })

        return sub_chunks

    else:
        # Fall back to word-based splitting with overlap
        words      = text.split()
        sub_chunks = []
        i          = 0

        while i < len(words):
            piece = ' '.join(words[i:i + max_words])
            sub_chunks.append({
                "id"    : f"{base_id}_fix_{len(sub_chunks)}",
                "text"  : piece,
                "source": source
            })
            i += max_words - overlap

        return sub_chunks

# ─── Embed and insert ──────────────────────────────────────────────────────

def embed_and_insert(collection, chunk, retries=3):
    text   = chunk['text']
    tokens = int(len(text) / 4)

    log.debug(f"  Embedding: {chunk['id']} "
              f"({len(text.split())} words, ~{tokens} tokens)")

    # If still too large — split recursively, never skip
    if tokens > 500:
        log.warning(f"  Still too large (~{tokens} tokens) "
                    f"— splitting further")
        words = text.split()
        mid   = len(words) // 2

        first_half = {
            "id"    : chunk['id'] + "_a",
            "text"  : ' '.join(words[:mid]),
            "source": chunk['source']
        }
        second_half = {
            "id"    : chunk['id'] + "_b",
            "text"  : ' '.join(words[mid:]),
            "source": chunk['source']
        }

        result_a = embed_and_insert(collection, first_half, retries)
        result_b = embed_and_insert(collection, second_half, retries)
        return result_a and result_b

    # Embed and insert
    for attempt in range(retries):
        try:
            response = ollama.embeddings(
                model=EMBEDDING_MODEL,
                prompt=text
            )

            try:
                collection.add(
                    ids       =[str(chunk['id'])],
                    embeddings=[response['embedding']],
                    documents =[text],
                    metadatas =[{"source": chunk['source']}]
                )
            except Exception:
                # Handle duplicate ID via upsert
                collection.upsert(
                    ids       =[str(chunk['id'])],
                    embeddings=[response['embedding']],
                    documents =[text],
                    metadatas =[{"source": chunk['source']}]
                )

            return True

        except Exception as e:
            log.warning(f"  Attempt {attempt+1}/{retries} failed: {e}")
            if attempt < retries - 1:
                time.sleep(1 * (attempt + 1))  # backoff

    return False

# ─── Main ──────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Re-embed failed chunks")
    parser.add_argument(
        "--anime",
        choices=list(SUPPORTED_UNIVERSES.keys()),
        default="onepiece",
        help="Which anime's failed chunks to fix"
    )
    args = parser.parse_args()

    universe   = SUPPORTED_UNIVERSES[args.anime]
    chroma_dir = universe["chroma_dir"]
    collection_name = universe["collection"]
    retry_file = f"{args.anime}_failed_chunks.json"

    log.info("=" * 55)
    log.info(f"Fix Failed Chunks — {universe['display_name']}")
    log.info(f"Embedding model : {EMBEDDING_MODEL}")
    log.info(f"ChromaDB path   : {chroma_dir}")
    log.info(f"Retry file      : {retry_file}")
    log.info("=" * 55)

    # Load failed chunks
    if not os.path.exists(retry_file):
        log.info(f"No {retry_file} found — nothing to fix!")
        return

    with open(retry_file, 'r', encoding='utf-8') as f:
        failed = json.load(f)

    log.info(f"Failed chunks loaded: {len(failed)}\n")

    # Setup ChromaDB
    client     = chromadb.PersistentClient(path=chroma_dir)
    collection = client.get_collection(name=collection_name)
    log.info(f"ChromaDB loaded : {collection.count()} chunks\n")

    success      = 0
    still_failed = []
    total_added  = 0

    for chunk in failed:
        words  = len(chunk['text'].split())
        tokens = int(len(chunk['text']) / 4)

        log.info(f"Processing : {chunk['source']}")
        log.info(f"Original   : {words} words | ~{tokens} tokens")

        # Smart rechunk into smaller pieces
        sub_chunks = rechunk_smart(chunk, max_words=200, overlap=20)
        log.info(f"Split into : {len(sub_chunks)} sub-chunks")

        chunk_success = True
        chunk_added   = 0

        for sub in sub_chunks:
            sub_words  = len(sub['text'].split())
            sub_tokens = int(len(sub['text']) / 4)

            log.info(f"  → {sub['id']} | "
                     f"{sub_words} words | ~{sub_tokens} tokens")

            result = embed_and_insert(collection, sub)

            if result:
                log.info(f"  ✅ Indexed : {sub['id']}")
                chunk_added += 1
            else:
                log.warning(f"  ❌ Failed  : {sub['id']}")
                chunk_success = False

        total_added += chunk_added

        if chunk_success:
            success += 1
            log.info(
                f"✅ {chunk['source']} — "
                f"all {chunk_added} sub-chunks indexed\n"
            )
        else:
            still_failed.append(chunk)
            log.warning(
                f"⚠️  {chunk['source']} — "
                f"partially indexed ({chunk_added}/{len(sub_chunks)})\n"
            )

    # ── Final report ───────────────────────────────────────────────────────
    log.info("=" * 55)
    log.info("Final Summary")
    log.info(f"Chunks processed  : {len(failed)}")
    log.info(f"Fully recovered   : {success}/{len(failed)}")
    log.info(f"Sub-chunks added  : {total_added}")
    log.info(f"Still failing     : {len(still_failed)}")
    log.info(f"Total in ChromaDB : {collection.count()}")
    log.info("=" * 55)

    # Update retry file
    if still_failed:
        with open(retry_file, 'w', encoding='utf-8') as f:
            json.dump(still_failed, f, ensure_ascii=False, indent=2)
        log.warning(f"Remaining failures saved to {retry_file}")
        log.warning(f"Re-run: python fix_failed.py --anime {args.anime}")
    else:
        os.remove(retry_file)
        log.info("All chunks recovered! Retry file cleared.")
        log.info(f"Run: python server.py")

if __name__ == "__main__":
    main()