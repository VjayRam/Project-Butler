import { useState } from "react";
import { onboardNgo } from "../lib/api";

export default function OnboardingPage() {
  const [form, setForm] = useState({
    legal_name: "", mission_statement: "", cause_area: "", geography_bucket: "",
    org_type: "", budget_range: "", org_size_bucket: "",
  });
  const [ngoId, setNgoId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const result = await onboardNgo(form);
      setNgoId(result.ngo_id);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (ngoId) {
    return <p>Onboarded! Your NGO ID is {ngoId}.</p>;
  }

  return (
    <form onSubmit={handleSubmit}>
      <input placeholder="Legal name" value={form.legal_name}
        onChange={(e) => setForm({ ...form, legal_name: e.target.value })} required />
      <textarea placeholder="Mission statement" value={form.mission_statement}
        onChange={(e) => setForm({ ...form, mission_statement: e.target.value })} required />
      <input placeholder="Cause area (e.g. environment)" value={form.cause_area}
        onChange={(e) => setForm({ ...form, cause_area: e.target.value })} required />
      <input placeholder="Geography (e.g. US-CA)" value={form.geography_bucket}
        onChange={(e) => setForm({ ...form, geography_bucket: e.target.value })} required />
      <input placeholder="Org type (e.g. 501c3)" value={form.org_type}
        onChange={(e) => setForm({ ...form, org_type: e.target.value })} required />
      <input placeholder="Budget range (e.g. 100k-500k)" value={form.budget_range}
        onChange={(e) => setForm({ ...form, budget_range: e.target.value })} required />
      <input placeholder="Org size (e.g. 1-10)" value={form.org_size_bucket}
        onChange={(e) => setForm({ ...form, org_size_bucket: e.target.value })} required />
      {error && <p role="alert">{error}</p>}
      <button type="submit">Submit</button>
    </form>
  );
}
