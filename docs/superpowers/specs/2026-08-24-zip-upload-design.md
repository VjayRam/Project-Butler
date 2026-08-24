# ZIP Upload Document Source — Design Spec

**Phase 4 enhancement**, an alternate document source to Google Drive for NGOs that don't want to
connect Drive.

## Purpose

Let an NGO upload a ZIP file of its own documents (grant materials, financials, letters, etc.)
as a document source for Phase 2's requirement validation, indexed the same way Drive documents
are (via [[2026-08-24-drive-semantic-search-design]]'s embedding pipeline), without requiring a
Google connection.

## Users

Same multi-tenant NGO accounts as prior phases.

## Core Privacy Principle

Same as Drive documents: uploaded file content is the NGO's own material, already implicitly
trusted at upload; this doesn't cross the `ngo_identity` boundary. Embeddings are generated from
document text, not from `ngo_identity` fields.

## Data Model

New table `ngo_uploaded_documents`:
- `id`, `ngo_id`, `original_filename`, `storage_path`, `file_type`, `uploaded_at`

Reuses `drive_document_embeddings`'s structure for indexing (or a parallel
`uploaded_document_embeddings` table with the same shape, keyed to `ngo_uploaded_documents.id`
instead of `drive_file_id`) — same chunk/embed approach either way.

## Data Flow

1. NGO uploads a ZIP via Settings. Server extracts it, validates each contained file (type/size
   limits), and stores each as a row in `ngo_uploaded_documents` with the file saved to
   object storage.
2. Each stored file is immediately indexed through the same chunk/embed pipeline as Drive
   documents.
3. Phase 2's validation step, when searching for a document to satisfy a requirement, searches
   across both `drive_document_embeddings` and the uploaded-document embeddings for that NGO
   (if both sources are present) — the two sources aren't mutually exclusive.

## Error Handling

- Per-file extraction/indexing failures inside the ZIP are logged and skipped, not fatal to the
  rest of the batch.
- ZIP files exceeding a size/file-count limit are rejected up front with a clear in-app message
  rather than partially processed.

## Testing

- Unit tests for ZIP extraction and per-file validation (type/size limits).
- Unit test verifying validation search correctly merges results across Drive and uploaded
  sources.
- Integration test of one upload→extract→index cycle against a small fixture ZIP.

## Out of Scope

- Automatic de-duplication between a ZIP-uploaded file and an equivalent Drive file (treated as
  independent sources; both may surface as candidates).
- Folder-structure-aware organization of uploaded files (flat storage, indexed by content only).
