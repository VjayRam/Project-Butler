// frontend/src/pages/SignupPage.tsx
import { FormEvent, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { supabase } from "../lib/supabaseClient";

const GOOGLE_SCOPES =
  "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send";

export default function SignupPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  async function handleEmailSignup(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    const { error: signupError } = await supabase.auth.signUp({ email, password });
    setSubmitting(false);
    if (signupError) {
      setError(signupError.message);
      return;
    }
    navigate("/onboarding");
  }

  async function handleGoogleSignup() {
    setError(null);
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        scopes: GOOGLE_SCOPES,
        queryParams: { access_type: "offline", prompt: "consent" },
        redirectTo: `${window.location.origin}/onboarding`,
      },
    });
    if (oauthError) {
      setError(oauthError.message);
    }
    // On success, Supabase redirects the browser to Google, then back to
    // redirectTo above -- there is no further code to run here.
  }

  return (
    <div className="auth-page">
      <h1>Create your Butler account</h1>
      <button type="button" className="btn btn-google" onClick={handleGoogleSignup}>
        Continue with Google
      </button>
      <div className="auth-divider">or</div>
      <form onSubmit={handleEmailSignup}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={8}
            required
          />
        </label>
        {error && <p className="auth-error">{error}</p>}
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Creating account..." : "Sign up"}
        </button>
      </form>
      <p>
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </div>
  );
}
