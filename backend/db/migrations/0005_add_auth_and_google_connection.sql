-- backend/db/migrations/0005_add_auth_and_google_connection.sql
-- Links each NGO profile to exactly one Supabase Auth user, and adds storage
-- for encrypted Drive/Gmail OAuth tokens once an NGO connects Google.

ALTER TABLE ngo_matching_profile
    ADD COLUMN auth_user_id UUID UNIQUE REFERENCES auth.users(id);

-- Backfill is not applicable: this is a new column on a table with no
-- pre-existing rows created outside a real auth flow (Phase 1 dev data, if
-- any, must be re-onboarded through the new signup flow).
ALTER TABLE ngo_matching_profile
    ALTER COLUMN auth_user_id SET NOT NULL;

CREATE TABLE ngo_google_connection (
    ngo_id UUID PRIMARY KEY REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    access_token_enc BYTEA NOT NULL,
    refresh_token_enc BYTEA,
    scopes TEXT NOT NULL,
    connected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at TIMESTAMPTZ
);
