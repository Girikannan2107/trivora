-- Project Echo (TRIVORA 2026)
-- Supabase PostgreSQL + pgvector Schema (3 Core Tables)

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Documents: Raw and translated organizational artifacts
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'pptx', 'transcript', 'scan', 'text')),
    project_name TEXT NOT NULL,
    team_name TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'Unknown',
    original_language TEXT NOT NULL DEFAULT 'en',
    raw_text TEXT NOT NULL,
    translated_text TEXT NOT NULL,
    doc_date TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- 2. Memories: Extracted high-level institutional knowledge units
CREATE TABLE IF NOT EXISTS memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    memory_type TEXT NOT NULL CHECK (memory_type IN ('DECISION', 'REJECTED_DECISION', 'PROBLEM_SOLUTION', 'CONSTRAINT_CHANGE')),
    summary TEXT NOT NULL,
    rationale_or_constraint TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUPERSEDED', 'REVOKED_CANDIDATE')),
    project_name TEXT NOT NULL,
    team_name TEXT NOT NULL,
    memory_date TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    confidence_score DOUBLE PRECISION NOT NULL CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0),
    embedding vector(768) NOT NULL
);

-- 3. Edges: Directed evolution & causal links between memories (append-only history)
CREATE TABLE IF NOT EXISTS edges (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_memory_id UUID NOT NULL REFERENCES memories(id) ON DELETE RESTRICT,
    target_memory_id UUID NOT NULL REFERENCES memories(id) ON DELETE RESTRICT,
    relation_type TEXT NOT NULL CHECK (relation_type IN ('SUPERSEDES', 'SOLVES', 'INVALIDATES_CONSTRAINT', 'RELATED_TO')),
    reasoning TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Vector & relational indexes
CREATE INDEX IF NOT EXISTS idx_memories_embedding
    ON memories USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

CREATE INDEX IF NOT EXISTS idx_memories_project ON memories (project_name);
CREATE INDEX IF NOT EXISTS idx_memories_status ON memories (status);
CREATE INDEX IF NOT EXISTS idx_memories_type ON memories (memory_type);
CREATE INDEX IF NOT EXISTS idx_edges_source ON edges (source_memory_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON edges (target_memory_id);

-- pgvector cosine similarity RPC for Supabase REST / SQL calls
CREATE OR REPLACE FUNCTION match_memories(
    query_embedding vector(768),
    match_threshold DOUBLE PRECISION DEFAULT 0.50,
    match_count INT DEFAULT 15
)
RETURNS TABLE (
    id UUID,
    document_id UUID,
    memory_type TEXT,
    summary TEXT,
    rationale_or_constraint TEXT,
    status TEXT,
    project_name TEXT,
    team_name TEXT,
    memory_date TIMESTAMP WITH TIME ZONE,
    confidence_score DOUBLE PRECISION,
    similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE
AS $$
    SELECT
        m.id,
        m.document_id,
        m.memory_type,
        m.summary,
        m.rationale_or_constraint,
        m.status,
        m.project_name,
        m.team_name,
        m.memory_date,
        m.confidence_score,
        1 - (m.embedding <=> query_embedding) AS similarity
    FROM memories m
    WHERE 1 - (m.embedding <=> query_embedding) >= match_threshold
    ORDER BY m.embedding <=> query_embedding
    LIMIT match_count;
$$;

-- Supabase API role grants (required for PostgREST / sb_secret_ / service_role access)
GRANT USAGE ON SCHEMA public TO postgres, anon, authenticated, service_role;
GRANT ALL PRIVILEGES ON TABLE documents, memories, edges TO postgres, service_role;
GRANT SELECT, INSERT, UPDATE ON TABLE documents, memories, edges TO authenticated;
GRANT EXECUTE ON FUNCTION match_memories(vector(768), DOUBLE PRECISION, INT) TO postgres, anon, authenticated, service_role;
