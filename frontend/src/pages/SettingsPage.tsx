import { useEffect, useState } from "react";
import { supabase } from "../lib/supabaseClient";
import { GOOGLE_SCOPES } from "../lib/googleScopes";
import { postGoogleConnection, fetchGoogleConnectionStatus, GoogleConnectionStatus } from "../lib/api";

function formatConnectedAt(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export default function SettingsPage() {
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<GoogleConnectionStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);

  function refreshStatus() {
    fetchGoogleConnectionStatus()
      .then(setStatus)
      .catch((err) => console.error("Failed to fetch Google connection status", err))
      .finally(() => setStatusLoading(false));
  }

  useEffect(() => {
    refreshStatus();
  }, []);

  // Capture Google tokens on redirect from OAuth flow
  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      const session = data.session;
      if (session?.provider_token) {
        postGoogleConnection({
          access_token: session.provider_token,
          refresh_token: session.provider_refresh_token ?? null,
          scopes: GOOGLE_SCOPES,
        })
          .then(refreshStatus)
          .catch((err) => console.error("Failed to store Google connection", err));
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleConnectGoogle() {
    setError(null);
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        scopes: GOOGLE_SCOPES,
        queryParams: { access_type: "offline", prompt: "consent" },
        redirectTo: `${window.location.origin}/settings`,
      },
    });
    if (oauthError) {
      setError(oauthError.message);
    }
  }

  return (
    <div className="settings-page">
      <h1>Settings</h1>
      <section>
        <h2>Google Drive & Gmail</h2>
        <p>Connect Google to let Butler search your Drive documents and draft applications by email.</p>
        {!statusLoading && status?.connected && (
          <p className="google-connection-status">
            <span className="google-connection-status__dot" aria-hidden="true" />
            Connected{status.connected_at ? ` on ${formatConnectedAt(status.connected_at)}` : ""}
          </p>
        )}
        <button type="button" className="btn btn-google" onClick={handleConnectGoogle}>
          <svg className="btn-google__icon" viewBox="0 0 18 18" aria-hidden="true">
            <path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.9c1.7-1.57 2.68-3.88 2.68-6.62Z" />
            <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.9-2.26c-.8.54-1.83.86-3.06.86-2.35 0-4.34-1.59-5.05-3.72H.96v2.33A9 9 0 0 0 9 18Z" />
            <path fill="#FBBC05" d="M3.95 10.7A5.4 5.4 0 0 1 3.67 9c0-.59.1-1.17.28-1.7V4.97H.96A9 9 0 0 0 0 9c0 1.45.35 2.83.96 4.03l2.99-2.33Z" />
            <path fill="#EA4335" d="M9 3.58c1.32 0 2.51.46 3.44 1.35l2.58-2.58C13.46.89 11.43 0 9 0A9 9 0 0 0 .96 4.97l2.99 2.33C4.66 5.17 6.65 3.58 9 3.58Z" />
          </svg>
          {status?.connected ? "Reconnect Google" : "Connect Google"}
        </button>
        {error && <p className="auth-error">{error}</p>}
      </section>
    </div>
  );
}
