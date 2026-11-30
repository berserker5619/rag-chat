"""
PostgreSQL + pgvector unified store for Omniverse.

Replaces ChromaDB + in-memory rank_bm25 + in-memory ContinuityGraph with one
SQL database storing chunks, 768-dim embeddings (HNSW), full-text tsvector
(GIN), and normalized entity-continuity mappings.
"""

import os
from typing import Iterable, Optional

from psycopg_pool import ConnectionPool
from pgvector.psycopg import register_vector

from continuity import continuity_label, detect_continuities, extract_entities, normalize_entity


class PGStore:
    """Thread-safe PostgreSQL + pgvector store for hybrid search and continuity routing."""

    def __init__(self, database_url: str, min_size: int = 1, max_size: int = 8) -> None:
        self.database_url = database_url
        self._pool: Optional[ConnectionPool] = None
        self._min_size = min_size
        self._max_size = max_size

    def open(self) -> None:
        if self._pool is not None:
            return

        def _configure(conn) -> None:
            register_vector(conn)

        self._pool = ConnectionPool(
            conninfo=self.database_url,
            min_size=self._min_size,
            max_size=self._max_size,
            configure=_configure,
            open=True,
        )

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    @property
    def is_open(self) -> bool:
        return self._pool is not None

    def ensure_schema(self, schema_path: Optional[str] = None) -> None:
        assert self._pool is not None
        path = schema_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
        with open(path, "r", encoding="utf-8") as f:
            sql = f.read()
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()

    # ── Stats & Health ────────────────────────────────────────────────────────

    def stats(self) -> dict:
        if self._pool is None:
            return {"universes": {}, "total_chunks": 0, "embedded_chunks": 0, "continuity_graph": {"total_entities": 0, "colliding_entities": 0}}
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT universe,
                           COUNT(*) AS total,
                           COUNT(embedding) AS embedded,
                           ARRAY_AGG(DISTINCT continuity ORDER BY continuity) AS conts
                    FROM chunks
                    GROUP BY universe
                    ORDER BY universe
                    """
                )
                uni_rows = cur.fetchall()

                cur.execute("SELECT COUNT(DISTINCT norm_key) FROM entities")
                total_ents = cur.fetchone()[0] or 0

                cur.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT norm_key FROM entities
                        GROUP BY norm_key
                        HAVING COUNT(DISTINCT continuity) >= 2
                    ) t
                    """
                )
                colliding_ents = cur.fetchone()[0] or 0

        universes = {}
        total_chunks = 0
        embedded_chunks = 0
        for uni, total, embedded, conts in uni_rows:
            universes[uni] = {
                "chunks"      : total,
                "embedded"    : embedded,
                "continuities": conts or [],
            }
            total_chunks += total
            embedded_chunks += embedded

        return {
            "universes"       : universes,
            "total_chunks"    : total_chunks,
            "embedded_chunks" : embedded_chunks,
            "continuity_graph": {
                "total_entities"    : total_ents,
                "colliding_entities": colliding_ents,
            },
        }

    # ── SQL ContinuityGraph ───────────────────────────────────────────────────

    def continuities_for(self, entity: str, universe: Optional[str] = None) -> list[str]:
        if self._pool is None:
            return []
        key = normalize_entity(entity).lower()
        if not key:
            return []
        uni_filter = None if (not universe or universe == "all") else universe
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                if uni_filter:
                    cur.execute(
                        "SELECT DISTINCT continuity FROM entities WHERE norm_key = %s AND universe = %s ORDER BY continuity",
                        (key, uni_filter),
                    )
                else:
                    cur.execute(
                        "SELECT DISTINCT continuity FROM entities WHERE norm_key = %s ORDER BY continuity",
                        (key,),
                    )
                rows = [r[0] for r in cur.fetchall()]
                if rows:
                    return rows

                # Prefix/substring fallback for partial names like "Thrawn"
                like = f"%{key}%"
                if uni_filter:
                    cur.execute(
                        "SELECT DISTINCT continuity FROM entities WHERE norm_key LIKE %s AND universe = %s ORDER BY continuity LIMIT 10",
                        (like, uni_filter),
                    )
                else:
                    cur.execute(
                        "SELECT DISTINCT continuity FROM entities WHERE norm_key LIKE %s ORDER BY continuity LIMIT 10",
                        (like,),
                    )
                return [r[0] for r in cur.fetchall()]

    def colliding_entities(self, universe: Optional[str] = None, limit: int = 100) -> list[dict]:
        if self._pool is None:
            return []
        uni_filter = None if (not universe or universe == "all") else universe
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                if uni_filter:
                    cur.execute(
                        """
                        SELECT MIN(display_name) AS entity,
                               ARRAY_AGG(DISTINCT continuity ORDER BY continuity) AS continuities
                        FROM entities
                        WHERE universe = %s
                        GROUP BY norm_key
                        HAVING COUNT(DISTINCT continuity) >= 2
                        ORDER BY entity
                        LIMIT %s
                        """,
                        (uni_filter, limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT MIN(display_name) AS entity,
                               ARRAY_AGG(DISTINCT continuity ORDER BY continuity) AS continuities
                        FROM entities
                        GROUP BY norm_key
                        HAVING COUNT(DISTINCT continuity) >= 2
                        ORDER BY entity
                        LIMIT %s
                        """,
                        (limit,),
                    )
                return [{"entity": r[0], "continuities": r[1]} for r in cur.fetchall()]

    def plan_retrieval(self, question: str, universe: str = "all",
                       allowed_continuities: Optional[Iterable[str]] = None) -> dict:
        explicit = detect_continuities(question, allowed=allowed_continuities)
        entities = extract_entities(question)

        if explicit:
            return {
                "mode"        : "dialectic" if len(explicit) >= 2 else "filtered",
                "continuities": explicit,
                "entities"    : entities,
                "reason"      : "explicit_continuity",
            }

        colliding: list[str] = []
        for ent in entities:
            conts = self.continuities_for(ent, universe=universe)
            if len(conts) >= 2:
                for c in conts:
                    if c not in colliding:
                        colliding.append(c)

        if len(colliding) >= 2:
            return {
                "mode"        : "dialectic",
                "continuities": colliding[:3],
                "entities"    : entities,
                "reason"      : "entity_collision",
            }

        return {
            "mode"        : "standard",
            "continuities": [],
            "entities"    : entities,
            "reason"      : "default",
        }

    # ── Hybrid Retrieval (Vector + FTS5/tsvector -> RRF) ─────────────────────

    def hybrid_search(
        self,
        query: str,
        query_embedding: Optional[list[float]] = None,
        universe: str = "all",
        continuity: Optional[str] = None,
        pool_size: int = 30,
    ) -> tuple[list[str], list[str]]:
        """
        Combine pgvector cosine similarity and PostgreSQL full-text ranking via
        Reciprocal Rank Fusion (RRF). Works seamlessly even when embeddings are
        still backfilling (gracefully falls back to full-text search).
        """
        if self._pool is None:
            return [], []

        where_parts: list[str] = []
        base_params: list = []
        if universe and universe != "all":
            where_parts.append("universe = %s")
            base_params.append(universe)
        if continuity:
            where_parts.append("continuity = %s")
            base_params.append(continuity)

        where_sql = (" AND ".join(where_parts)) if where_parts else "TRUE"

        rrf: dict[str, float] = {}
        id2doc: dict[str, str] = {}
        id2src: dict[str, str] = {}

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                # 1. Vector search (if query_embedding provided)
                if query_embedding is not None:
                    try:
                        # pgvector 0.8+ iterative scan improves filtered HNSW recall
                        cur.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                    except Exception:
                        conn.rollback()
                    cur.execute(
                        f"""
                        SELECT id, source, continuity, text
                        FROM chunks
                        WHERE embedding IS NOT NULL AND {where_sql}
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        [*base_params, query_embedding, pool_size],
                    )
                    for rank, (doc_id, src, cont, text) in enumerate(cur.fetchall()):
                        label = f"[{continuity_label(cont)}] {src}" if cont else src
                        rrf[doc_id]    = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
                        id2doc[doc_id] = text
                        id2src[doc_id] = label

                # 2. Full-text search (PostgreSQL tsvector + GIN)
                cur.execute(
                    f"""
                    SELECT id, source, continuity, text,
                           ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) AS rank_score
                    FROM chunks
                    WHERE tsv @@ websearch_to_tsquery('english', %s) AND {where_sql}
                    ORDER BY rank_score DESC
                    LIMIT %s
                    """,
                    [query, query, *base_params, pool_size],
                )
                for rank, (doc_id, src, cont, text, _score) in enumerate(cur.fetchall()):
                    label = f"[{continuity_label(cont)}] {src}" if cont else src
                    rrf[doc_id] = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
                    if doc_id not in id2doc:
                        id2doc[doc_id] = text
                        id2src[doc_id] = label

        sorted_ids = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:pool_size]
        return [id2doc[i] for i in sorted_ids], [id2src[i] for i in sorted_ids]
