import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { supabase } from "../lib/supabaseClient";
import { GOOGLE_SCOPES } from "../lib/googleScopes";
import {
  postGoogleConnection,
  fetchGoogleConnectionStatus,
  fetchNgoProfile,
  updateNgoProfile,
  GoogleConnectionStatus,
  NgoProfile,
  NgoProfileUpdatePayload,
} from "../lib/api";
import FilterSelect from "../components/FilterSelect";
import BudgetRangeSlider from "../components/BudgetRangeSlider";
import SelectDropdown from "../components/SelectDropdown";
import DotMatrixLoader from "../components/DotMatrixLoader";
import { US_STATE_LOCATIONS } from "../lib/locations";

const EIN_PATTERN = /^\d{2}-?\d{7}$/;

const ORG_TYPE_OPTIONS = [
  { value: "501c3-public-charity", label: "501(c)(3) — Public charity" },
  { value: "501c3-private-foundation", label: "501(c)(3) — Private foundation" },
  { value: "501c4-social-welfare", label: "501(c)(4) — Social welfare" },
  { value: "501c6-trade-association", label: "501(c)(6) — Trade/business association" },
  { value: "fiscally-sponsored", label: "Fiscally sponsored (not independently incorporated)" },
  { value: "international-ngo", label: "International NGO (non-US legal structure)" },
  { value: "other", label: "Other / not yet incorporated" },
];

const ORG_SIZE_OPTIONS = [
  { value: "1-10", label: "1–10 employees" },
  { value: "10-50", label: "10–50 employees" },
  { value: "50-100", label: "50–100 employees" },
  { value: "100-500", label: "100–500 employees" },
  { value: "500+", label: "500+ employees" },
];

const FIELD_LABELS: Record<string, string> = {
  legal_name: "Legal name",
  ein: "EIN",
  website: "Website",
  mission_statement: "Mission statement",
  cause_area: "Cause area",
  geography_bucket: "State",
  address: "Address",
  contact_email: "Contact email",
  contact_phone: "Contact phone",
  exact_budget: "Exact budget",
  org_type: "Organization type",
  budget_range: "Budget range",
  org_size_bucket: "Organization size",
  past_grants: "Past grants",
};

