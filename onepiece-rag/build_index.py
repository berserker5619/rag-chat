import json
import os
import time
import sys
import logging
from collections import deque
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

import ollama
import chromadb

from config import (
    EMBEDDING_MODEL, CHROMA_DIR,
    COLLECTION_NAME, LOG_FILE, RETRY_FILE
)

# ─── Constants ─────────────────────────────────────────────────────────────

DATA_FILE      = "onepiece_data.json"
PROGRESS_FILE  = "index_progress.json"
BATCH_SIZE     = 100
SAVE_EVERY     = 500
REPORT_EVERY   = 100
RATE_WINDOW    = 20
MAX_WORKERS    = 4
MAX_RETRIES    = 3
RETRY_DELAY    = 1.0       # seconds between retries
RETRY_PASSES   = 2         # how many retry passes after main run

# ─── Logger setup ──────────────────────────────────────────────────────────

def setup_logger():
    logger    = logging.getLogger("indexer")
    logger.setLevel(logging.DEBUG)
    formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler = logging.FileHandler(LOG_FILE, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger

log = setup_logger()

# ─── Locks ─────────────────────────────────────────────────────────────────

insert_lock   = Lock()
progress_lock = Lock()
retry_lock    = Lock()

# ─── Retry queue ───────────────────────────────────────────────────────────

retry_queue = []

def add_to_retry(chunk):
    with retry_lock:
        retry_queue.append(chunk)

def load_retry_file():
    if os.path.exists(RETRY_FILE):
        with open(RETRY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        log.info(f"Loaded {len(data)} chunks from retry file")
        return data
    return []

def save_retry_file(chunks):
    with open(RETRY_FILE, 'w', encoding='utf-8') as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)
    log.info(f"Saved {len(chunks)} failed chunks to {RETRY_FILE}")

def clear_retry_file():
    if os.path.exists(RETRY_FILE):
        os.remove(RETRY_FILE)
        log.info("Retry file cleared — all chunks indexed successfully")

# ─── Rolling rate tracker ──────────────────────────────────────────────────

class RateTracker:
    def __init__(self, window=RATE_WINDOW):
        self.times  = deque(maxlen=window)
        self.counts = deque(maxlen=window)
        self.lock   = Lock()

    def record(self, count):
        with self.lock:
            self.times.append(time.time())
            self.counts.append(count)

    def rate(self):
        with self.lock:
            if len(self.times) < 2:
                return 0
            elapsed = self.times[-1] - self.times[0]
            total   = sum(self.counts)
            return total / elapsed if elapsed > 0 else 0

    def eta(self, remaining):
        r = self.rate()
        if r <= 0:
            return "calculating..."
        seconds = remaining / r
        hours   = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m"

# ─── Preflight ─────────────────────────────────────────────────────────────

def preflight():
    log.info("Running preflight checks...")
    if not os.path.exists(DATA_FILE):
        log.error(f"{DATA_FILE} not found — run parse_xml.py first")
        sys.exit(1)
    log.info(f"Data file found     : {DATA_FILE}")
    try:
        ollama.embeddings(model=EMBEDDING_MODEL, prompt="test")
        log.info(f"Ollama ready        : {EMBEDDING_MODEL}")
    except Exception as e:
        log.error(f"Ollama not running  : {e}")
        sys.exit(1)
    os.makedirs(CHROMA_DIR, exist_ok=True)
    log.info(f"ChromaDB ready      : {CHROMA_DIR}")
    log.info(f"Parallel workers    : {MAX_WORKERS}")
    log.info(f"Retry passes        : {RETRY_PASSES}")

# ─── Load data ─────────────────────────────────────────────────────────────

def load_data():
    log.info(f"Loading {DATA_FILE}...")
    with open(DATA_FILE, 'r', encoding='utf-8') as f:
        chunks = json.load(f)
    log.info(f"Total chunks        : {len(chunks)}")
    return chunks

# ─── Setup ChromaDB ────────────────────────────────────────────────────────

def setup_chroma():
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    try:
        collection = client.get_collection(name=COLLECTION_NAME)
        count      = collection.count()
        log.info(f"Existing collection : {count} chunks indexed")
    except Exception:
        collection = client.create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"}
        )
        log.info("Created new collection")
    return client, collection

# ─── Progress ──────────────────────────────────────────────────────────────

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            p = json.load(f)
        log.info(f"Resuming from chunk : {p['indexed']}")
        return p
    return {"indexed": 0}

def save_progress(indexed):
    with progress_lock:
        with open(PROGRESS_FILE, 'w') as f:
            json.dump({"indexed": indexed}, f)
    log.debug(f"Progress saved: {indexed}")

# ─── Get indexed IDs ───────────────────────────────────────────────────────

