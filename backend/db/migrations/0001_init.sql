-- backend/db/migrations/0001_init.sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE ngo_clusters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cause_area TEXT NOT NULL,
    geography_bucket TEXT NOT NULL,
    UNIQUE (cause_area, geography_bucket)
);

CREATE TABLE ngo_matching_profile (
    ngo_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mission_statement TEXT NOT NULL,
    cause_area TEXT NOT NULL,
    geography_bucket TEXT NOT NULL,
    org_type TEXT NOT NULL,
    budget_range TEXT NOT NULL,
    org_size_bucket TEXT NOT NULL,
    past_grants TEXT,
    cluster_id UUID REFERENCES ngo_clusters(id),
    profile_embedding vector(384),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ngo_identity (
    ngo_id UUID PRIMARY KEY REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    legal_name_enc BYTEA NOT NULL,
    ein_enc BYTEA,
    address_enc BYTEA,
    contact_email_enc BYTEA,
    contact_phone_enc BYTEA,
    exact_budget_enc BYTEA,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opportunities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_url TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL CHECK (source_type IN ('structured_feed', 'ai_research')),
    funder_name TEXT,
    title TEXT NOT NULL,
    description TEXT,
    deadline DATE,
    eligibility_criteria TEXT,
    funding_amount TEXT,
    cause_tags TEXT[],
    geography_scope TEXT,
    description_embedding vector(384),
    content_hash TEXT,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE seen_urls (
    url TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE source_sync_state (
    source_name TEXT PRIMARY KEY,
    last_synced_at TIMESTAMPTZ
);

CREATE TABLE cluster_query_state (
    cluster_id UUID PRIMARY KEY REFERENCES ngo_clusters(id) ON DELETE CASCADE,
    last_run_at TIMESTAMPTZ
);

CREATE TABLE matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ngo_id UUID NOT NULL REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    opportunity_id UUID NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    fit_score INTEGER NOT NULL CHECK (fit_score BETWEEN 0 AND 100),
    rationale TEXT NOT NULL,
    eligibility_flags JSONB NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'applied', 'dismissed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ngo_id, opportunity_id)
);
