# Portal Automation — Design Spec

**Phase 4 enhancement**, building on Phase 2's manual portal-submission path.

## Purpose

For fund applications whose `submission_method` is `portal_manual`, automate filling the
funder's online portal form using the data already compiled in Phase 2 (drafted narratives,
generated documents, identity/profile fields), instead of requiring the user to manually
copy/paste each field. Submission itself stays human-confirmed — this automates data entry, not
the decision to submit.

## Users

Same multi-tenant NGO accounts as prior phases.

## Core Privacy Principle

Same boundary as prior phases: the browser-automation step reads already-substituted, final
document/field content (identity placeholders already resolved by Phase 2's deterministic
substitution pass) — it does not make its own LLM calls against raw `ngo_identity` data. Any
LLM involvement (e.g. matching a portal's field labels to known requirement fields) uses only
the requirement description text and field labels, never identity values.

## Data Model

New table `portal_automation_runs`:
- `id`, `fund_application_id`, `status`: `mapping_fields` | `filling` | `awaiting_confirmation` |
  `completed` | `failed`
- `field_map` (JSON: portal field identifier → source requirement/data field, built once per
  funder portal and reused for other NGOs applying to the same funder)
- `error_detail` (populated on `failed`)

## Data Flow

1. When a `fund_applications` row with `submission_method: portal_manual` reaches `approved`,
   a `portal_automation_runs` row is created, status `mapping_fields`.
2. Field mapping: an LLM call matches the portal's visible form field labels (read via the
   browser-automation tool) to the fund application's known requirements/fields, producing
   `field_map`. If a funder's portal has been mapped before (by any NGO), the existing
   `field_map` is reused as a starting point rather than re-derived from scratch.
3. Filling: the browser-automation tool fills each mapped field with its already-substituted
   final value (documents attached via the portal's upload controls where supported). Status →
   `awaiting_confirmation`.
4. The user reviews the filled portal form in-browser (values visibly populated, nothing
   submitted yet) and manually clicks the portal's own submit button — the automation does not
   click submit itself. Once submitted, the user confirms in-app; status → `completed`,
   `fund_applications.status` → `submitted` (same as the existing manual path).
5. Any field the automation can't confidently map or fill is left blank and flagged for the
   user to complete manually before confirming submission.

## Error Handling

- A portal that doesn't load, uses field types the automation can't handle, or blocks automated
  interaction (e.g. CAPTCHA) marks the run `failed` with `error_detail`, and the fund
  application falls back to Phase 2's plain manual-walkthrough path — automation failure never
  blocks submission, only the convenience of it.
- Field-mapping mistakes are recoverable: the user can correct any field in-browser before
  confirming, so a wrong automated fill is not destructive.

## Testing

- Unit tests for field-map reuse/lookup logic.
- Integration test of one mapping+fill cycle against a mocked portal page (fixture HTML) via the
  browser-automation tool.
- Manual smoke test against a real low-stakes test form.

## Out of Scope

- Automated submit-button clicking (always human-confirmed).
- CAPTCHA solving or bypassing anti-automation defenses of any kind.
