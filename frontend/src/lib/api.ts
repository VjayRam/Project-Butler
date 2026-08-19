const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface NgoOnboardingPayload {
  legal_name: string;
  ein?: string;
  address?: string;
  contact_email?: string;
  contact_phone?: string;
  exact_budget?: string;
  website?: string;
  mission_statement: string;
  cause_area: string;
  geography_bucket: string;
  org_type: string;
  budget_range: string;
  org_size_bucket: string;
  past_grants?: string;
}

export async function onboardNgo(payload: NgoOnboardingPayload): Promise<{ ngo_id: string }> {
  const resp = await fetch(`${API_BASE}/ngos`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new Error(`Onboarding failed: ${resp.status}`);
  }
  return resp.json();
}

export interface MatchDto {
  id: string;
  opportunity_id: string;
  fit_score: number;
  rationale: string;
  status: string;
}

export async function fetchMatches(ngoId: string): Promise<MatchDto[]> {
  const resp = await fetch(`${API_BASE}/ngos/${ngoId}/matches`);
  if (!resp.ok) {
    throw new Error(`Failed to fetch matches: ${resp.status}`);
  }
  return resp.json();
}

export async function updateMatchStatus(matchId: string, status: string): Promise<void> {
  const resp = await fetch(`${API_BASE}/matches/${matchId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to update match: ${resp.status}`);
  }
}
