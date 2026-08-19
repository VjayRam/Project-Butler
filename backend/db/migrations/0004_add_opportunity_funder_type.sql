-- backend/db/migrations/0004_add_opportunity_funder_type.sql
ALTER TABLE opportunities
  ADD COLUMN funder_type TEXT CHECK (funder_type IN ('government', 'corporate', 'individual'));
