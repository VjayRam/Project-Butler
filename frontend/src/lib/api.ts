import { supabase } from "./supabaseClient";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function authHeaders(): Promise<Record<string, string>> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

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
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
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
  source_type: string;
  deadline: string | null;
  updated_at: string;
}

export type MatchSort = "fit" | "updated" | "deadline";

export interface MatchListResult {
  items: MatchDto[];
  total: number;
}

export async function fetchMatches({
  sort,
  limit,
  offset,
  funderType,
}: {
  sort: MatchSort;
  limit: number;
  offset: number;
  funderType?: FunderType | null;
}): Promise<MatchListResult> {
  const params = new URLSearchParams({ sort, limit: String(limit), offset: String(offset) });
  if (funderType) params.set("funder_type", funderType);
  const resp = await fetch(`${API_BASE}/ngos/me/matches?${params}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) {
    throw new ApiError(`Failed to fetch matches: ${resp.status}`, resp.status);
  }
  return resp.json();
}

export async function updateMatchStatus(matchId: string, status: string): Promise<void> {
  const resp = await fetch(`${API_BASE}/matches/${matchId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify({ status }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to update match: ${resp.status}`);
  }
}

export async function postGoogleConnection(payload: {
  access_token: string;
  refresh_token: string | null;
  scopes: string;
}): Promise<void> {
  const resp = await fetch(`${API_BASE}/ngos/me/google-connection`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new Error(`Failed to store Google connection: ${resp.status}`);
  }
}

export interface GoogleConnectionStatus {
  connected: boolean;
  connected_at: string | null;
  scopes: string | null;
}

export async function fetchGoogleConnectionStatus(): Promise<GoogleConnectionStatus> {
  const resp = await fetch(`${API_BASE}/ngos/me/google-connection`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) {
    throw new Error(`Failed to fetch Google connection status: ${resp.status}`);
  }
  return resp.json();
}

export interface NgoProfile {
  legal_name: string;
  has_ein: boolean;
  address: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  exact_budget: string | null;
  website: string | null;
  mission_statement: string;
  cause_area: string;
  geography_bucket: string;
  org_type: string;
  budget_range: string;
  org_size_bucket: string;
  past_grants: string | null;
}

export interface NgoProfileUpdatePayload {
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

export async function fetchNgoProfile(): Promise<NgoProfile> {
  const resp = await fetch(`${API_BASE}/ngos/me/profile`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) {
    throw new ApiError(`Failed to fetch profile: ${resp.status}`, resp.status);
  }
  return resp.json();
}

export async function updateNgoProfile(payload: NgoProfileUpdatePayload): Promise<void> {
  const resp = await fetch(`${API_BASE}/ngos/me/profile`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new ApiError(`Failed to update profile: ${resp.status}`, resp.status);
  }
}
