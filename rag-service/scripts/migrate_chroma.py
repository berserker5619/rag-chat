"""
Migrate existing ChromaDB collections directly into unified PostgreSQL `chunks`
WITHOUT re-embedding.

Sources migrated:
  - `onepiece-rag/*_chroma_db` (6 universes: onepiece, naruto, bleach, aot,
    tokyoghoul, deathnote) -> persona='otakuai', continuity='default'
  - `foundation-rag/wiki_chroma_db` (collection 'darkarchive')
    -> persona='darkarchive', universe='darkarchive', continuity='default'

Chunk IDs are prefixed as `{persona}:{universe}:{raw_id}` so IDs never collide
across personas or universes. Uses `ON CONFLICT (id) DO NOTHING` for idempotency.

Usage:
  python scripts/migrate_chroma.py --dry-run
  python scripts/migrate_chroma.py
  python scripts/migrate_chroma.py --persona otakuai --batch 500
"""

import argparse
import os
import sys
import time
from dataclasses import dataclass
from typing import Optional

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVICE_DIR = os.path.dirname(_SCRIPT_DIR)
_WORKSPACE_ROOT = os.path.dirname(_SERVICE_DIR)
if _SERVICE_DIR not in sys.path:
    sys.path.insert(0, _SERVICE_DIR)

from config import DATABASE_URL  # noqa: E402


@dataclass(frozen=True)
class ChromaSource:
    persona: str
    universe: str
    continuity: str
    rel_chroma_dir: str
    collection: str


CHROMA_SOURCES: list[ChromaSource] = [
    # OtakuAI (6 anime universes from onepiece-rag)
    ChromaSource("otakuai", "onepiece",   "default", os.path.join("onepiece-rag", "onepiece_chroma_db"),   "onepiece"),
    ChromaSource("otakuai", "naruto",     "default", os.path.join("onepiece-rag", "naruto_chroma_db"),     "naruto"),
    ChromaSource("otakuai", "bleach",     "default", os.path.join("onepiece-rag", "bleach_chroma_db"),     "bleach"),
    ChromaSource("otakuai", "aot",        "default", os.path.join("onepiece-rag", "aot_chroma_db"),        "aot"),
    ChromaSource("otakuai", "tokyoghoul", "default", os.path.join("onepiece-rag", "tokyoghoul_chroma_db"), "tokyoghoul"),
    ChromaSource("otakuai", "deathnote",  "default", os.path.join("onepiece-rag", "deathnote_chroma_db"),  "deathnote"),
    # Dark Archive (SCP Foundation from foundation-rag)
    ChromaSource("darkarchive", "darkarchive", "default", os.path.join("foundation-rag", "wiki_chroma_db"), "darkarchive"),
]


def _to_float_list(vec) -> Optional[list[float]]:
    if vec is None:
        return None
    if hasattr(vec, "tolist"):
        vec = vec.tolist()
    if len(vec) == 0:
        return None
    return [float(x) for x in vec]


def _extract_source(meta: Optional[dict]) -> str:
    if not isinstance(meta, dict):
        return "Unknown"
    return str(meta.get("source") or meta.get("title") or "Unknown")


