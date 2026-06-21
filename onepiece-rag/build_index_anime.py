"""
build_index_anime.py — index any anime's chunk JSON into its own ChromaDB collection.

Usage:
    python build_index_anime.py --anime naruto
    python build_index_anime.py --anime bleach
    python build_index_anime.py --anime aot

Input : {anime}_data.json
Output: {anime}_chroma_db/  (persistent ChromaDB collection named "{anime}")
"""

import argparse
import json
import os
import sys
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

import ollama
import chromadb

from config import EMBEDDING_MODEL, SUPPORTED_UNIVERSES

# ── Constants ─────────────────────────────────────────────────────────────────

BATCH_SIZE   = 100
MAX_WORKERS  = 4
MAX_RETRIES  = 3
RETRY_DELAY  = 1.0
RETRY_PASSES = 2

# ── Logger ────────────────────────────────────────────────────────────────────

def setup_logger(anime: str):
    log = logging.getLogger(f"indexer.{anime}")
    log.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(f"{anime}_index_log.txt", encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    log.addHandler(fh)
    log.addHandler(ch)
    return log

# ── Locks ─────────────────────────────────────────────────────────────────────

insert_lock = Lock()
retry_lock  = Lock()
retry_queue: list = []

def add_to_retry(chunk):
    with retry_lock:
        retry_queue.append(chunk)

# ── Embedding ─────────────────────────────────────────────────────────────────

def embed_single(chunk: dict, log) -> dict:
    chunk_id = str(chunk["id"])
    text     = chunk["text"]

    for attempt in range(MAX_RETRIES):
        try:
            resp = ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)
            return {
                "id"       : chunk_id,
                "embedding": resp["embedding"],
                "document" : text,
                "metadata" : {"source": chunk["source"], "anime": chunk.get("anime", "unknown")},
                "success"  : True,
            }
        except Exception as e:
            log.debug(f"Attempt {attempt+1}/{MAX_RETRIES} failed for {chunk_id}: {e}")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))

    add_to_retry(chunk)
    log.warning(f"Added to retry: {chunk_id}")
    return {"id": chunk_id, "success": False}

# ── Insert batch ──────────────────────────────────────────────────────────────

def insert_batch(collection, ids, embeddings, documents, metadatas, log) -> int:
    if not ids:
        return 0
    with insert_lock:
        try:
            collection.add(ids=ids, embeddings=embeddings,
                           documents=documents, metadatas=metadatas)
            return len(ids)
        except Exception as e:
            log.warning(f"add failed, trying upsert: {e}")
            try:
                collection.upsert(ids=ids, embeddings=embeddings,
                                  documents=documents, metadatas=metadatas)
                return len(ids)
            except Exception as e2:
                log.error(f"upsert also failed: {e2}")
                for i, cid in enumerate(ids):
                    add_to_retry({"id": cid, "text": documents[i],
                                  "source": metadatas[i]["source"],
                                  "anime" : metadatas[i].get("anime", "unknown")})
                return 0

# ── Rate tracker ──────────────────────────────────────────────────────────────

class RateTracker:
    def __init__(self, window=20):
        self.times  = []
        self.window = window
    def record(self):
        now = time.time()
        self.times = [t for t in self.times if now - t < self.window]
        self.times.append(now)
    def rate(self):
        if len(self.times) < 2:
            return 0
        return len(self.times) / (self.times[-1] - self.times[0] + 1e-9)

# ── Main ──────────────────────────────────────────────────────────────────────

