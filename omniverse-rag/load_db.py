"""
Stream `{universe}_chunks.jsonl` (or `*_data.json`) directly into PostgreSQL.

Populates:
  - `chunks` table (text + continuity + generated tsvector; embedding=NULL)
  - `entities` table (normalized entity -> continuity graph)

Usage:
  python load_db.py --universe starwars
  python load_db.py --universe marvel --port 8093
  python load_db.py --universe dc     --no-web
"""

import os
import json
import argparse
import psycopg

from config import DATABASE_URL, SUPPORTED_UNIVERSES
from continuity import infer_continuity_from_title, normalize_entity
from progress_ui import ProgressTracker


def _iter_records(universe: str):
    jsonl = f"{universe}_chunks.jsonl"
    jfile = SUPPORTED_UNIVERSES[universe]["data_file"]
    if os.path.exists(jsonl):
        with open(jsonl, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)
        return
    if os.path.exists(jfile):
        with open(jfile, "r", encoding="utf-8") as f:
            for item in json.load(f):
                yield item
        return
    raise FileNotFoundError(f"Neither {jsonl} nor {jfile} found.")


def _count_lines(universe: str) -> int:
    jsonl = f"{universe}_chunks.jsonl"
    if os.path.exists(jsonl):
        with open(jsonl, "rb") as f:
            return sum(1 for _ in f)
    return 0


def load_universe(universe: str, batch_size: int = 1000, web: bool = True, port: int = 8093) -> int:
    total = _count_lines(universe)
    tracker = ProgressTracker("load-db", universe, total=total, web=web, port=port)

    schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
    inserted = 0

    try:
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                with open(schema_path, "r", encoding="utf-8") as sf:
                    cur.execute(sf.read())
            conn.commit()

            chunk_batch: list[tuple] = []
            entity_batch: dict[tuple[str, str, str], str] = {}

            def _flush() -> None:
                nonlocal inserted, chunk_batch, entity_batch
                if not chunk_batch:
                    return
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO chunks (id, universe, continuity, source, text)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO NOTHING
                        """,
                        chunk_batch,
                    )
                    if entity_batch:
                        cur.executemany(
                            """
                            INSERT INTO entities (norm_key, display_name, universe, continuity)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (norm_key, universe, continuity) DO NOTHING
                            """,
                            [(k[0], disp, k[1], k[2]) for k, disp in entity_batch.items()],
                        )
                conn.commit()
                inserted += len(chunk_batch)
                chunk_batch = []
                entity_batch = {}

            for rec in _iter_records(universe):
                src  = rec.get("source", "Unknown")
                cont = rec.get("continuity") or infer_continuity_from_title(src, universe)
                chunk_batch.append((str(rec["id"]), universe, cont, src, rec["text"]))

                norm = normalize_entity(src)
                if norm:
                    entity_batch.setdefault((norm.lower(), universe, cont), norm)

                if len(chunk_batch) >= batch_size:
                    _flush()
                    tracker.update(
                        completed_delta=batch_size,
                        chunks_delta=batch_size,
                        continuity=cont,
                        current=src,
                    )

            rem = len(chunk_batch)
            if rem:
                _flush()
                tracker.update(completed_delta=rem, chunks_delta=rem, current="Finalizing...")

        tracker.finish(f"Loaded {inserted} chunks for {universe} into Postgres")
        return inserted
    finally:
        tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load Omniverse JSONL chunks into PostgreSQL")
    parser.add_argument("--universe", required=True, choices=list(SUPPORTED_UNIVERSES.keys()))
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--port", type=int, default=8093)
    parser.add_argument("--no-web", action="store_true")
    args = parser.parse_args()
    load_universe(args.universe, batch_size=args.batch, web=not args.no_web, port=args.port)
