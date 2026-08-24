# Response Monitoring — Design Spec

**Phase 3 of a larger platform.** Full platform vision: help NGOs/nonprofits find qualifying
corporate/government sponsors and grants (Phase 1, done), compile and submit applications
(Phase 2), then monitor for responses to submitted applications (this phase). This spec covers
Phase 3 only.

## Purpose

For each submitted application, watch the NGO's connected Gmail inbox — scoped strictly to the
relevant funder's sender address/domain — for replies, surface them to the user with an
LLM-suggested next step, and let the user decide how to act. No automated reply/negotiation;
this phase is detection + summarization + suggestion only.

## Users

Same multi-tenant NGO accounts as Phases 1-2. No new user types.

## Core Privacy Principle

Extends the Phase 1/2 boundary: `ngo_identity` (decrypted PII) must never be sent raw to an LLM
call. Funder reply emails often quote the NGO's own submitted content back (org name, address,
contact person, etc.), so before any reply body is sent to the summarization LLM call, it is
scrubbed — every known `ngo_identity` field value for that NGO is matched and replaced with its
hashed/encoded form (`hash_field`, same mechanism as Phase 1) in the LLM-facing copy. The raw
reply body, unscrubbed, is still stored in the database (it's the funder's own message) — only
the copy sent to the LLM is scrubbed.

## Data Model

New tables, alongside Phase 1/2's `ngo_identity`, `ngo_matching_profile`, `fund_applications`:

**`submission_watches`** (one per `fund_applications` row once it reaches `submitted`):
- `id`, `fund_application_id`, `sender_filter` (funder contact email or domain pattern, e.g.
  `*@ngo.gov`, captured from the application's requirements/submission data),
  `last_checked_at`, `status`: `watching` | `reply_received` | `stopped`

**`application_replies`** (one per matched email found):
- `id`, `fund_application_id`, `gmail_message_id`, `received_at`, `body` (raw, as received),
  `suggested_next_step` (LLM-generated), `read_at` (user-acknowledgment timestamp)

## Data Flow

1. Daily scheduled job (same APScheduler pattern as Phases 1-2) iterates all
   `submission_watches` rows with status `watching`.
2. For each, runs a scoped Gmail search — `from:{sender_filter} after:{submitted_at}` — never a
   general inbox scan; only threads matching that filter, only messages after the application's
   submission timestamp.
3. New matching messages not already present in `application_replies` (deduped by
   `gmail_message_id`) are stored with their raw body.
4. Before summarization: decrypt this NGO's `ngo_identity` field values and do a literal
   match-and-replace over the reply body, substituting each matched value with its hashed/encoded
   form. The scrubbed copy — not the raw body — is sent to the LLM, which summarizes the reply
   and suggests a next step (e.g. "reapply with requested changes," "no action needed, awaiting
   decision," "prepare additional documents X, Y"). Result stored as `suggested_next_step`.
5. `submission_watches.status` → `reply_received`; the application's dashboard entry surfaces
   the reply and suggested next step. The user reads it and acts manually — reply outside the
   system, mark the fund application `needs_reapplication` (looping back into Phase 2's flow), or
   mark it `closed`.
6. Watching continues at daily cadence indefinitely until the user closes/resolves the
   application or manually stops the watch (`submission_watches.status` → `stopped`).

## Error Handling

- Same per-unit isolated bounded-retry pattern as prior phases (max 2 retries): one broken Gmail
  query or LLM call doesn't block other watches in the same run.
- A watch that fails repeatedly is left at `watching` with the error logged (not silently
  stalled) rather than being auto-stopped, so a transient Gmail API issue doesn't permanently
  drop monitoring for that application.

## Testing

- Unit tests for `sender_filter` query construction (exact address vs domain-pattern forms).
- Unit tests for reply-storage dedup logic (`gmail_message_id`) and the identity-scrubbing
  match-and-replace step (verify scrubbed copy never contains a raw `ngo_identity` value, same
  security-critical invariant style as Phases 1-2).
- Integration test for one watch cycle (scoped search → dedup → scrub → summarize → store)
  against mocked Gmail search and LLM providers.

## Out of Scope — Phase 4 (Enhancements)

- Automated reply/negotiation (this phase surfaces suggestions only; the user always acts
  manually).
- Real-time push notifications (Gmail pub/sub webhooks) in place of daily polling.
- Classifying reply sentiment/outcome with structured confidence scoring beyond a free-text
  suggested next step.