def get_indexed_ids(collection):
    log.info("Fetching existing IDs from ChromaDB...")
    try:
        result = collection.get(include=[])
        ids    = set(result['ids'])
        log.info(f"Existing IDs found  : {len(ids)}")
        return ids
    except Exception as e:
        log.warning(f"Could not fetch IDs : {e}")
        return set()

# ─── Embed single chunk ────────────────────────────────────────────────────

def embed_single(chunk, retries=MAX_RETRIES):
    chunk_id = str(chunk['id'])
    text     = chunk['text']

    for attempt in range(retries):
        try:
            response = ollama.embeddings(
                model=EMBEDDING_MODEL,
                prompt=text
            )
            return {
                "id"       : chunk_id,
                "embedding": response['embedding'],
                "document" : text,
                "metadata" : {"source": chunk['source']},
                "success"  : True
            }
        except Exception as e:
            log.debug(f"Attempt {attempt+1}/{retries} failed "
                      f"for {chunk_id}: {e}")
            if attempt < retries - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))  # backoff

    # All retries exhausted — add to retry queue
    add_to_retry(chunk)
    log.warning(f"Added to retry queue: {chunk_id} | {chunk['source']}")
    return {"id": chunk_id, "success": False}

# ─── Parallel embed batch ──────────────────────────────────────────────────

def embed_batch_parallel(chunks):
    ids        = []
    embeddings = []
    documents  = []
    metadatas  = []
    failed     = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(embed_single, chunk): chunk
            for chunk in chunks
        }
        for future in as_completed(futures):
            result = future.result()
            if result['success']:
                ids.append(result['id'])
                embeddings.append(result['embedding'])
                documents.append(result['document'])
                metadatas.append(result['metadata'])
            else:
                failed += 1

    return ids, embeddings, documents, metadatas, failed

# ─── Insert batch ──────────────────────────────────────────────────────────

def insert_batch(collection, ids, embeddings, documents, metadatas):
    if not ids:
        return 0
    with insert_lock:
        try:
            collection.add(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas
            )
            log.debug(f"Inserted {len(ids)} chunks")
            return len(ids)
        except Exception as e:
            log.warning(f"Add failed, trying upsert: {e}")
            try:
                collection.upsert(
                    ids=ids,
                    embeddings=embeddings,
                    documents=documents,
                    metadatas=metadatas
                )
                log.debug(f"Upserted {len(ids)} chunks")
                return len(ids)
            except Exception as e2:
                log.error(f"Insert and upsert failed: {e2}")
                # Add all back to retry queue
                for i, chunk_id in enumerate(ids):
                    add_to_retry({
                        "id"    : chunk_id,
                        "text"  : documents[i],
                        "source": metadatas[i]['source']
                    })
                return 0

# ─── Run retry passes ──────────────────────────────────────────────────────

def run_retry_passes(collection):
    # Combine in-memory queue with any saved retry file
    pending = retry_queue.copy()
    pending.extend(load_retry_file())

    # Deduplicate by ID
    seen    = set()
    unique  = []
    for chunk in pending:
        cid = str(chunk['id'])
        if cid not in seen:
            seen.add(cid)
            unique.append(chunk)

    if not unique:
        log.info("No chunks to retry — perfect run!")
        clear_retry_file()
        return 0

    log.info(f"Starting retry passes: {len(unique)} chunks | "
             f"{RETRY_PASSES} passes")

    still_failed = unique
    total_recovered = 0

    for pass_num in range(1, RETRY_PASSES + 1):
        if not still_failed:
            break

        log.info(f"Retry pass {pass_num}/{RETRY_PASSES} — "
                 f"{len(still_failed)} chunks")

        # Clear retry queue for this pass
        with retry_lock:
            retry_queue.clear()

        recovered   = []
        pass_failed = 0

        for i in range(0, len(still_failed), BATCH_SIZE):
            batch = still_failed[i:i + BATCH_SIZE]
            ids, embeddings, documents, metadatas, failed = \
                embed_batch_parallel(batch)

            inserted = insert_batch(
                collection, ids, embeddings, documents, metadatas
            )

            recovered.append(inserted)
            pass_failed += failed

            log.info(f"  Retry [{i+len(batch)}/{len(still_failed)}] "
                     f"recovered: {inserted} | failed: {failed}")

        total_recovered += sum(recovered)

        # Next pass only retries what's still in queue
        with retry_lock:
            still_failed = retry_queue.copy()

        log.info(f"Pass {pass_num} complete — "
                 f"recovered: {sum(recovered)} | "
                 f"still failing: {len(still_failed)}")

        if still_failed and pass_num < RETRY_PASSES:
            wait = 5 * pass_num
            log.info(f"Waiting {wait}s before next retry pass...")
            time.sleep(wait)

    # Save permanently failed chunks
    if still_failed:
        save_retry_file(still_failed)
        log.warning(f"{len(still_failed)} chunks permanently failed — "
                    f"saved to {RETRY_FILE}")
        log.warning("Re-run script to retry these chunks")
    else:
        clear_retry_file()
        log.info("All retries successful!")

    return total_recovered

