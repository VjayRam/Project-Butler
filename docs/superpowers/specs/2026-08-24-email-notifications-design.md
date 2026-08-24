# Email-Based Internal Notifications — Design Spec

**Phase 4 enhancement**, a supplementary channel to Phase 2's in-app missing-info notifications.

## Purpose

When a `missing_info_requests` row is created (Phase 2 validation found something it couldn't
resolve automatically), also send an email to the NGO's own connected account, in addition to
the existing in-app notification — for NGOs that don't check the dashboard daily.

## Users

Same multi-tenant NGO accounts as prior phases. Opt-in per NGO (Settings toggle) since it wasn't
the default in Phase 2 and one earlier round of feedback flagged the self-addressed-email pattern
as unusual — making it explicitly opt-in avoids surprising anyone who'd find it odd.

## Data Model

Extends `ngo_google_connection` (from Phase 2) with a boolean: `email_notifications_enabled`
(default `false`).

No new tables — this reuses `missing_info_requests` from Phase 2 as-is, adding a
`notified_via_email_at` timestamp column to it (null until sent, prevents duplicate sends).

## Data Flow

1. When a `missing_info_requests` row is created and the NGO has
   `email_notifications_enabled = true` and a Gmail connection, send an email (via the connected
   Gmail account, addressed to the NGO's own account email) summarizing what's needed and
   linking back to the in-app request.
2. `notified_via_email_at` is set immediately after a successful send, so the same request never
   triggers a duplicate email even if checked again by a later job run.
3. If the NGO later supplies the info and the request is resolved, no further email is sent
   (resolution is in-app only, per Phase 2's existing flow) — this feature only covers the
   initial notification.

## Error Handling

- A failed send (Gmail API error) is logged and retried on the next scheduled pass (bounded, max
  2 retries) rather than blocking the missing-info request itself, which remains valid and
  visible in-app regardless of email delivery status.

## Testing

- Unit test verifying no duplicate email is sent for a request once `notified_via_email_at` is
  set.
- Unit test verifying the toggle is respected (no email sent when
  `email_notifications_enabled = false`).
- Integration test of one notification send against a mocked Gmail send call.

## Out of Scope

- Reply monitoring on these notification emails (unrelated to
  [[2026-08-24-response-monitoring-design]], which watches funder replies, not internal
  notifications).
- Notification digesting/batching (each missing-info request sends its own email, no daily
  summary).
