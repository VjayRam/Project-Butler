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

export type FunderType = "government" | "corporate" | "individual";

export interface MatchDto {
  id: string;
  opportunity_id: string;
  fit_score: number;
  rationale: string;
  status: string;
  opportunity_title: string;
  funder_name: string | null;
  funder_type: FunderType | null;
  source_url: string;
  deadline: string | null;
  updated_at: string;
}

export type MatchSort = "fit" | "updated" | "deadline";

export interface MatchListResult {
  items: MatchDto[];
  total: number;
}

export async function fetchMatches(
  ngoId: string,
  options: { sort?: MatchSort; limit?: number; offset?: number; funderType?: FunderType } = {}
): Promise<MatchListResult> {
  const { sort = "fit", limit = 15, offset = 0, funderType } = options;
  const params = new URLSearchParams({ sort, limit: String(limit), offset: String(offset) });
  if (funderType) params.set("funder_type", funderType);
  const resp = await fetch(`${API_BASE}/ngos/${ngoId}/matches?${params}`);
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
