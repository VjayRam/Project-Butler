-- backend/db/migrations/0003_hash_ngo_ein.sql
-- EIN is now a one-way HMAC-SHA256 digest, not reversible Fernet ciphertext.
-- Same BYTEA storage, renamed to make the change of semantics explicit.
ALTER TABLE ngo_identity RENAME COLUMN ein_enc TO ein_hash;
