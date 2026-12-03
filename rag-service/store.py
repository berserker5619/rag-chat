"""
Unified PostgreSQL + pgvector store for the multi-persona RAG service.

Holds chunks (768-dim HNSW embeddings + full-text tsvector GIN), normalized
entity-continuity mappings, and bi-temporal user memories — all strictly scoped
by `persona` so OtakuAI, Dark Archive, and Omniverse never bleed across apps.
"""

import os
import re
import threading
import time
from typing import Optional

from psycopg_pool import ConnectionPool
from pgvector.psycopg import register_vector


def _normalize_entity(name: str) -> str:
    """Strip wiki continuity suffixes like 'Luke Skywalker/Legends' or 'Peter Parker (Earth-616)'."""
    cleaned = re.sub(r"\s*/\s*(Legends|Canon)$", "", name, flags=re.I)
    cleaned = re.sub(
        r"\s*\((Earth-\d+|MCU|Legends|Canon|Prime Earth|Elseworlds)\)$",
        "",
        cleaned,
        flags=re.I,
    )
    return cleaned.strip()


class _PersonaMemoryAdapter:
    """
    Lightweight per-persona adapter exposing the `rag_core.memory` store contract
    (`search_memories(user_id, ...)`, `touch_memories`, `add_memory`,
    `supersede_memory`, `close_memory`, `clear_memories`, `list_memories`)
    backed by `PGVectorStore`'s shared connection pool.
    """

    def __init__(self, store: "PGVectorStore", persona: str) -> None:
        self._store = store
        self.persona = persona

    def search_memories(
        self,
        user_id: str,
        query_embedding: Optional[list[float]],
        universe: str = "all",
        limit: int = 15,
    ) -> list[dict]:
        return self._store.search_memories(
            persona=self.persona,
            user_id=user_id,
            query_embedding=query_embedding,
            universe=universe,
            limit=limit,
        )

    def touch_memories(self, memory_ids: list[str]) -> None:
        self._store.touch_memories(persona=self.persona, memory_ids=memory_ids)

    def add_memory(
        self,
        user_id: str,
        universe: str,
        memory_type: str,
        content: str,
        importance: float,
        embedding: Optional[list[float]],
    ) -> Optional[str]:
        return self._store.add_memory(
            persona=self.persona,
            user_id=user_id,
            universe=universe,
            memory_type=memory_type,
            content=content,
            importance=importance,
            embedding=embedding,
        )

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
        return self._store.supersede_memory(
            persona=self.persona,
            old_memory_id=old_memory_id,
            user_id=user_id,
            universe=universe,
            memory_type=memory_type,
            content=content,
            importance=importance,
            embedding=embedding,
        )

    def close_memory(self, memory_id: str, user_id: str) -> bool:
        return self._store.close_memory(
            persona=self.persona,
            memory_id=memory_id,
            user_id=user_id,
        )

    def clear_memories(self, user_id: str, universe: Optional[str] = None) -> int:
        return self._store.clear_memories(
            persona=self.persona,
            user_id=user_id,
            universe=universe,
        )

    def list_memories(
        self,
        user_id: str,
        universe: Optional[str] = None,
        include_inactive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        return self._store.list_memories(
            persona=self.persona,
            user_id=user_id,
            universe=universe,
            include_inactive=include_inactive,
            limit=limit,
        )


class PGVectorStore:
    """Thread-safe multi-persona PostgreSQL + pgvector store."""

    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 8) -> None:
        self.dsn = dsn
        self.database_url = dsn
        self._pool: Optional[ConnectionPool] = None
        self._min_size = min_size
        self._max_size = max_size
        self._stats_cache: dict[str, tuple[float, dict]] = {}
        self._stats_cache_ttl: float = 60.0
        self._stats_lock = threading.Lock()

    def open(self) -> None:
        if self._pool is not None:
            return

        def _configure(conn) -> None:
            register_vector(conn)

        pool = ConnectionPool(
            conninfo=self.dsn,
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
        with self._stats_lock:
            self._stats_cache.clear()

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
                cur.execute("SELECT pg_advisory_xact_lock(72491023)")
                cur.execute(sql)
            conn.commit()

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

    # ── Hybrid Retrieval (Vector + tsvector -> RRF) ───────────────────────────

    def hybrid_search(
        self,
        persona: str,
        query: str,
        query_embedding: Optional[list[float]] = None,
        universe: str = "all",
        continuity: Optional[str] = None,
        pool_size: int = 30,
    ) -> list[dict]:
        """
        Combine pgvector cosine similarity and PostgreSQL full-text ranking via
        Reciprocal Rank Fusion (RRF), scoped strictly to `persona`.
        """
        if self._pool is None:
            return []

        where_parts: list[str] = ["persona = %s"]
        base_params: list = [persona]
        if universe and universe != "all":
            where_parts.append("universe = %s")
            base_params.append(universe)
        if continuity:
            where_parts.append("continuity = %s")
            base_params.append(continuity)

        where_sql = " AND ".join(where_parts)

        rrf: dict[str, float] = {}
        id2row: dict[str, dict] = {}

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
                        SELECT id, source, universe, continuity, text
                        FROM chunks
                        WHERE embedding IS NOT NULL AND {where_sql}
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        [*base_params, query_embedding, pool_size],
                    )
                    for rank, (doc_id, src, uni, cont, text) in enumerate(cur.fetchall()):
                        rrf[doc_id] = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
                        id2row[doc_id] = {
                            "id"        : doc_id,
                            "text"      : text,
                            "source"    : src,
                            "title"     : src,
                            "universe"  : uni,
                            "continuity": cont,
                        }

                # 2. Full-text search (PostgreSQL tsvector + GIN)
                cur.execute(
                    f"""
                    SELECT id, source, universe, continuity, text,
                           ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) AS rank_score
                    FROM chunks
                    WHERE tsv @@ websearch_to_tsquery('english', %s) AND {where_sql}
                    ORDER BY rank_score DESC
                    LIMIT %s
                    """,
                    [query, query, *base_params, pool_size],
                )
                for rank, (doc_id, src, uni, cont, text, _score) in enumerate(cur.fetchall()):
                    rrf[doc_id] = rrf.get(doc_id, 0.0) + 1.0 / (rank + 60)
                    if doc_id not in id2row:
                        id2row[doc_id] = {
                            "id"        : doc_id,
                            "text"      : text,
                            "source"    : src,
                            "title"     : src,
                            "universe"  : uni,
                            "continuity": cont,
                        }

        sorted_ids = sorted(rrf, key=lambda k: rrf[k], reverse=True)[:pool_size]
        return [{**id2row[i], "score": rrf[i]} for i in sorted_ids]

    # ── Entity Lookup & Continuity Graph ──────────────────────────────────────

    def lookup_entity(
        self,
        persona: str,
        entity_name: str,
        continuity: Optional[str] = None,
        universe: str = "all",
        limit: int = 20,
    ) -> list[dict]:
        """Look up chunks for a specific entity title within `persona`."""
        if self._pool is None or not entity_name or not entity_name.strip():
            return []

        cleaned = entity_name.strip().lower()
        extra_where: list[str] = []
        extra_params: list = []
        if universe and universe != "all":
            extra_where.append("universe = %s")
            extra_params.append(universe)
        if continuity:
            extra_where.append("continuity = %s")
            extra_params.append(continuity)
        extra_sql = (" AND " + " AND ".join(extra_where)) if extra_where else ""

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                # Exact match first (uses idx_chunks_persona_source_lower)
                cur.execute(
                    f"""
                    SELECT id, source, universe, continuity, text
                    FROM chunks
                    WHERE persona = %s AND lower(source) = %s{extra_sql}
                    LIMIT %s
                    """,
                    [persona, cleaned, *extra_params, limit],
                )
                rows = cur.fetchall()

                # Substring fallback for partial names / continuity-suffixed titles
                if not rows:
                    cur.execute(
                        f"""
                        SELECT id, source, universe, continuity, text
                        FROM chunks
                        WHERE persona = %s AND lower(source) LIKE %s{extra_sql}
                        LIMIT %s
                        """,
                        [persona, f"%{cleaned}%", *extra_params, limit],
                    )
                    rows = cur.fetchall()

        return [
            {
                "id"        : r[0],
                "source"    : r[1],
                "title"     : r[1],
                "universe"  : r[2],
                "continuity": r[3],
                "text"      : r[4],
            }
            for r in rows
        ]

    def entity_continuities(
        self,
        persona: str,
        entity_name: str,
        universe: Optional[str] = None,
    ) -> list[str]:
        """Return sorted continuities where `entity_name` exists within `persona`."""
        if self._pool is None:
            return []
        key = _normalize_entity(entity_name).lower()
        if not key:
            return []
        uni_filter = None if (not universe or universe == "all") else universe

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                if uni_filter:
                    cur.execute(
                        """
                        SELECT DISTINCT continuity
                        FROM entities
                        WHERE persona = %s AND norm_key = %s AND universe = %s
                        ORDER BY continuity
                        """,
                        (persona, key, uni_filter),
                    )
                else:
                    cur.execute(
                        """
                        SELECT DISTINCT continuity
                        FROM entities
                        WHERE persona = %s AND norm_key = %s
                        ORDER BY continuity
                        """,
                        (persona, key),
                    )
                rows = [r[0] for r in cur.fetchall()]
                if rows:
                    return rows

                # Prefix/substring fallback for partial names like "Thrawn"
                like = f"%{key}%"
                if uni_filter:
                    cur.execute(
                        """
                        SELECT DISTINCT continuity
                        FROM entities
                        WHERE persona = %s AND norm_key LIKE %s AND universe = %s
                        ORDER BY continuity
                        LIMIT 10
                        """,
                        (persona, like, uni_filter),
                    )
                else:
                    cur.execute(
                        """
                        SELECT DISTINCT continuity
                        FROM entities
                        WHERE persona = %s AND norm_key LIKE %s
                        ORDER BY continuity
                        LIMIT 10
                        """,
                        (persona, like),
                    )
                return [r[0] for r in cur.fetchall()]

    def list_collisions(
        self,
        persona: str,
        limit: int = 100,
        universe: Optional[str] = None,
    ) -> list[dict]:
        """Return entities that appear in 2+ continuities within `persona`."""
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
                        WHERE persona = %s AND universe = %s
                        GROUP BY norm_key
                        HAVING COUNT(DISTINCT continuity) >= 2
                        ORDER BY entity
                        LIMIT %s
                        """,
                        (persona, uni_filter, limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT MIN(display_name) AS entity,
                               ARRAY_AGG(DISTINCT continuity ORDER BY continuity) AS continuities
                        FROM entities
                        WHERE persona = %s
                        GROUP BY norm_key
                        HAVING COUNT(DISTINCT continuity) >= 2
                        ORDER BY entity
                        LIMIT %s
                        """,
                        (persona, limit),
                    )
                return [{"entity": r[0], "continuities": r[1]} for r in cur.fetchall()]

    # ── Stats (60s per-persona TTL cache) ─────────────────────────────────────

    def stats(self, persona: Optional[str] = None, force_refresh: bool = False) -> dict:
        if self._pool is None:
            return {
                "persona"         : persona,
                "universes"       : {},
                "total_chunks"    : 0,
                "embedded_chunks" : 0,
                "continuity_graph": {"total_entities": 0, "colliding_entities": 0},
            }

        cache_key = persona or "__all__"
        now = time.monotonic()
        if not force_refresh:
            with self._stats_lock:
                cached = self._stats_cache.get(cache_key)
            if cached is not None and (now - cached[0]) < self._stats_cache_ttl:
                return cached[1]

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                if persona:
                    cur.execute(
                        """
                        SELECT universe,
                               COUNT(*) AS total,
                               COUNT(embedding) AS embedded,
                               ARRAY_AGG(DISTINCT continuity ORDER BY continuity) AS conts
                        FROM chunks
                        WHERE persona = %s
                        GROUP BY universe
                        ORDER BY universe
                        """,
                        (persona,),
                    )
                    uni_rows = cur.fetchall()

                    cur.execute(
                        "SELECT COUNT(DISTINCT norm_key) FROM entities WHERE persona = %s",
                        (persona,),
                    )
                    row_ents = cur.fetchone()
                    total_ents = (row_ents[0] if row_ents else 0) or 0

                    cur.execute(
                        """
                        SELECT COUNT(*) FROM (
                            SELECT norm_key FROM entities
                            WHERE persona = %s
                            GROUP BY norm_key
                            HAVING COUNT(DISTINCT continuity) >= 2
                        ) t
                        """,
                        (persona,),
                    )
                    row_coll = cur.fetchone()
                    colliding_ents = (row_coll[0] if row_coll else 0) or 0
                else:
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

                    cur.execute("SELECT COUNT(DISTINCT (persona, norm_key)) FROM entities")
                    row_ents = cur.fetchone()
                    total_ents = (row_ents[0] if row_ents else 0) or 0

                    cur.execute(
                        """
                        SELECT COUNT(*) FROM (
                            SELECT persona, norm_key FROM entities
                            GROUP BY persona, norm_key
                            HAVING COUNT(DISTINCT continuity) >= 2
                        ) t
                        """
                    )
                    row_coll = cur.fetchone()
                    colliding_ents = (row_coll[0] if row_coll else 0) or 0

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
            "persona"         : persona,
            "universes"       : universes,
            "total_chunks"    : total_chunks,
            "embedded_chunks" : embedded_chunks,
            "continuity_graph": {
                "total_entities"    : total_ents,
                "colliding_entities": colliding_ents,
            },
        }
        with self._stats_lock:
            self._stats_cache[cache_key] = (time.monotonic(), result)
        return result

    # ── Bi-Temporal Long-Term User Memory (persona-scoped, timeout=2.0) ───────

    def memory_store_for(self, persona: str) -> _PersonaMemoryAdapter:
        """Return a lightweight adapter matching `rag_core.memory`'s expected store interface."""
        return _PersonaMemoryAdapter(self, persona)

    def search_memories(
        self,
        persona: str,
        user_id: str,
        query_embedding: Optional[list[float]],
        universe: str = "all",
        limit: int = 15,
    ) -> list[dict]:
        """Return active memories for `(persona, user_id)` ordered by vector similarity or recency."""
        if self._pool is None or not user_id:
            return []
        uni = universe or "all"
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if query_embedding is not None:
                    try:
                        cur.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
                    except Exception:
                        conn.rollback()
                    try:
                        cur.execute("SET LOCAL hnsw.ef_search = 100")
                    except Exception:
                        conn.rollback()
                    cur.execute(
                        """
                        SELECT id::text, universe, memory_type, content, importance,
                               access_count, last_accessed, valid_from,
                               1.0 - (embedding <=> %s::vector) AS similarity
                        FROM user_memories
                        WHERE persona = %s
                          AND user_id = %s
                          AND valid_until IS NULL
                          AND embedding IS NOT NULL
                          AND (%s = 'all' OR universe = 'all' OR universe = %s)
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s
                        """,
                        (query_embedding, persona, user_id, uni, uni, query_embedding, limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id::text, universe, memory_type, content, importance,
                               access_count, last_accessed, valid_from,
                               0.5::float8 AS similarity
                        FROM user_memories
                        WHERE persona = %s
                          AND user_id = %s
                          AND valid_until IS NULL
                          AND (%s = 'all' OR universe = 'all' OR universe = %s)
                        ORDER BY last_accessed DESC
                        LIMIT %s
                        """,
                        (persona, user_id, uni, uni, limit),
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

    def touch_memories(self, persona: str, memory_ids: list[str]) -> None:
        if self._pool is None or not memory_ids:
            return
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE user_memories
                    SET access_count = access_count + 1, last_accessed = now()
                    WHERE persona = %s AND id = ANY(%s::uuid[])
                    """,
                    (persona, memory_ids),
                )
            conn.commit()

    def add_memory(
        self,
        persona: str,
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
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (
                        persona,
                        user_id,
                        universe or "all",
                        memory_type or "fact",
                        content.strip(),
                        float(importance),
                        embedding,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def supersede_memory(
        self,
        persona: str,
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
                        WHERE persona = %s AND id = %s::uuid AND user_id = %s AND valid_until IS NULL
                        """,
                        (persona, old_memory_id, user_id),
                    )
                cur.execute(
                    """
                    INSERT INTO user_memories (persona, user_id, universe, memory_type, content, importance, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (
                        persona,
                        user_id,
                        universe or "all",
                        memory_type or "fact",
                        content.strip(),
                        float(importance),
                        embedding,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def close_memory(self, persona: str, memory_id: str, user_id: str) -> bool:
        """Soft-close (supersede/delete) a memory via bi-temporal valid_until."""
        if self._pool is None or not memory_id or not user_id:
            return False
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE user_memories
                    SET valid_until = now()
                    WHERE persona = %s AND id = %s::uuid AND user_id = %s AND valid_until IS NULL
                    """,
                    (persona, memory_id, user_id),
                )
                changed = cur.rowcount > 0
            conn.commit()
        return changed

    def clear_memories(
        self,
        persona: str,
        user_id: str,
        universe: Optional[str] = None,
    ) -> int:
        if self._pool is None or not user_id:
            return 0
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if universe:
                    cur.execute(
                        """
                        UPDATE user_memories
                        SET valid_until = now()
                        WHERE persona = %s AND user_id = %s AND universe = %s AND valid_until IS NULL
                        """,
                        (persona, user_id, universe),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE user_memories
                        SET valid_until = now()
                        WHERE persona = %s AND user_id = %s AND valid_until IS NULL
                        """,
                        (persona, user_id),
                    )
                count = cur.rowcount
            conn.commit()
        return count

    def list_memories(
        self,
        persona: str,
        user_id: str,
        universe: Optional[str] = None,
        include_inactive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        if self._pool is None or not user_id:
            return []
        where = ["persona = %s", "user_id = %s"]
        params: list = [persona, user_id]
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