def _migrate_source(
    src: ChromaSource,
    root_dir: str,
    conn,
    batch_size: int,
    dry_run: bool,
) -> tuple[int, int]:
    """
    Migrate one ChromaDB collection into Postgres `chunks`.
    Returns `(read_count, inserted_or_would_insert_count)`.
    """
    import chromadb

    chroma_path = os.path.join(root_dir, src.rel_chroma_dir)
    if not os.path.isdir(chroma_path):
        print(f"  [SKIP] {src.persona}/{src.universe}: directory not found ({chroma_path})")
        return 0, 0

    client = chromadb.PersistentClient(path=chroma_path)
    try:
        collection = client.get_collection(name=src.collection)
    except Exception as e:
        print(f"  [SKIP] {src.persona}/{src.universe}: collection '{src.collection}' not found ({e})")
        return 0, 0

    total = collection.count()
    if total == 0:
        print(f"  [EMPTY] {src.persona}/{src.universe}: 0 chunks in {chroma_path}")
        return 0, 0

    if dry_run:
        sample = collection.get(limit=1, include=["documents", "metadatas", "embeddings"])
        sample_ids = sample.get("ids") or []
        sample_id = f"{src.persona}:{src.universe}:{sample_ids[0]}" if sample_ids else "<none>"
        sample_embs = sample.get("embeddings")
        emb_dim = len(sample_embs[0]) if sample_embs is not None and len(sample_embs) > 0 else 0
        print(
            f"  [DRY-RUN] {src.persona}/{src.universe}: {total:,} chunks ready "
            f"(dim={emb_dim}, sample_id='{sample_id}', path={chroma_path})"
        )
        return total, total

    print(f"  [MIGRATE] {src.persona}/{src.universe}: {total:,} chunks from {chroma_path}")
    t0 = time.monotonic()
    processed = 0
    inserted = 0

    for offset in range(0, total, batch_size):
        page = collection.get(
            limit=batch_size,
            offset=offset,
            include=["documents", "metadatas", "embeddings"],
        )
        raw_ids = page.get("ids") or []
        docs = page.get("documents") or []
        metas = page.get("metadatas") or []
        embs = page.get("embeddings")

        if not raw_ids:
            break

        rows: list[tuple] = []
        for idx, raw_id in enumerate(raw_ids):
            chunk_id = f"{src.persona}:{src.universe}:{raw_id}"
            doc = docs[idx] if idx < len(docs) and docs[idx] is not None else ""
            meta = metas[idx] if idx < len(metas) else None
            source_title = _extract_source(meta)
            emb_raw = embs[idx] if embs is not None and idx < len(embs) else None
            emb = _to_float_list(emb_raw)
            rows.append((chunk_id, src.persona, src.universe, src.continuity, source_title, doc, emb))

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO chunks (id, persona, universe, continuity, source, text, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                rows,
            )
            if cur.rowcount and cur.rowcount > 0:
                inserted += cur.rowcount
        conn.commit()

        processed += len(rows)
        elapsed = max(0.001, time.monotonic() - t0)
        rate = processed / elapsed
        pct = min(100.0, processed / total * 100.0)
        sys.stdout.write(
            f"\r    {src.persona}/{src.universe}: {processed:,}/{total:,} ({pct:5.1f}%) "
            f"| {rate:,.0f} chunks/s"
        )
        sys.stdout.flush()

    sys.stdout.write("\n")
    sys.stdout.flush()
    return processed, inserted


def _print_pg_counts(conn) -> None:
    print("\nFinal PostgreSQL `chunks` counts by (persona, universe):")
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT persona, universe, COUNT(*) AS total, COUNT(embedding) AS embedded
            FROM chunks
            GROUP BY persona, universe
            ORDER BY persona, universe
            """
        )
        rows = cur.fetchall()
    grand_total = 0
    grand_embedded = 0
    for persona, universe, total, embedded in rows:
        grand_total += total
        grand_embedded += embedded
        print(f"  {persona:<12} | {universe:<14} | total={total:>8,} | embedded={embedded:>8,}")
    print(f"  {'TOTAL':<12} | {'':<14} | total={grand_total:>8,} | embedded={grand_embedded:>8,}")


def run_migration(
    root_dir: str = _WORKSPACE_ROOT,
    persona_filter: Optional[str] = None,
    batch_size: int = 500,
    dry_run: bool = False,
) -> None:
    targets = [
        s for s in CHROMA_SOURCES
        if not persona_filter or persona_filter == "all" or s.persona == persona_filter
    ]
    if not targets:
        print(f"No ChromaDB sources matched persona='{persona_filter}'.")
        return

    print(f"ChromaDB -> PostgreSQL migration (dry_run={dry_run}, batch={batch_size}, root={root_dir})")

    if dry_run:
        total_read = 0
        for src in targets:
            r, _ = _migrate_source(src, root_dir, conn=None, batch_size=batch_size, dry_run=True)
            total_read += r
        print(f"\n[DRY-RUN] Total chunks across selected ChromaDB sources: {total_read:,}")
        return

    import psycopg
    from pgvector.psycopg import register_vector

    schema_path = os.path.join(_SERVICE_DIR, "schema.sql")
    total_read = 0
    total_inserted = 0

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            with open(schema_path, "r", encoding="utf-8") as sf:
                cur.execute(sf.read())
        conn.commit()
        register_vector(conn)

        for src in targets:
            r, ins = _migrate_source(src, root_dir, conn=conn, batch_size=batch_size, dry_run=False)
            total_read += r
            total_inserted += ins

        print(f"\nMigration complete: read={total_read:,} chunks, newly_inserted={total_inserted:,}")
        _print_pg_counts(conn)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Copy ChromaDB chunks & embeddings directly into unified PostgreSQL without re-embedding"
    )
    parser.add_argument(
        "--persona",
        default="all",
        choices=["all", "otakuai", "darkarchive"],
        help="Migrate only a specific persona or 'all' (default: all)",
    )
    parser.add_argument("--batch", type=int, default=500, help="Batch size per ChromaDB read / PG commit")
    parser.add_argument("--root", default=_WORKSPACE_ROOT, help="Workspace root containing onepiece-rag & foundation-rag")
    parser.add_argument("--dry-run", action="store_true", help="Inspect ChromaDB collections without writing to Postgres")
    args = parser.parse_args()
    run_migration(
        root_dir=args.root,
        persona_filter=args.persona,
        batch_size=args.batch,
        dry_run=args.dry_run,
    )
