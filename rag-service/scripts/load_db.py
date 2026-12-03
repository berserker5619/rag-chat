"""
Stream `{universe}_chunks.jsonl` (or `*_data.json`) directly into PostgreSQL.

Populates:
  - `chunks` table (persona + universe + continuity + text + generated tsvector; embedding=NULL)
  - `entities` table (persona + normalized entity -> continuity graph)

Usage:
  python scripts/load_db.py --persona omniverse --universe starwars
  python scripts/load_db.py --persona otakuai   --universe onepiece --input ../onepiece-rag/onepiece_data.json
  python scripts/load_db.py --persona omniverse --universe dc --no-web
"""

import argparse
import json
import os
import re
import sys
from typing import Optional

import psycopg

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVICE_DIR = os.path.dirname(_SCRIPT_DIR)
if _SERVICE_DIR not in sys.path:
    sys.path.insert(0, _SERVICE_DIR)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from config import DATABASE_URL  # noqa: E402
from progress_ui import ProgressTracker  # noqa: E402


def _normalize_entity(name: str) -> str:
    cleaned = re.sub(r"\s*/\s*(Legends|Canon)$", "", name, flags=re.I)
    cleaned = re.sub(
        r"\s*\((Earth-\d+|MCU|Legends|Canon|Prime Earth|Elseworlds)\)$",
        "",
        cleaned,
        flags=re.I,
    )
    return cleaned.strip()


def _infer_continuity_from_title(title: str, universe: str, persona: str) -> str:
    if persona != "omniverse":
        return "default"
    lower = title.lower()
    if universe == "starwars":
        if "/legends" in lower or "(legends)" in lower:
            return "legends"
        return "canon"
    if universe == "marvel":
        if "earth-199999" in lower or "(mcu)" in lower:
            return "mcu"
        if "earth-1610" in lower or "(ultimate)" in lower:
            return "ultimate"
        return "earth-616"
    if universe == "dc":
        if any(tag in lower for tag in ("elseworlds", "injustice", "dceu", "earth-2", "earth-3")):
            return "elseworlds"
        return "prime-earth"
    return "default"


def _resolve_input_path(universe: str, input_path: Optional[str]) -> str:
    if input_path:
        if os.path.exists(input_path):
            return input_path
        raise FileNotFoundError(f"Input file not found: {input_path}")
    for candidate in (f"{universe}_chunks.jsonl", f"{universe}_data.json"):
        if os.path.exists(candidate):
            return candidate
    raise FileNotFoundError(f"Neither {universe}_chunks.jsonl nor {universe}_data.json found.")


def _iter_records(path: str):
    if path.endswith(".jsonl"):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)
        return
    with open(path, "r", encoding="utf-8") as f:
        for item in json.load(f):
            yield item


def _count_records(path: str) -> int:
    if path.endswith(".jsonl"):
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    return 0


def load_universe(
    universe: str,
    persona: str = "omniverse",
    input_path: Optional[str] = None,
    batch_size: int = 1000,
    web: bool = True,
    port: int = 8093,
) -> int:
    resolved = _resolve_input_path(universe, input_path)
    total = _count_records(resolved)
    tracker = ProgressTracker("load-db", f"{persona}:{universe}", total=total, web=web, port=port)

    schema_path = os.path.join(_SERVICE_DIR, "schema.sql")
    inserted = 0

    try:
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                with open(schema_path, "r", encoding="utf-8") as sf:
                    cur.execute(sf.read())
            conn.commit()

            chunk_batch: list[tuple] = []
            entity_batch: dict[tuple[str, str, str, str], str] = {}

            def _flush() -> None:
                nonlocal inserted, chunk_batch, entity_batch
                if not chunk_batch:
                    return
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO chunks (id, persona, universe, continuity, source, text)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO NOTHING
                        """,
                        chunk_batch,
                    )
                    if entity_batch:
                        cur.executemany(
                            """
                            INSERT INTO entities (persona, norm_key, display_name, universe, continuity)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (persona, norm_key, universe, continuity) DO NOTHING
                            """,
                            [(k[0], k[1], disp, k[2], k[3]) for k, disp in entity_batch.items()],
                        )
                conn.commit()
                inserted += len(chunk_batch)
                chunk_batch = []
                entity_batch = {}

            for rec in _iter_records(resolved):
                src = rec.get("source", "Unknown")
                cont = rec.get("continuity") or _infer_continuity_from_title(src, universe, persona)
                raw_id = str(rec["id"])
                chunk_id = raw_id if persona == "omniverse" else f"{persona}:{universe}:{raw_id}"
                chunk_batch.append((chunk_id, persona, universe, cont, src, rec["text"]))

                norm = _normalize_entity(src)
                if norm:
                    entity_batch.setdefault((persona, norm.lower(), universe, cont), norm)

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

        tracker.finish(f"Loaded {inserted} chunks for {persona}/{universe} into Postgres")
        return inserted
    finally:
        tracker.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load JSONL/JSON chunks into unified PostgreSQL")
    parser.add_argument("--persona", default="omniverse", help="Persona namespace (default: omniverse)")
    parser.add_argument("--universe", required=True, help="Universe key (e.g. starwars, onepiece, darkarchive)")
    parser.add_argument("--input", default=None, help="Optional path to .jsonl or .json input file")
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--port", type=int, default=8093)
    parser.add_argument("--no-web", action="store_true")
    args = parser.parse_args()
    load_universe(
        universe=args.universe,
        persona=args.persona,
        input_path=args.input,
        batch_size=args.batch,
        web=not args.no_web,
        port=args.port,
    )