def run_indexing(anime: str):
    data_file  = f"{anime}_data.json"
    chroma_dir = f"{anime}_chroma_db"
    log        = setup_logger(anime)

    # Load data
    if not os.path.exists(data_file):
        log.error(f"Data file not found: {data_file}")
        sys.exit(1)
    with open(data_file, "r", encoding="utf-8") as f:
        all_chunks = json.load(f)
    log.info(f"Loaded {len(all_chunks)} chunks from {data_file}")

    # Check Ollama
    try:
        ollama.embeddings(model=EMBEDDING_MODEL, prompt="test")
        log.info(f"Ollama OK — model: {EMBEDDING_MODEL}")
    except Exception as e:
        log.error(f"Ollama not reachable: {e}")
        sys.exit(1)

    # Setup ChromaDB
    client = chromadb.PersistentClient(path=chroma_dir)
    try:
        collection = client.get_collection(name=anime)
        existing   = collection.count()
        log.info(f"Existing collection: {existing} chunks")
    except Exception:
        collection = client.create_collection(
            name=anime,
            metadata={"hnsw:space": "cosine"}
        )
        log.info(f"Created new collection: {anime}")
        existing = 0

    # Filter already-indexed
    if existing > 0:
        existing_ids = set(collection.get(include=[])["ids"])
        chunks = [c for c in all_chunks if str(c["id"]) not in existing_ids]
        log.info(f"Skipping {len(all_chunks) - len(chunks)} already indexed")
    else:
        chunks = all_chunks

    if not chunks:
        log.info("All chunks already indexed.")
        return

    log.info(f"Indexing {len(chunks)} chunks with {MAX_WORKERS} workers...")

    rate    = RateTracker()
    indexed = 0
    failed  = 0

    ids_buf   = []
    emb_buf   = []
    doc_buf   = []
    meta_buf  = []

    def flush():
        nonlocal indexed
        n = insert_batch(collection, ids_buf, emb_buf, doc_buf, meta_buf, log)
        indexed += n
        ids_buf.clear(); emb_buf.clear(); doc_buf.clear(); meta_buf.clear()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(embed_single, c, log): c for c in chunks}
        done = 0
        for fut in as_completed(futures):
            done += 1
            result = fut.result()
            if result["success"]:
                rate.record()
                ids_buf.append(result["id"])
                emb_buf.append(result["embedding"])
                doc_buf.append(result["document"])
                meta_buf.append(result["metadata"])
                if len(ids_buf) >= BATCH_SIZE:
                    flush()
            else:
                failed += 1

            if done % 500 == 0:
                log.info(
                    f"Progress: {done}/{len(chunks)} "
                    f"| indexed: {indexed} "
                    f"| failed: {failed} "
                    f"| rate: {rate.rate():.1f}/s"
                )

    if ids_buf:
        flush()

    # Retry passes
    for pass_num in range(1, RETRY_PASSES + 1):
        if not retry_queue:
            break
        to_retry = list(retry_queue)
        retry_queue.clear()
        log.info(f"Retry pass {pass_num}: {len(to_retry)} chunks")
        for chunk in to_retry:
            result = embed_single(chunk, log)
            if result["success"]:
                ids_buf.append(result["id"])
                emb_buf.append(result["embedding"])
                doc_buf.append(result["document"])
                meta_buf.append(result["metadata"])
                if len(ids_buf) >= BATCH_SIZE:
                    flush()
        if ids_buf:
            flush()

    if retry_queue:
        retry_file = f"{anime}_failed_chunks.json"
        with open(retry_file, "w", encoding="utf-8") as f:
            json.dump(list(retry_queue), f, ensure_ascii=False, indent=2)
        log.warning(f"{len(retry_queue)} chunks still failed — saved to {retry_file}")

    final_count = collection.count()
    log.info("=" * 60)
    log.info(f"DONE  anime={anime}")
    log.info(f"  Indexed  : {indexed}")
    log.info(f"  Failed   : {len(retry_queue)}")
    log.info(f"  Total DB : {final_count}")
    log.info(f"  Chroma   : {chroma_dir}/")
    log.info("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Index anime chunks into ChromaDB")
    parser.add_argument(
        "--anime",
        choices=list(SUPPORTED_UNIVERSES.keys()),
        required=True,
        help="Which anime to index",
    )
    args = parser.parse_args()
    run_indexing(args.anime)
