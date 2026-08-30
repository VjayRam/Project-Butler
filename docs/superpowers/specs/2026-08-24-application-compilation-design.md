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

**EIN becomes reversible, but only within the placeholder-substitution step.** Phase 1 stored EIN
as `ein_hash` (one-way HMAC) only — sufficient for a "has EIN" flag, but unable to supply the
literal value applications frequently need to display (e.g. "EIN: 12-3456789" on a form). This
phase adds `ngo_identity.ein_enc`, encrypted the same reversible way as `legal_name_enc`/
`address_enc`. `ein_hash` is unchanged and kept alongside it. `ein_enc` is decrypted in exactly
one place — the same deterministic, non-AI placeholder-substitution pass that already decrypts
`legal_name_enc`/`address_enc` — and never appears in an LLM prompt, a Drive search query, a log,
or an API response to the frontend (Settings continues to show `has_ein: bool` only). See Data
Flow step 2c and the EIN Reversibility subsection below.

## Data Model

New tables, alongside Phase 1's `ngo_identity`, `ngo_matching_profile`, `opportunities`,
`matches`:

**`ngo_identity`** (existing Phase 1 table, one column added):
- `ein_enc: bytes | None` — reversible encryption of the EIN, same scheme as `legal_name_enc`/
  `address_enc`. Additive alongside the existing `ein_hash` (unchanged); set together whenever an
  EIN is supplied via onboarding or Settings profile-edit. Never exposed via any API response —
  Settings still reports `has_ein: bool` only. Decrypted only by the placeholder-substitution step
  (Data Flow step 2c).

**`ngo_google_connection`** (per NGO, at most one active):
- `ngo_id`, `access_token_enc`, `refresh_token_enc` (encrypted like `ngo_identity` fields),
  `scopes`, `connected_at`, `revoked_at`

