"""
Resumable batch embedder for unified PostgreSQL + pgvector.

Queries `WHERE embedding IS NULL`, calls Ollama's batch `ollama.embed(...)` API
(4-8x faster than 1-by-1), and writes 768-dim vectors back to Postgres.
Stop/restart anytime — `WHERE embedding IS NULL` IS the checkpoint.

Usage:
  python scripts/embed_chunks.py --persona omniverse --universe starwars
  python scripts/embed_chunks.py --persona otakuai   --universe all --batch 64 --no-web
  python scripts/embed_chunks.py --persona all       --universe all --no-web
"""

import argparse
import os
import sys
from typing import Optional

import ollama
import psycopg
from pgvector.psycopg import register_vector

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVICE_DIR = os.path.dirname(_SCRIPT_DIR)
if _SERVICE_DIR not in sys.path:
    sys.path.insert(0, _SERVICE_DIR)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from config import DATABASE_URL, EMBEDDING_MODEL  # noqa: E402
from progress_ui import ProgressTracker  # noqa: E402


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Use Ollama's batch embed endpoint (falls back to 1-by-1 on older Ollama)."""
    if hasattr(ollama, "embed"):
        resp = ollama.embed(model=EMBEDDING_MODEL, input=texts)
        return resp["embeddings"]
    return [ollama.embeddings(model=EMBEDDING_MODEL, prompt=t)["embedding"] for t in texts]


def fetch_unembedded(
    cur,
    persona_filter: Optional[str],
    uni_filter: Optional[str],
    batch_size: int,
    failed_ids: set[str],
) -> list[tuple]:
    """Fetch next batch of unembedded chunks, excluding permanently failing IDs."""
    where_parts = ["embedding IS NULL"]
    params: list = []
    if persona_filter:
        where_parts.append("persona = %s")
        params.append(persona_filter)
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


def run_embed(
    persona: str = "omniverse",
    universe: str = "all",
    batch_size: int = 64,
    web: bool = True,
    port: int = 8094,
) -> int:
    persona_filter = None if persona == "all" else persona
    uni_filter = None if universe == "all" else universe
    done_total = 0
    failed_ids: set[str] = set()

    with psycopg.connect(DATABASE_URL) as conn:
        register_vector(conn)
        with conn.cursor() as cur:
            where_parts = ["embedding IS NULL"]
            params: list = []
            if persona_filter:
                where_parts.append("persona = %s")
                params.append(persona_filter)
            if uni_filter:
                where_parts.append("universe = %s")
                params.append(uni_filter)
            cur.execute(f"SELECT COUNT(*) FROM chunks WHERE {' AND '.join(where_parts)}", params)
            row = cur.fetchone()
            remaining = (row[0] if row else 0) or 0
        conn.commit()

        label = f"{persona}:{universe}"
        tracker = ProgressTracker("embed", label, total=remaining, web=web, port=port)
        try:
            while True:
                with conn.cursor() as cur:
                    rows = fetch_unembedded(cur, persona_filter, uni_filter, batch_size, failed_ids)
                conn.commit()

                if not rows:
                    break

                ids   = [r[0] for r in rows]
                srcs  = [r[1] for r in rows]
                conts = [r[2] for r in rows]
                texts = [r[3] for r in rows]

                try:
                    vectors = embed_batch(texts)
                    if len(vectors) != len(ids):
                        raise ValueError(
                            f"Embedding count mismatch: expected {len(ids)}, got {len(vectors)}"
                        )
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
                summary = f"Embedded {done_total} chunks ({label}); skipped {len(failed_ids)} permanently failing chunks"
                print(summary)
                tracker.finish(summary)
            else:
                tracker.finish(f"Embedded {done_total} chunks ({label})")
            return done_total
        finally:
            tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch embed chunks in unified PostgreSQL")
    parser.add_argument("--persona", default="omniverse", help="Persona namespace or 'all' (default: omniverse)")
    parser.add_argument("--universe", default="all", help="Universe key or 'all' (default: all)")
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--port", type=int, default=8094)
    parser.add_argument("--no-web", action="store_true")
    args = parser.parse_args()
    run_embed(
        persona=args.persona,
        universe=args.universe,
        batch_size=args.batch,
        web=not args.no_web,
        port=args.port,
    )
