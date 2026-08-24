# Semantic Search over Drive Documents — Design Spec

**Phase 4 enhancement**, building on Phase 2's Drive keyword-search validation step.

## Purpose

Improve Phase 2's requirement→document matching (currently Drive's native `fullText contains`
keyword search) with semantic/embedding-based search, so a requirement like "proof of
tax-exempt status" can match a file titled `501c3_letter_2023.pdf` even without shared keywords.

## Users

Same multi-tenant NGO accounts as prior phases.

## Core Privacy Principle

Document content is the NGO's own material (already implicitly trusted at the level Drive access
itself is granted) — this doesn't cross the `ngo_identity` boundary. Embeddings are generated
from document text/chunks, not from `ngo_identity` fields.

## Data Model

New table `drive_document_embeddings`:
- `id`, `ngo_id`, `drive_file_id`, `chunk_index`, `chunk_text`, `embedding` (pgvector, same
  384-dim hashed approach as Phase 1's `embed_text`, swappable for a real model later),
  `indexed_at`, `drive_file_modified_at` (for staleness detection)

## Data Flow

1. On Google connection (or on a periodic re-index job, daily), list the NGO's Drive files via
   the Drive API, and for each file not yet indexed or modified since `drive_file_modified_at`:
   download content, chunk into paragraph-sized segments, embed each chunk via `embed_text`,
   upsert into `drive_document_embeddings`.
2. Phase 2's validation step, for each `document` requirement, embeds the requirement
   description and does a pgvector cosine-similarity search against `drive_document_embeddings`
   for that NGO, in addition to (not replacing) the existing keyword search — the two signals
   are combined (e.g. keyword match found OR top semantic match above a confidence threshold)
   to decide if a requirement is satisfied.
3. A matched chunk's parent `drive_file_id` is what actually gets attached/referenced as the
   satisfying document, same as the keyword-search path today.

## Error Handling

- Per-file indexing failures (unreadable format, download error) are logged and skipped, not
  fatal to the indexing run — same isolated per-unit pattern as prior phases.
- If semantic search is unavailable (no embeddings indexed yet, e.g. right after first Google
  connection), validation falls back to keyword-only search rather than blocking.

## Testing

- Unit tests for chunking and embedding logic.
- Unit tests for the combined keyword+semantic decision logic.
- Integration test of one indexing run against a mocked Drive file list/content, and one
  validation lookup against the resulting embeddings.

## Out of Scope

- Real embedding models (OpenAI/Cohere/etc.) — this reuses Phase 1's hashed bag-of-words
  approach for consistency; swapping in a real model is a follow-up, not blocked by this design.
- Re-indexing triggered by real-time Drive webhooks (this uses periodic/on-connection indexing).
