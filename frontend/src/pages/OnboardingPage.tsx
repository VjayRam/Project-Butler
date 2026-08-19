import { useState } from "react";
import { Link } from "react-router-dom";
import { onboardNgo } from "../lib/api";
import FilterSelect from "../components/FilterSelect";
import BudgetRangeSlider from "../components/BudgetRangeSlider";
import CityField from "../components/CityField";
import { US_STATE_LOCATIONS } from "../lib/locations";

const EIN_PATTERN = /^\d{2}-?\d{7}$/;

function formatEin(raw: string): string {
  const digits = raw.replace(/\D/g, "").slice(0, 9);
  if (digits.length <= 2) return digits;
  return `${digits.slice(0, 2)}-${digits.slice(2)}`;
}

export default function OnboardingPage() {
  const [form, setForm] = useState({
    legal_name: "", mission_statement: "", cause_area: "", geography_bucket: "",
    org_type: "", budget_range: "", org_size_bucket: "",
    ein: "", website: "",
    address_line1: "", address_line2: "", city: "", zipcode: "",
  });
  const [ngoId, setNgoId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const einValid = form.ein === "" || EIN_PATTERN.test(form.ein);
  const locationLabel = US_STATE_LOCATIONS.find((o) => o.value === form.geography_bucket)?.label;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (form.ein !== "" && !EIN_PATTERN.test(form.ein)) {
      setError("EIN must be in the format 12-3456789.");
      return;
    }

    const addressParts = [
      form.address_line1,
      form.address_line2,
      [form.city, locationLabel].filter(Boolean).join(", "),
      form.zipcode,
    ].filter((part) => part && part.trim() !== "");
    const address = addressParts.length > 0 ? addressParts.join(", ") : undefined;

    setSubmitting(true);
    try {
      const result = await onboardNgo({
        legal_name: form.legal_name,
        mission_statement: form.mission_statement,
        cause_area: form.cause_area,
        geography_bucket: form.geography_bucket,
        org_type: form.org_type,
        budget_range: form.budget_range,
        org_size_bucket: form.org_size_bucket,
        ein: form.ein || undefined,
        website: form.website || undefined,
        address,
      });
      setNgoId(result.ngo_id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  if (ngoId) {
    return (
      <div className="page">
        <div className="card success-card">
          <div className="success-icon">
            <svg viewBox="0 0 24 24" fill="none">
              <path d="M4 12.5L9.5 18L20 6" stroke="currentColor" strokeWidth="2.5"
                strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <h1 className="page__title">You're onboarded</h1>
          <p className="page__subtitle">
            We'll start clustering and matching your NGO against grants and sponsorships.
          </p>
          <div className="ngo-id">{ngoId}</div>
          <p style={{ marginTop: "1.5rem" }}>
            <Link className="btn btn-primary" to={`/dashboard?ngoId=${ngoId}`}>
              View your matches
            </Link>
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <p className="page__eyebrow">Phase 1 · Discovery</p>
      <h1 className="page__title">Tell us about your NGO</h1>
      <p className="page__subtitle">
        We'll use this to cluster you with similar organizations and find matching grants and sponsors.
      </p>
      <div className="card">
        <form className="form-grid" onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="legal_name">Legal name</label>
            <input id="legal_name" placeholder="Acme Foundation" value={form.legal_name}
              onChange={(e) => setForm({ ...form, legal_name: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="ein">EIN (registration number)</label>
            <input id="ein" placeholder="12-3456789" value={form.ein} maxLength={10}
              onChange={(e) => setForm({ ...form, ein: formatEin(e.target.value) })}
              aria-invalid={!einValid} />
            <span className="hint">
              Your IRS Employer Identification Number, format XX-XXXXXXX.
            </span>
          </div>
          <div className="field">
            <label htmlFor="website">Website</label>
            <input id="website" type="url" placeholder="https://acmefoundation.org"
              value={form.website}
              onChange={(e) => setForm({ ...form, website: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor="mission_statement">Mission statement</label>
            <textarea id="mission_statement" placeholder="We provide clean water access to..."
              value={form.mission_statement}
              onChange={(e) => setForm({ ...form, mission_statement: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="cause_area">Cause area</label>
            <input id="cause_area" placeholder="e.g. environment" value={form.cause_area}
              onChange={(e) => setForm({ ...form, cause_area: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="geography_bucket">State</label>
            <FilterSelect
              id="geography_bucket"
              placeholder="Type to filter (e.g. California)"
              options={US_STATE_LOCATIONS}
              value={form.geography_bucket}
              onChange={(value) => setForm({ ...form, geography_bucket: value, city: "" })}
              required
            />
          </div>

          <div className="field-group">
            <span className="field-group__label">Address</span>
            <div className="field">
              <label htmlFor="address_line1">Address line 1</label>
              <input id="address_line1" placeholder="123 Main St" value={form.address_line1}
                onChange={(e) => setForm({ ...form, address_line1: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="address_line2">Address line 2</label>
              <input id="address_line2" placeholder="Suite 400 (optional)" value={form.address_line2}
                onChange={(e) => setForm({ ...form, address_line2: e.target.value })} />
            </div>
            <div className="field-row">
              <div className="field">
                <label htmlFor="city">City</label>
                <CityField
                  id="city"
                  location={form.geography_bucket}
                  value={form.city}
                  onChange={(value) => setForm({ ...form, city: value })}
                />
                {!form.geography_bucket && (
                  <span className="hint">Choose a state above to see city options.</span>
                )}
              </div>
              <div className="field">
                <label htmlFor="zipcode">ZIP code</label>
                <input id="zipcode" placeholder="94107" value={form.zipcode} maxLength={10}
                  onChange={(e) => setForm({ ...form, zipcode: e.target.value })} />
              </div>
            </div>
          </div>

          <div className="field">
            <label htmlFor="org_type">Organization type</label>
            <select id="org_type" value={form.org_type}
              onChange={(e) => setForm({ ...form, org_type: e.target.value })} required>
              <option value="" disabled>Select organization type</option>
              <option value="501c3-public-charity">501(c)(3) — Public charity</option>
              <option value="501c3-private-foundation">501(c)(3) — Private foundation</option>
              <option value="501c4-social-welfare">501(c)(4) — Social welfare</option>
              <option value="501c6-trade-association">501(c)(6) — Trade/business association</option>
              <option value="fiscally-sponsored">Fiscally sponsored (not independently incorporated)</option>
              <option value="international-ngo">International NGO (non-US legal structure)</option>
              <option value="other">Other / not yet incorporated</option>
            </select>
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
            <select id="org_size_bucket" value={form.org_size_bucket}
              onChange={(e) => setForm({ ...form, org_size_bucket: e.target.value })} required>
              <option value="" disabled>Select organization size</option>
              <option value="1-10">1–10 employees</option>
              <option value="10-50">10–50 employees</option>
              <option value="50-100">50–100 employees</option>
              <option value="100-500">100–500 employees</option>
              <option value="500+">500+ employees</option>
            </select>
          </div>
          {error && <p className="alert" role="alert">{error}</p>}
          <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
            {submitting ? "Submitting..." : "Submit"}
          </button>
        </form>
      </div>
    </div>
  );
}