**`fund_applications`** (one row per NGO+opportunity the NGO chose to apply to):
- `id`, `ngo_id`, `opportunity_id`
- `batch_id` (UUID, not unique — groups the sibling applications created by one "Apply" click;
  indexed for the batch-progress lookup)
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
- `resolved_text` (nullable — a `narrative` requirement's user-supplied answer when the profile
  didn't have it; drafting reads this first, falling back to profile data as before)

**`application_documents`** (generated or user-supplied files satisfying a requirement):
- `id`, `application_requirement_id`, `file_path`
- `source`: `generated` | `user_uploaded` | `drive_matched` | `user_provided_text`
- `drive_file_id`, `drive_file_name` (nullable — populated only when `source: drive_matched`,
  whether auto-matched during validation or manually picked by the user; lets the review UI and
  progress view show provenance, e.g. "Letter of Support — matched from Drive: `letter.pdf`")
- `created_at`

**`missing_info_requests`** (created when validation can't resolve a requirement automatically):
- `id`, `fund_application_id`, `application_requirement_id`, `prompt_text`, `resolved_at`

**`notifications`** (net-new, minimal — polled by the frontend, not pushed):
- `id`, `ngo_id`, `kind` (`missing_info` | `batch_ready_for_review`), `message`, `related_id`
  (a `batch_id` or `fund_application_id`, depending on `kind`), `read_at`, `created_at`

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

The pipeline is organized into three phases — **Gathering**, **Compiling**, **Applying** — driven
by user events (an "Apply" click, a missing-info resolution, a review approval), not a scheduled
sweep. Each application progresses independently within its batch; one blocked or failed
application never stalls its siblings.

### 0. Selection & trigger

From the Phase 1 dashboard, the NGO multi-selects matches and clicks "Apply." A single `batch_id`
is generated for the click; one `fund_applications` row is created per selected match, all
sharing that `batch_id`, status `gathering_requirements`. An async background task is kicked off
immediately per application (event-triggered, not polled — this is a user-initiated action the
NGO is typically waiting on).

### 1. Gathering (per application)

a. Re-fetch and fully parse the opportunity's `source_url`.
b. LLM call extracts structured requirements (documents needed, narrative questions + limits,
   deadline, submission method, application steps) into `application_requirements`, same
   JSON-in/JSON-out prompt pattern as Phase 1's extraction.
c. Supplementary web search (existing `SearchProvider` abstraction) fills gaps not covered by
   the source page (e.g. a linked application-guide PDF).
d. `fund_applications.submission_method` is set from what's found (`email` or `portal_manual`).
e. Status → `validating`. For each `document` requirement: keyword search the NGO's connected
   Drive (`fullText contains`, Drive API v3) for a likely match — a hit creates an
   `application_documents` row with `source: drive_matched` plus `drive_file_id`/
   `drive_file_name`. For each `narrative` requirement or identity field: check whether
   `ngo_matching_profile`/`ngo_identity` already has what's needed — for an EIN requirement
   specifically, this is an existence check only (`ein_enc IS NOT NULL`), never a decrypt; the
   actual value isn't touched until placeholder substitution in step 2c.
f. Anything unresolved creates a `missing_info_requests` row; status → `awaiting_user_info`; a
   `notifications` row (`kind: missing_info`) is created so the NGO sees "N items need your
   input for &lt;opportunity&gt;." Other applications in the batch keep moving independently.
g. **Missing-info resolution** (in-app, per open `missing_info_requests` row, all reachable from
   a "Needs your input" view linked off the notification and off the batch-progress view):
   - `document` requirement — three ways to resolve: **upload a file** (stored as
     `application_documents`, `source: user_uploaded`); **pick from Drive** (same Drive search
     the auto-match uses, but user-browsed — for when the keyword search missed it; stored as
     `source: drive_matched` with the same provenance fields as an auto-match, just
     human-confirmed); or **type it in** (plain text box; assembled into a document via the same
     internal template the "compose from scratch" drafting path uses, no LLM involved since it's
     verbatim user text; stored as `source: user_provided_text`).
   - `narrative` requirement — a plain text box; saved to `application_requirements.resolved_text`
     (drafting reads this first, falling back to profile data). One-off per application — not
     written back to `ngo_matching_profile`; reusable answer memory is the deferred Phase 4
     "NGO Preference Memory" enhancement, out of scope here.
   - On any resolution: the requirement → `satisfied`, its `missing_info_requests` row →
     `resolved_at` set. When the last open item for an application clears, it auto-resumes into
     Compiling — no separate "continue" action.
h. Once every requirement is `satisfied` (whether auto-resolved or user-resolved), status →
   `drafting` and the application enters Compiling.

### 2. Compiling (per application, once Gathering is fully satisfied)

a. Narrative requirements: LLM drafts text from `ngo_matching_profile` + requirement text
   (+ any `resolved_text` from missing-info answers) only, using `{{token}}` placeholders for
   any identity reference. Over-limit output gets one automatic re-prompt with the limit
   restated, then a truncation warning if still over.
b. Document requirements — "fill template" type: code parses the template's fillable fields,
   maps them to known profile/identity/drafted-narrative data, fills programmatically (no LLM in
   the DOCX manipulation itself). "Compose from scratch" type: LLM drafts full text with
   placeholders, code assembles it into a DOCX via a simple internal template.
c. Placeholder substitution: a final deterministic code pass decrypts `ngo_identity` fields
   (including `ein_enc` for `{{ein}}`) and performs literal `{{token}}` replacement into every
   generated document. No LLM call at this step. If `ein_enc IS NULL` (no EIN on file at all),
   `{{ein}}` can't be resolved here — that case was already caught at Gathering step 1e's
   existence check and routed to missing-info, so by this point it's always resolvable.
d. Output stored in `application_documents` (`source: generated`), linked to its
   `application_requirements` row. Status → `pending_review`.
e. **Batch review gate**: reaching `pending_review` (or `needs_attention`) does not by itself
   surface a review request. After each application lands in one of those states, check whether
   every sibling sharing its `batch_id` has also reached a terminal-for-this-stage state; once
   the whole batch has, create one `notifications` row (`kind: batch_ready_for_review`) covering
   the batch, rather than one per application.

**Progress visibility**: `GET /applications/batches/{batch_id}` aggregates the batch's
`fund_applications` by status (e.g. "3 compiled, 1 in progress, 1 awaiting your input") and, per
application, lists its requirements with each one's resolution source (auto-matched from Drive,
user-uploaded, typed in, drafted). The frontend polls this while a batch is active and stops once
the batch-ready-for-review notification fires.

### 3. Applying (review + submission)

a. **Review**: opened from the batch notification, shows every application in that batch
   together. Per application: left panel lists requirements, right panel shows the selected
   requirement's content (document preview labeled with which requirement it satisfies, or a
   rich text editor for narrative content pre-loaded with placeholder-substituted text). Edits
   save directly (no re-draft needed). A "Regenerate" action re-runs drafting for one
   requirement. Approval is per-application within the batch — approving one doesn't require the
   rest of the batch to be approved at the same time, just that they're all visible together.
b. **Submission** (status → `submitted`):
   - **Email path**: composes an email (recipient from extracted requirements, subject/body
     drafted via the same placeholder-then-substitute pattern) with generated documents
     attached, sends via the connected Gmail account. Sent-message metadata (recipient, subject,
     timestamp, message-id) stored against the `fund_applications` row.
   - **Portal path**: user is walked to the funder's portal with compiled data/documents shown
     alongside for manual entry; the system does not auto-fill or watch the browser in this
     phase. The user marks the application "submitted" in-app once done.
c. **Tracker**: `fund_applications.status` (plus `submitted_at`/`submission_method`) is itself
   the tracker — no separate table. A dashboard view lists in-flight and submitted applications
   across batches, reusing the Phase 1 list+detail pattern.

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
- Unit tests for each missing-info resolution path (upload, Drive-pick, type-in for `document`;
  text-answer for `narrative`), asserting the requirement is marked `satisfied` and the
  application auto-resumes into Compiling once the last open item clears.
- Unit test for the batch review gate: a batch with one application still `awaiting_user_info`
  produces no `batch_ready_for_review` notification; once all reach `pending_review`, exactly one
  is created.
- Unit test for `GET /applications/batches/{batch_id}` status aggregation and per-application
  requirement/provenance listing.
- Integration test for one full fund application run (extraction → validation → drafting →
  placeholder substitution) against mocked LLM/search/Drive providers.
- Manual smoke test of selection → gathering (incl. a missing-info detour) → batch review →
  submission (both email and portal paths).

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