# ─── Validate index ────────────────────────────────────────────────────────

def validate_index(collection):
    log.info("Validating index...")
    test_questions = [
        "Who is Luffy?",
        "What are Devil Fruits?",
        "Who are the Yonko?",
        "What is the Grand Line?",
        "Who is the strongest swordsman?"
    ]
    passed = 0
    for q in test_questions:
        try:
            response = ollama.embeddings(
                model=EMBEDDING_MODEL, prompt=q
            )
            results = collection.query(
                query_embeddings=[response['embedding']],
                n_results=1
            )
            if results['documents'][0]:
                log.info(f"✅ '{q}'")
                log.debug(f"   → {results['documents'][0][0][:80]}...")
                passed += 1
            else:
                log.warning(f"❌ '{q}' → no results")
        except Exception as e:
            log.error(f"❌ '{q}' → {e}")
    log.info(f"Validation: {passed}/{len(test_questions)} passed")
    return passed == len(test_questions)

# ─── Main ──────────────────────────────────────────────────────────────────

def main():
    session_start = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    log.info("=" * 55)
    log.info("🏴‍☠️  One Piece RAG — Parallel Index Builder")
    log.info(f"Session start   : {session_start}")
    log.info(f"Embedding model : {EMBEDDING_MODEL}")
    log.info(f"ChromaDB path   : {CHROMA_DIR}")
    log.info(f"Batch size      : {BATCH_SIZE}")
    log.info(f"Workers         : {MAX_WORKERS}")
    log.info(f"Retry passes    : {RETRY_PASSES}")
    log.info(f"Log file        : {LOG_FILE}")
    log.info("=" * 55)

    preflight()

    all_chunks         = load_data()
    client, collection = setup_chroma()
    progress           = load_progress()
    indexed_ids        = get_indexed_ids(collection)

    # Also skip any chunks already in retry file
    retry_ids = {
        str(c['id']) for c in load_retry_file()
    }

    remaining = [
        c for c in all_chunks[progress['indexed']:]
        if str(c['id']) not in indexed_ids
        and str(c['id']) not in retry_ids
    ]

    total     = len(all_chunks)
    start_pos = progress['indexed']

    if not remaining and not retry_ids:
        log.info("Already fully indexed!")
        validate_index(collection)
        return

    log.info(f"Chunks to index  : {len(remaining)}")
    log.info(f"Already indexed  : {len(indexed_ids)}")
    log.info(f"In retry file    : {len(retry_ids)}")
    log.info(f"Starting position: {start_pos}")
    log.info(
        f"Estimated time   : "
        f"~{len(remaining) / (MAX_WORKERS * 1.5) / 3600:.1f} hours"
    )

    tracker      = RateTracker()
    total_done   = start_pos
    total_failed = 0
    session_done = 0

    try:
        for i in range(0, len(remaining), BATCH_SIZE):
            batch = remaining[i:i + BATCH_SIZE]

            ids, embeddings, documents, metadatas, failed = \
                embed_batch_parallel(batch)

            inserted = insert_batch(
                collection, ids, embeddings, documents, metadatas
            )

            total_done   += len(batch)
            session_done += inserted
            total_failed += failed
            tracker.record(inserted)

            if session_done % SAVE_EVERY == 0:
                save_progress(total_done)

            if (i + BATCH_SIZE) % REPORT_EVERY == 0:
                remaining_count = total - total_done
                log.info(
                    f"[{total_done}/{total}] "
                    f"{(total_done/total)*100:.1f}% | "
                    f"Rate: {tracker.rate():.1f}/sec | "
                    f"ETA: {tracker.eta(remaining_count)} | "
                    f"Failed: {total_failed}"
                )

    except KeyboardInterrupt:
        log.warning("Stopped by user — saving progress...")

    finally:
        save_progress(total_done)

        # ── Run retry passes ───────────────────────────────────────
        recovered = run_retry_passes(collection)

        final_count = collection.count()

        log.info("=" * 55)
        log.info("Final Summary")
        log.info(f"Indexed this session : {session_done}")
        log.info(f"Recovered via retry  : {recovered}")
        log.info(f"Total in ChromaDB    : {final_count}")
        log.info(f"Permanently failed   : {total_failed - recovered}")
        log.info(f"Progress saved       : {PROGRESS_FILE}")
        log.info("=" * 55)

        if total_done >= total:
            validate_index(collection)
            log.info("🏴‍☠️  Complete! Run: python rag.py")
        else:
            log.info(f"{total - total_done} chunks remaining")
            log.info("Resume: python build_index.py")

if __name__ == "__main__":
    main()