# NGO Preference Memory — Design Spec

**Phase 4 enhancement**, a personalization layer on top of Phase 2's drafting pipeline.

## Purpose

Let the system learn from how an NGO edits AI-drafted content over time, so future drafts
(narratives, and potentially future response suggestions) increasingly match the NGO's actual
voice, recurring content, and exclusion preferences instead of starting cold on every
application.

## Users

Same multi-tenant NGO accounts as prior phases.

## Core Privacy Principle

Same boundary as prior phases: entries stored in this memory must not carry raw `ngo_identity`
values into future LLM prompts. Any `content_reuse` entry is placeholder-tokenized (identity
values replaced with `{{token}}` form) at capture time, the same way Phase 2's drafted output is
— so retrieval and prompt-injection of a stored preference never reintroduces raw identity data.

## Data Model

New table `ngo_preferences`:
- `id`, `ngo_id`
- `category`: `style` | `content_reuse` | `exclusion_rule`
- `content` (text; placeholder-tokenized for `content_reuse` entries)
- `content_embedding` (pgvector, for relevance retrieval against a given requirement's text)
- `source`: `auto_inferred` | `manual`
- `confidence` (float; meaningful only for `auto_inferred` entries)
- `times_reinforced` (int, default 0)
- `created_at`, `updated_at`

## Data Flow

1. **Automatic inference**: after a Phase 2 review-edit is saved, a background step diffs the
   AI draft against the user's final saved text and asks the LLM to summarize the delta as zero
   or more preference candidates (e.g. "prefers active voice," "always mentions youth-mentorship
   stat X," "shortens boilerplate legal disclaimers"). Candidates are embedded and compared via
   cosine similarity against existing `ngo_preferences` rows for that NGO; a close match bumps
   `times_reinforced` and refreshes `confidence` instead of inserting a duplicate; otherwise a
   new row is inserted with `source: auto_inferred`.
2. **Manual capture**: an "always write it this way" action on a review paragraph inserts a row
   directly with `source: manual`, no confidence field needed (manual entries are never pruned).
3. **Consumption**: Phase 2's narrative drafting prompt is augmented with the NGO's top-N most
   relevant preference entries, retrieved by embedding the current requirement's text and doing
   a cosine-similarity lookup against `content_embedding`.
4. **Decay**: `auto_inferred` entries with low confidence and no reinforcement after N
   applications become candidates for exclusion from retrieval (confidence lowered toward a
   floor) — never hard-deleted, since a dormant preference may resurface later.

## Error Handling

- A failed inference pass (LLM error) is logged and skipped for that edit — it never blocks the
  review-save itself, since inference is a background enrichment step, not part of the critical
  path.

## Testing

- Unit tests for the near-duplicate detection logic (embedding-similarity threshold for merging
  vs inserting a new preference).
- Unit test verifying `content_reuse` entries are placeholder-tokenized before storage (no raw
  `ngo_identity` value ever lands in `content`).
- Integration test of one full cycle: draft → edit → inferred preference → retrieved and
  injected into a subsequent draft for a similar requirement.

## Out of Scope

- Cross-NGO learning (each NGO's preference memory is fully isolated; no shared/global model).
- Preference memory feeding into [[2026-08-24-response-monitoring-design]]'s suggested-next-step
  generation (scoped to Phase 2 drafting only for this design; could extend later).