function formatConnectedAt(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function labelFor(options: { value: string; label: string }[], value: string): string {
  return options.find((o) => o.value === value)?.label ?? value;
}

type ProfileForm = {
  legal_name: string;
  ein: string;
  website: string;
  mission_statement: string;
  cause_area: string;
  geography_bucket: string;
  address: string;
  contact_email: string;
  contact_phone: string;
  exact_budget: string;
  org_type: string;
  budget_range: string;
  org_size_bucket: string;
  past_grants: string;
};

function toForm(profile: NgoProfile): ProfileForm {
  return {
    legal_name: profile.legal_name,
    ein: "",
    website: profile.website ?? "",
    mission_statement: profile.mission_statement,
    cause_area: profile.cause_area,
    geography_bucket: profile.geography_bucket,
    address: profile.address ?? "",
    contact_email: profile.contact_email ?? "",
    contact_phone: profile.contact_phone ?? "",
    exact_budget: profile.exact_budget ?? "",
    org_type: profile.org_type,
    budget_range: profile.budget_range,
    org_size_bucket: profile.org_size_bucket,
    past_grants: profile.past_grants ?? "",
  };
}

export default function SettingsPage() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<GoogleConnectionStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);

  const [profile, setProfile] = useState<NgoProfile | null>(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [form, setForm] = useState<ProfileForm | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  function refreshStatus() {
    fetchGoogleConnectionStatus()
      .then(setStatus)
      .catch((err) => console.error("Failed to fetch Google connection status", err))
      .finally(() => setStatusLoading(false));
  }

  useEffect(() => {
    refreshStatus();
  }, []);

  useEffect(() => {
    fetchNgoProfile()
      .then((p) => {
        setProfile(p);
        setForm(toForm(p));
      })
      .catch((err) => setProfileError(err.message))
      .finally(() => setProfileLoading(false));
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

  async function handleLogout() {
    await supabase.auth.signOut();
    navigate("/");
  }

  function handleReview(e: React.FormEvent) {
    e.preventDefault();
    setProfileError(null);
    if (!form) return;
    if (form.ein !== "" && !EIN_PATTERN.test(form.ein)) {
      setProfileError("EIN must be in the format 12-3456789.");
      return;
    }
    setReviewing(true);
  }

  async function handleConfirmSave() {
    if (!form) return;
    setSaving(true);
    setProfileError(null);
    try {
      const payload: NgoProfileUpdatePayload = {
        legal_name: form.legal_name,
        ein: form.ein || undefined,
        website: form.website || undefined,
        mission_statement: form.mission_statement,
        cause_area: form.cause_area,
        geography_bucket: form.geography_bucket,
        address: form.address || undefined,
        contact_email: form.contact_email || undefined,
        contact_phone: form.contact_phone || undefined,
        exact_budget: form.exact_budget || undefined,
        org_type: form.org_type,
        budget_range: form.budget_range,
        org_size_bucket: form.org_size_bucket,
        past_grants: form.past_grants || undefined,
      };
      await updateNgoProfile(payload);
      const refreshed = await fetchNgoProfile();
      setProfile(refreshed);
      setForm(toForm(refreshed));
      setReviewing(false);
      setSaved(true);
    } catch (err) {
      setProfileError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  function computeChanges(): { field: string; from: string; to: string }[] {
    if (!profile || !form) return [];
    const changes: { field: string; from: string; to: string }[] = [];

    const compareAsIs: [string, string, string][] = [
      ["legal_name", profile.legal_name, form.legal_name],
      ["website", profile.website ?? "", form.website],
      ["mission_statement", profile.mission_statement, form.mission_statement],
      ["cause_area", profile.cause_area, form.cause_area],
      ["address", profile.address ?? "", form.address],
      ["contact_email", profile.contact_email ?? "", form.contact_email],
      ["contact_phone", profile.contact_phone ?? "", form.contact_phone],
      ["exact_budget", profile.exact_budget ?? "", form.exact_budget],
      ["past_grants", profile.past_grants ?? "", form.past_grants],
    ];
    for (const [field, from, to] of compareAsIs) {
      if (from !== to) changes.push({ field, from: from || "—", to: to || "—" });
    }

    const geographyLabel = labelFor(US_STATE_LOCATIONS, form.geography_bucket);
    const oldGeographyLabel = labelFor(US_STATE_LOCATIONS, profile.geography_bucket);
    if (profile.geography_bucket !== form.geography_bucket) {
      changes.push({ field: "geography_bucket", from: oldGeographyLabel, to: geographyLabel });
    }
    if (profile.org_type !== form.org_type) {
      changes.push({
        field: "org_type",
        from: labelFor(ORG_TYPE_OPTIONS, profile.org_type),
        to: labelFor(ORG_TYPE_OPTIONS, form.org_type),
      });
    }
    if (profile.org_size_bucket !== form.org_size_bucket) {
      changes.push({
        field: "org_size_bucket",
        from: labelFor(ORG_SIZE_OPTIONS, profile.org_size_bucket),
        to: labelFor(ORG_SIZE_OPTIONS, form.org_size_bucket),
      });
    }
    if (profile.budget_range !== form.budget_range) {
      changes.push({ field: "budget_range", from: profile.budget_range, to: form.budget_range });
    }
    if (form.ein !== "") {
      changes.push({ field: "ein", from: profile.has_ein ? "on file" : "not on file", to: "updating" });
    }

    return changes;
  }

  const changes = reviewing ? computeChanges() : [];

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

      <section className="settings-section">
        <h2>Organization Profile</h2>
        {profileLoading && <DotMatrixLoader size={16} label="Loading your profile" />}
        {!profileLoading && form && !reviewing && (
          <form className="form-grid" onSubmit={handleReview}>
            <div className="field">
              <label htmlFor="legal_name">Legal name</label>
              <input id="legal_name" value={form.legal_name}
                onChange={(e) => setForm({ ...form, legal_name: e.target.value })} required />
            </div>
            <div className="field">
              <label htmlFor="ein">EIN (registration number)</label>
              <input id="ein" placeholder={profile?.has_ein ? "On file — enter a new one to change it" : "12-3456789"}
                value={form.ein} maxLength={10}
                onChange={(e) => setForm({ ...form, ein: e.target.value })} />
              <span className="hint">Leave blank to keep your EIN on file unchanged.</span>
            </div>
            <div className="field">
              <label htmlFor="website">Website</label>
              <input id="website" type="url" value={form.website}
                onChange={(e) => setForm({ ...form, website: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="mission_statement">Mission statement</label>
              <textarea id="mission_statement" value={form.mission_statement}
                onChange={(e) => setForm({ ...form, mission_statement: e.target.value })} required />
            </div>
            <div className="field">
              <label htmlFor="cause_area">Cause area</label>
              <input id="cause_area" value={form.cause_area}
                onChange={(e) => setForm({ ...form, cause_area: e.target.value })} required />
            </div>
            <div className="field">
              <label htmlFor="geography_bucket">State</label>
              <FilterSelect
                id="geography_bucket"
                placeholder="Type to filter (e.g. California)"
                options={US_STATE_LOCATIONS}
                value={form.geography_bucket}
                onChange={(value) => setForm({ ...form, geography_bucket: value })}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="address">Address</label>
              <textarea id="address" value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="contact_email">Contact email</label>
              <input id="contact_email" type="email" value={form.contact_email}
                onChange={(e) => setForm({ ...form, contact_email: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="contact_phone">Contact phone</label>
              <input id="contact_phone" value={form.contact_phone}
                onChange={(e) => setForm({ ...form, contact_phone: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="exact_budget">Exact budget</label>
              <input id="exact_budget" value={form.exact_budget}
                onChange={(e) => setForm({ ...form, exact_budget: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="org_type">Organization type</label>
              <SelectDropdown
                id="org_type"
                placeholder="Select organization type"
                options={ORG_TYPE_OPTIONS}
                value={form.org_type}
                onChange={(value) => setForm({ ...form, org_type: value })}
              />
            </div>
            <div className="field">
              <label htmlFor="budget_range">Budget range</label>
              <BudgetRangeSlider
                value={form.budget_range}
                onChange={(value) => setForm({ ...form, budget_range: value })}
              />
            </div>
            <div className="field">
              <label htmlFor="org_size_bucket">Organization size</label>
              <SelectDropdown
                id="org_size_bucket"
                placeholder="Select organization size"
                options={ORG_SIZE_OPTIONS}
                value={form.org_size_bucket}
                onChange={(value) => setForm({ ...form, org_size_bucket: value })}
              />
            </div>
            <div className="field">
              <label htmlFor="past_grants">Past grants</label>
              <textarea id="past_grants" value={form.past_grants}
                onChange={(e) => setForm({ ...form, past_grants: e.target.value })} />
            </div>
            {profileError && <p className="auth-error">{profileError}</p>}
            <button type="submit" className="btn btn-primary btn-block">Review changes</button>
          </form>
        )}

        {!profileLoading && reviewing && (
          <div className="profile-review">
            {changes.length === 0 ? (
              <p className="auth-help">No changes to save.</p>
            ) : (
              <ul className="profile-review__list">
                {changes.map((c) => (
                  <li key={c.field} className="profile-review__item">
                    <span className="profile-review__label">{FIELD_LABELS[c.field] ?? c.field}</span>
                    <span className="profile-review__diff">
                      <span className="profile-review__from">{c.from}</span>
                      <span className="profile-review__arrow">→</span>
                      <span className="profile-review__to">{c.to}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {profileError && <p className="auth-error">{profileError}</p>}
            <div className="profile-review__actions">
              <button type="button" className="btn btn-secondary" onClick={() => setReviewing(false)} disabled={saving}>
                Back to edit
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleConfirmSave}
                disabled={saving || changes.length === 0}
              >
                {saving ? "Saving..." : "Confirm and save"}
              </button>
            </div>
          </div>
        )}

        {saved && !reviewing && <p className="profile-saved">Profile updated.</p>}
        {profileError && !reviewing && profileLoading === false && !form && (
          <p className="auth-error">{profileError}</p>
        )}
      </section>

      <section className="settings-section">
        <h2>Account</h2>
        <button type="button" className="btn btn-secondary" onClick={handleLogout}>
          Log out
        </button>
      </section>
    </div>
  );
}
