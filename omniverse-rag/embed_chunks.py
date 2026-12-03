"""
Resumable batch embedder for Omniverse PostgreSQL + pgvector.

Queries `WHERE embedding IS NULL`, calls Ollama's batch `ollama.embed(...)` API
(4-8x faster than 1-by-1), and writes 768-dim vectors back to Postgres.
Stop/restart anytime — `WHERE embedding IS NULL` IS the checkpoint.

Usage:
  python embed_chunks.py --universe starwars
  python embed_chunks.py --universe marvel --batch 64 --port 8094
  python embed_chunks.py --universe all --no-web
"""

import argparse
from typing import Optional

import ollama
import psycopg
from pgvector.psycopg import register_vector

from config import DATABASE_URL, EMBEDDING_MODEL, SUPPORTED_UNIVERSES
from progress_ui import ProgressTracker


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Use Ollama's batch embed endpoint (falls back to 1-by-1 on older Ollama)."""
    if hasattr(ollama, "embed"):
        resp = ollama.embed(model=EMBEDDING_MODEL, input=texts)
        return resp["embeddings"]
    return [ollama.embeddings(model=EMBEDDING_MODEL, prompt=t)["embedding"] for t in texts]


def fetch_unembedded(
    cur,
    uni_filter: Optional[str],
    batch_size: int,
    failed_ids: set[str],
) -> list[tuple]:
    """Fetch next batch of unembedded chunks, excluding permanently failing IDs."""
    where_parts = ["embedding IS NULL"]
    params: list = []
    if uni_filter:
        where_parts.append("universe = %s")
        params.append(uni_filter)
    if failed_ids:
        where_parts.append("id != ALL(%s)")
        params.append(list(failed_ids))
    params.append(batch_size)
    cur.execute(
        f"SELECT id, source, continuity, text FROM chunks WHERE {' AND '.join(where_parts)} LIMIT %s",
        params,
    )
    return cur.fetchall()


def run_embed(universe: str = "all", batch_size: int = 64, web: bool = True, port: int = 8094) -> int:
    uni_filter = None if universe == "all" else universe
    done_total = 0
    failed_ids: set[str] = set()

    with psycopg.connect(DATABASE_URL) as conn:
        register_vector(conn)
        with conn.cursor() as cur:
            if uni_filter:
                cur.execute("SELECT COUNT(*) FROM chunks WHERE universe = %s AND embedding IS NULL", (uni_filter,))
            else:
                cur.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NULL")
            remaining = cur.fetchone()[0] or 0

        tracker = ProgressTracker("embed", universe, total=remaining, web=web, port=port)
        try:
            while True:
                with conn.cursor() as cur:
                    rows = fetch_unembedded(cur, uni_filter, batch_size, failed_ids)

                if not rows:
                    break

                ids   = [r[0] for r in rows]
                srcs  = [r[1] for r in rows]
                conts = [r[2] for r in rows]
                texts = [r[3] for r in rows]

                try:
                    vectors = embed_batch(texts)
                except Exception as e:
                    tracker.update(
                        current=f"Batch error: {e}",
                        log_tag="error",
                        log_msg=f"Embed batch failed: {e}",
                        error=True,
                    )
                    # Fallback 1-by-1 so one bad chunk doesn't block the batch
                    good_pairs = []
                    for cid, txt in zip(ids, texts):
                        try:
                            v = ollama.embeddings(model=EMBEDDING_MODEL, prompt=txt)["embedding"]
                            good_pairs.append((v, cid))
                        except Exception as item_err:
                            failed_ids.add(cid)
                            tracker.update(
                                log_tag="error",
                                log_msg=f"Skipping permanently failing chunk {cid}: {item_err}",
                                error=True,
                            )
                    if good_pairs:
                        with conn.cursor() as cur:
                            cur.executemany("UPDATE chunks SET embedding = %s WHERE id = %s", good_pairs)
                        conn.commit()
                        done_total += len(good_pairs)
                        tracker.update(completed_delta=len(good_pairs), chunks_delta=len(good_pairs), current=srcs[-1])
                    continue

                with conn.cursor() as cur:
                    cur.executemany(
                        "UPDATE chunks SET embedding = %s WHERE id = %s",
                        [(vec, cid) for vec, cid in zip(vectors, ids)],
                    )
                conn.commit()

                done_total += len(ids)
                tracker.update(
                    completed_delta=len(ids),
                    chunks_delta=len(ids),
                    continuity=conts[-1],
                    current=srcs[-1],
                )

            if failed_ids:
                summary = f"Embedded {done_total} chunks ({universe}); skipped {len(failed_ids)} permanently failing chunks"
                print(summary)
                tracker.finish(summary)
            else:
                tracker.finish(f"Embedded {done_total} chunks ({universe})")
            return done_total
        finally:
            tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch embed Omniverse chunks in PostgreSQL")
    parser.add_argument("--universe", default="all", choices=["all", *SUPPORTED_UNIVERSES.keys()])
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--port", type=int, default=8094)
    parser.add_argument("--no-web", action="store_true")
    args = parser.parse_args()
    run_embed(universe=args.universe, batch_size=args.batch, web=not args.no_web, port=args.port)
