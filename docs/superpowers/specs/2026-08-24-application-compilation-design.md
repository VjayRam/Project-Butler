# Application Compilation & Submission — Design Spec

**Phase 2 of a larger platform.** Full platform vision: help NGOs/nonprofits find qualifying
corporate/government sponsors and grants (Phase 1, done), then compile and submit applications
for selected opportunities (this phase), then monitor for responses (Phase 3). This spec covers
Phase 2 only.

## Purpose

Starting from an NGO's ranked matches (Phase 1), let the NGO select a set of opportunities to
apply to, and have the system pull each opportunity's requirements, gather/validate the
supporting information and documents from the NGO's own data (profile, identity, connected
Google Drive), draft the application content, let the NGO review and approve it, and submit it —
either by sending an email directly or by walking the NGO through a manual portal submission.

## Users

Same multi-tenant NGO accounts as Phase 1. No new user types.

## Core Privacy Principle

Same hard boundary as Phase 1, extended to this phase's new data: **`ngo_identity` (decrypted
PII) must never be sent raw to any LLM call.** LLM calls only ever see `ngo_matching_profile`
data and requirement/opportunity text. Where drafted content needs to reference an identity fact
(org legal name, address, contact person, exact budget), the LLM is instructed to emit a
placeholder token (e.g. `{{legal_name}}`) instead of inventing or omitting the value. A separate,
non-AI code step later decrypts `ngo_identity` and performs literal placeholder substitution into
the final document — this is the only point where decrypted identity data and LLM-influenced
content ever touch, and no LLM call happens at that step. Any case where an identity fact must
indirectly inform an LLM call (not just appear in output) uses a hashed/encoded value, never the
raw value.

## Data Model

New tables, alongside Phase 1's `ngo_identity`, `ngo_matching_profile`, `opportunities`,
`matches`:

**`ngo_google_connection`** (per NGO, at most one active):
- `ngo_id`, `access_token_enc`, `refresh_token_enc` (encrypted like `ngo_identity` fields),
  `scopes`, `connected_at`, `revoked_at`

**`fund_applications`** (one row per NGO+opportunity the NGO chose to apply to):
- `id`, `ngo_id`, `opportunity_id`
- `status`: `gathering_requirements` | `validating` | `awaiting_user_info` | `drafting` |
  `pending_review` | `approved` | `submitted` | `needs_attention`
- `submission_method`: `email` | `portal_manual` (set once known, during requirements
  extraction)
- `submitted_at`

**`application_requirements`** (extracted per `fund_applications` row):
- `id`, `fund_application_id`
- `kind`: `document` | `narrative`
- `description` (e.g. "Letter of Support", "500-word statement of need")
- `constraints` (e.g. word/character limit, file format)
- `status`: `pending` | `satisfied` | `missing`

**`application_documents`** (generated or user-supplied files satisfying a requirement):
- `id`, `application_requirement_id`, `file_path`, `source`: `generated` | `user_uploaded`,
  `created_at`

**`missing_info_requests`** (created when validation can't resolve a requirement automatically):
- `id`, `fund_application_id`, `application_requirement_id`, `prompt_text`, `resolved_at`

## Google Integration

**OAuth scopes**: Drive readonly + Gmail modify (not Gmail send-only — the drafting flow needs
to create/save Gmail drafts before the user approves and sends them, not just fire-and-forget
send).

**Two entry points**, both converging on the same `ngo_google_connection` record:
- **Sign-up flow**: "Continue with Google" alongside email/password signup. Choosing Google
  requests the OAuth scopes as part of account creation, populates
  `ngo_google_connection` immediately, then proceeds to Onboarding to fill in NGO-specific
  details (EIN, legal name, address, mission, etc.) — unrelated to the OAuth grant itself.
  Choosing email/password skips Google entirely; `ngo_google_connection` doesn't exist yet.
- **Settings flow**: for accounts without a Google connection, a "Connect Google" action in
  Settings requests the same scopes and redirects back to Settings on completion.

Downstream code only checks "does `ngo_google_connection` exist for this NGO," regardless of
which flow created it. Google connection is optional at onboarding; fund selection is never
blocked by its absence. It becomes required at two points: entering `gathering_requirements`
(needs Drive search) and submission via the email path (needs Gmail modify) — both prompt to
connect if missing.

## Data Flow

1. **Selection**: from the Phase 1 dashboard, NGO selects one or more matches and submits for
   application. A `fund_applications` row is created per selected opportunity, status
   `gathering_requirements`.
2. **Requirements extraction** (per fund application):
   a. Re-fetch and fully parse the opportunity's `source_url`.
   b. LLM call extracts structured requirements (documents needed, narrative questions +
      limits, deadline, submission method, application steps) into `application_requirements`,
      same JSON-in/JSON-out prompt pattern as Phase 1's extraction.
   c. Supplementary web search (existing `SearchProvider` abstraction) fills gaps not covered
      by the source page (e.g. a linked application-guide PDF).
   d. `fund_applications.submission_method` is set from what's found (`email` or
      `portal_manual`).
