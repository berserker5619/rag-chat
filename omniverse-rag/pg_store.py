"""
PostgreSQL + pgvector unified store for Omniverse.

Replaces ChromaDB + in-memory rank_bm25 + in-memory ContinuityGraph with one
SQL database storing chunks, 768-dim embeddings (HNSW), full-text tsvector
(GIN), and normalized entity-continuity mappings.
"""

import os
import time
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
        self._stats_cache: Optional[dict] = None
        self._stats_cache_ts: float = 0.0
        self._stats_cache_ttl: float = 60.0

    def open(self) -> None:
        if self._pool is not None:
            return

        def _configure(conn) -> None:
            register_vector(conn)

        pool = ConnectionPool(
            conninfo=self.database_url,
            min_size=self._min_size,
            max_size=self._max_size,
            configure=_configure,
            open=True,
        )
        try:
            pool.wait(timeout=5.0)
        except Exception:
            pool.close()
            raise
        self._pool = pool

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None
        self._stats_cache = None
        self._stats_cache_ts = 0.0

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

    def ping(self) -> bool:
        """Lightweight DB liveness check."""
        if self._pool is None:
            return False
        try:
            with self._pool.connection(timeout=2.0) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            return True
        except Exception:
            return False

    def stats(self, force_refresh: bool = False) -> dict:
        if self._pool is None:
            return {"universes": {}, "total_chunks": 0, "embedded_chunks": 0, "continuity_graph": {"total_entities": 0, "colliding_entities": 0}}
        now = time.monotonic()
        if (
            not force_refresh
            and self._stats_cache is not None
            and (now - self._stats_cache_ts) < self._stats_cache_ttl
        ):
            return self._stats_cache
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

        result = {
            "universes"       : universes,
            "total_chunks"    : total_chunks,
            "embedded_chunks" : embedded_chunks,
            "continuity_graph": {
                "total_entities"    : total_ents,
                "colliding_entities": colliding_ents,
            },
        }
        self._stats_cache = result
        self._stats_cache_ts = time.monotonic()
        return result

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
                    try:
                        cur.execute("SET LOCAL hnsw.ef_search = 100")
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

    # ── Bi-Temporal Long-Term User Memory (pgvector) ──────────────────────────

    def search_memories(
        self,
        user_id: str,
        query_embedding: Optional[list[float]],
        universe: str = "all",
        limit: int = 15,
    ) -> list[dict]:
        """Return active memories for `user_id` ordered by vector similarity (or recency fallback)."""
        if self._pool is None or not user_id:
            return []
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if query_embedding is not None:
                    cur.execute(
                        """
                        SELECT id::text, universe, memory_type, content, importance,
                               access_count, last_accessed, valid_from,
                               1.0 - (embedding <=> %s::vector) AS similarity
                        FROM user_memories
                        WHERE persona = 'omniverse'
                          AND user_id = %s
                          AND valid_until IS NULL
                          AND embedding IS NOT NULL
                          AND (%s = 'all' OR universe = 'all' OR universe = %s)
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        (query_embedding, user_id, universe, universe, query_embedding, limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id::text, universe, memory_type, content, importance,
                               access_count, last_accessed, valid_from,
                               0.5::float8 AS similarity
                        FROM user_memories
                        WHERE persona = 'omniverse'
                          AND user_id = %s
                          AND valid_until IS NULL
                          AND (%s = 'all' OR universe = 'all' OR universe = %s)
                        ORDER BY last_accessed DESC
                        LIMIT %s
                        """,
                        (user_id, universe, universe, limit),
                    )
                rows = cur.fetchall()
        return [
            {
                "id"           : r[0],
                "universe"     : r[1],
                "memory_type"  : r[2],
                "content"      : r[3],
                "importance"   : float(r[4]),
                "access_count" : int(r[5]),
                "last_accessed": r[6],
                "valid_from"   : r[7],
                "similarity"   : max(0.0, float(r[8] or 0.0)),
            }
            for r in rows
        ]

    def touch_memories(self, memory_ids: list[str]) -> None:
        if self._pool is None or not memory_ids:
            return
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE user_memories
                    SET access_count = access_count + 1, last_accessed = now()
                    WHERE persona = 'omniverse' AND id = ANY(%s::uuid[])
                    """,
                    (memory_ids,),
                )
            conn.commit()

    def add_memory(
        self,
        user_id: str,
        universe: str,
        memory_type: str,
        content: str,
        importance: float,
        embedding: Optional[list[float]],
    ) -> Optional[str]:
        if self._pool is None or not user_id or not content.strip():
            return None
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO user_memories (persona, user_id, universe, memory_type, content, importance, embedding)
                    VALUES ('omniverse', %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (user_id, universe or "all", memory_type or "fact",
                     content.strip(), float(importance), embedding),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def supersede_memory(
        self,
        old_memory_id: str,
        user_id: str,
        universe: str,
        memory_type: str,
        content: str,
        importance: float,
        embedding: Optional[list[float]],
    ) -> Optional[str]:
        """Atomically soft-close `old_memory_id` and insert its replacement in one transaction."""
        if self._pool is None or not user_id or not content.strip():
            return None
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if old_memory_id:
                    cur.execute(
                        """
                        UPDATE user_memories
                        SET valid_until = now()
                        WHERE persona = 'omniverse' AND id = %s::uuid AND user_id = %s AND valid_until IS NULL
                        """,
                        (old_memory_id, user_id),
                    )
                cur.execute(
                    """
                    INSERT INTO user_memories (persona, user_id, universe, memory_type, content, importance, embedding)
                    VALUES ('omniverse', %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (user_id, universe or "all", memory_type or "fact",
                     content.strip(), float(importance), embedding),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def close_memory(self, memory_id: str, user_id: str) -> bool:
        """Soft-close (supersede/delete) a memory via bi-temporal valid_until."""
        if self._pool is None or not memory_id or not user_id:
            return False
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE user_memories
                    SET valid_until = now()
                    WHERE persona = 'omniverse' AND id = %s::uuid AND user_id = %s AND valid_until IS NULL
                    """,
                    (memory_id, user_id),
                )
                changed = cur.rowcount > 0
            conn.commit()
        return changed

    def clear_memories(self, user_id: str, universe: Optional[str] = None) -> int:
        if self._pool is None or not user_id:
            return 0
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if universe:
                    cur.execute(
                        "UPDATE user_memories SET valid_until = now() WHERE persona = 'omniverse' AND user_id = %s AND universe = %s AND valid_until IS NULL",
                        (user_id, universe),
                    )
                else:
                    cur.execute(
                        "UPDATE user_memories SET valid_until = now() WHERE persona = 'omniverse' AND user_id = %s AND valid_until IS NULL",
                        (user_id,),
                    )
                count = cur.rowcount
            conn.commit()
        return count

    def list_memories(
        self,
        user_id: str,
        universe: Optional[str] = None,
        include_inactive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        if self._pool is None or not user_id:
            return []
        where = ["persona = 'omniverse'", "user_id = %s"]
        params: list = [user_id]
        if not include_inactive:
            where.append("valid_until IS NULL")
        if universe and universe != "all":
            where.append("(universe = 'all' OR universe = %s)")
            params.append(universe)
        params.append(limit)
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT id::text, universe, memory_type, content, importance,
                           access_count, last_accessed, valid_from, valid_until
                    FROM user_memories
                    WHERE {' AND '.join(where)}
                    ORDER BY last_accessed DESC
                    LIMIT %s
                    """,
                    params,
                )
                rows = cur.fetchall()
        return [
            {
                "id"           : r[0],
                "universe"     : r[1],
                "memory_type"  : r[2],
                "content"      : r[3],
                "importance"   : float(r[4]),
                "access_count" : int(r[5]),
                "last_accessed": r[6].isoformat() if r[6] else None,
                "valid_from"   : r[7].isoformat() if r[7] else None,
                "valid_until"  : r[8].isoformat() if r[8] else None,
            }
            for r in rows
        ]
