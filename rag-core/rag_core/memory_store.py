"""
Persona-scoped PostgreSQL + pgvector memory store shared by all RAG services.

Connects to the shared `user_memories` table (scoped by `persona` so OtakuAI,
Dark Archive, and Omniverse memories never bleed across apps). Degrades
gracefully to None when PostgreSQL or psycopg is unavailable.
"""

import logging
from typing import Optional

log = logging.getLogger("rag-core-memory-store")

MEMORY_SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS user_memories (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    persona       TEXT NOT NULL DEFAULT 'omniverse',
    user_id       TEXT NOT NULL,
    universe      TEXT NOT NULL DEFAULT 'all',
    memory_type   TEXT NOT NULL DEFAULT 'fact',
    content       TEXT NOT NULL,
    importance    REAL NOT NULL DEFAULT 0.6,
    embedding     vector(768),
    access_count  INT  NOT NULL DEFAULT 0,
    last_accessed TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_from    TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_until   TIMESTAMPTZ
);

ALTER TABLE user_memories ADD COLUMN IF NOT EXISTS persona TEXT NOT NULL DEFAULT 'omniverse';

CREATE INDEX IF NOT EXISTS idx_memories_persona_active
    ON user_memories (persona, user_id, universe) WHERE valid_until IS NULL;
CREATE INDEX IF NOT EXISTS idx_memories_emb
    ON user_memories USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
"""


class PGMemoryStore:
    """Lightweight pgvector memory store scoped to a single `persona`."""

    def __init__(self, database_url: str, persona: str, min_size: int = 1, max_size: int = 4) -> None:
        self.database_url = database_url
        self.persona      = persona
        self._pool        = None
        self._min_size    = min_size
        self._max_size    = max_size

    @classmethod
    def try_open(cls, database_url: str, persona: str) -> Optional["PGMemoryStore"]:
        """Best-effort connect + ensure schema. Returns None if Postgres is offline."""
        if not database_url:
            return None
        store: Optional["PGMemoryStore"] = None
        try:
            store = cls(database_url, persona)
            store.open()
            store.ensure_schema()
            return store
        except Exception as e:
            if store is not None:
                try:
                    store.close()
                except Exception:
                    pass
            log.warning(f"[{persona}] PGMemoryStore unavailable (continuing without long-term memory): {e}")
            return None

    def open(self) -> None:
        if self._pool is not None:
            return
        from psycopg_pool import ConnectionPool
        from pgvector.psycopg import register_vector

        def _configure(conn) -> None:
            register_vector(conn)

        self._pool = ConnectionPool(
            conninfo=self.database_url,
            min_size=self._min_size,
            max_size=self._max_size,
            configure=_configure,
            open=True,
        )
        try:
            self._pool.wait(timeout=5.0)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def ensure_schema(self) -> None:
        assert self._pool is not None
        with self._pool.connection(timeout=5.0) as conn:
            with conn.cursor() as cur:
                cur.execute(MEMORY_SCHEMA_SQL)
            conn.commit()

    def search_memories(
        self,
        user_id: str,
        query_embedding: Optional[list[float]],
        universe: str = "all",
        limit: int = 15,
    ) -> list[dict]:
        if self._pool is None or not user_id:
            return []
        uni = universe or "all"
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if query_embedding is not None:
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
                        (query_embedding, self.persona, user_id, uni, uni, query_embedding, limit),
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
                        (self.persona, user_id, uni, uni, limit),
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
                    "UPDATE user_memories SET access_count = access_count + 1, last_accessed = now() WHERE id = ANY(%s::uuid[])",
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
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (self.persona, user_id, universe or "all", memory_type or "fact",
                     content.strip(), float(importance), embedding),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def close_memory(self, memory_id: str, user_id: str) -> bool:
        if self._pool is None or not memory_id or not user_id:
            return False
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE user_memories SET valid_until = now() WHERE id = %s::uuid AND persona = %s AND user_id = %s AND valid_until IS NULL",
                    (memory_id, self.persona, user_id),
                )
                changed = cur.rowcount > 0
            conn.commit()
        return changed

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
        """Atomically close an existing memory and insert its replacement in a single transaction."""
        if self._pool is None or not old_memory_id or not user_id or not content.strip():
            return None
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE user_memories SET valid_until = now() WHERE id = %s::uuid AND persona = %s AND user_id = %s AND valid_until IS NULL",
                    (old_memory_id, self.persona, user_id),
                )
                cur.execute(
                    """
                    INSERT INTO user_memories (persona, user_id, universe, memory_type, content, importance, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id::text
                    """,
                    (self.persona, user_id, universe or "all", memory_type or "fact",
                     content.strip(), float(importance), embedding),
                )
                row = cur.fetchone()
            conn.commit()
        return row[0] if row else None

    def clear_memories(self, user_id: str, universe: Optional[str] = None) -> int:
        if self._pool is None or not user_id:
            return 0
        with self._pool.connection(timeout=2.0) as conn:
            with conn.cursor() as cur:
                if universe:
                    cur.execute(
                        "UPDATE user_memories SET valid_until = now() WHERE persona = %s AND user_id = %s AND universe = %s AND valid_until IS NULL",
                        (self.persona, user_id, universe),
                    )
                else:
                    cur.execute(
                        "UPDATE user_memories SET valid_until = now() WHERE persona = %s AND user_id = %s AND valid_until IS NULL",
                        (self.persona, user_id),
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
        where = ["persona = %s", "user_id = %s"]
        params: list = [self.persona, user_id]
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
