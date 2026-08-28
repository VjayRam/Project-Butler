// frontend/src/lib/googleScopes.ts
// gmail.modify (not gmail.send) — the drafting flow needs to create/save
// Gmail drafts before the user approves and sends them, not just fire-and-forget send.
export const GOOGLE_SCOPES =
  "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.modify";
