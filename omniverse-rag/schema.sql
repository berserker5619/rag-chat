-- Omniverse unified PostgreSQL + pgvector schema
-- Stores chunks, 768-dim nomic-embed-text vectors, full-text tsvector, and the ContinuityGraph.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
    id         TEXT PRIMARY KEY,
    universe   TEXT NOT NULL,
    continuity TEXT NOT NULL,
    source     TEXT NOT NULL,
    text       TEXT NOT NULL,
    embedding  vector(768),
    tsv        tsvector GENERATED ALWAYS AS (
                   to_tsvector('english', coalesce(source, '') || ' ' || coalesce(text, ''))
               ) STORED
);

CREATE TABLE IF NOT EXISTS entities (
    norm_key     TEXT NOT NULL,
    display_name TEXT NOT NULL,
    universe     TEXT NOT NULL,
    continuity   TEXT NOT NULL,
    PRIMARY KEY (norm_key, universe, continuity)
);

CREATE INDEX IF NOT EXISTS idx_chunks_uni_cont ON chunks (universe, continuity);
CREATE INDEX IF NOT EXISTS idx_chunks_unembedded ON chunks (universe) WHERE embedding IS NULL;
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS idx_entities_key ON entities (norm_key);
CREATE INDEX IF NOT EXISTS idx_entities_uni ON entities (universe);
CREATE INDEX IF NOT EXISTS idx_chunks_emb_hnsw ON chunks
    USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- Long-term semantic & episodic context memory (bi-temporal, per persona & user)
CREATE TABLE IF NOT EXISTS user_memories (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    persona       TEXT NOT NULL DEFAULT 'omniverse',
    user_id       TEXT NOT NULL,
    universe      TEXT NOT NULL DEFAULT 'all',
    memory_type   TEXT NOT NULL DEFAULT 'fact',  -- preference | fact | spoiler_boundary | episode
    content       TEXT NOT NULL,
    importance    REAL NOT NULL DEFAULT 0.6,
    embedding     vector(768),
    access_count  INT  NOT NULL DEFAULT 0,
    last_accessed TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_from    TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_until   TIMESTAMPTZ                    -- NULL = active; timestamp = superseded/deleted
);

ALTER TABLE user_memories ADD COLUMN IF NOT EXISTS persona TEXT NOT NULL DEFAULT 'omniverse';

CREATE INDEX IF NOT EXISTS idx_memories_active ON user_memories (persona, user_id, universe)
    WHERE valid_until IS NULL;
CREATE INDEX IF NOT EXISTS idx_memories_emb ON user_memories
    USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