3. **Validation** (status → `validating`):
   a. For each `document` requirement: keyword search the NGO's connected Drive
      (`fullText contains`, Drive API v3) for a likely match.
   b. For each `narrative` requirement or identity field: check whether
      `ngo_matching_profile`/`ngo_identity` already has what's needed.
   c. Anything unresolved creates a `missing_info_requests` row; status → `awaiting_user_info`.
   d. Once the user supplies the missing file/info in-app, the corresponding
      `application_requirements` row is marked `satisfied` and `missing_info_requests` marked
      resolved. When all requirements are satisfied, status → `drafting`.
4. **Drafting** (per requirement):
   a. Narrative requirements: LLM drafts text from `ngo_matching_profile` + requirement text
      only, using `{{token}}` placeholders for any identity reference. Over-limit output gets
      one automatic re-prompt with the limit restated, then a truncation warning if still over.
   b. Document requirements — "fill template" type: code parses the template's fillable fields,
      maps them to known profile/identity/drafted-narrative data, fills programmatically (no
      LLM in the DOCX manipulation itself). "Compose from scratch" type: LLM drafts full text
      with placeholders, code assembles it into a DOCX via a simple internal template.
   c. Placeholder substitution: a final deterministic code pass decrypts `ngo_identity` fields
      and performs literal `{{token}}` replacement into every generated document. No LLM call
      at this step.
   d. Output stored in `application_documents`, linked to its `application_requirements` row.
      Status → `pending_review`.
5. **Review**: per-fund screen — left panel lists requirements, right panel shows the selected
   requirement's content (document preview labeled with which requirement it satisfies, or a
   rich text editor for narrative content pre-loaded with placeholder-substituted text). Edits
   save directly (no re-draft needed). A "Regenerate" action re-runs drafting for one
   requirement. Approval is per-fund and independent — approving one fund's application doesn't
   block on others still under review.
6. **Submission** (status → `submitted`):
   - **Email path**: composes an email (recipient from extracted requirements, subject/body
     drafted via the same placeholder-then-substitute pattern) with generated documents
     attached, sends via the connected Gmail account. Sent-message metadata (recipient, subject,
     timestamp, message-id) stored against the `fund_applications` row.
   - **Portal path**: user is walked to the funder's portal with compiled data/documents shown
     alongside for manual entry; the system does not auto-fill or watch the browser in this
     phase. The user marks the application "submitted" in-app once done.
7. **Tracker**: `fund_applications.status` (plus `submitted_at`/`submission_method`) is itself
   the tracker — no separate table. A dashboard view lists in-flight and submitted applications
   across funds, reusing the Phase 1 list+detail pattern.

## Error Handling

- Each pipeline stage (extraction, validation, drafting) uses the same per-unit bounded-retry
  pattern as Phase 1 (max 2 retries), isolated per fund application so one broken opportunity
  page doesn't stall the batch.
- A fund application that fails a stage after retries moves to `needs_attention` with the error
  surfaced in-app, rather than silently stalling (per the Phase 1 lesson where a swallowed
  exception masked a real failure).

## Testing

- Unit tests per service function: requirements-extraction parsing, validation matching logic,
  placeholder substitution, template field-filling.
- Unit test verifying `ngo_identity` fields never appear in any LLM/search request payload for
  this phase's new call sites (same security-critical invariant as Phase 1, extended).
- Integration test for one full fund application run (extraction → validation → drafting →
  placeholder substitution) against mocked LLM/search/Drive providers.
- Manual smoke test of selection → review → submission (both email and portal paths).

## Out of Scope — Phase 4 (Enhancements)

- Live/automated browser-assisted portal filling (this phase is user-driven manual submission
  for the portal path; automation is a future enhancement).
- Semantic/vector search over Drive documents (this phase uses Drive's native keyword/full-text
  search only).
- ZIP-file upload as an alternate NGO document source, with storage and indexing.
- Email-based internal notifications for missing info (this phase surfaces missing-info requests
  in-app only).
- NGO Preference Memory: a per-NGO store (`ngo_preferences`) capturing writing-style corrections,
  reusable content, and exclusion rules, updated automatically by diffing AI drafts against user
  review edits (plus a manual "always write it this way" override), consumed during drafting to
  personalize future output. Deferred as a system-wide learning layer on top of this phase's
  deterministic pipeline.
