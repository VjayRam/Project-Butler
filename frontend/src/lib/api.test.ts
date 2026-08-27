import { describe, it, expect, vi, beforeEach } from "vitest";
import { onboardNgo } from "./api";

vi.mock("./supabaseClient", () => ({
  supabase: {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: { access_token: "tok-abc" } } }),
    },
  },
}));

describe("onboardNgo", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      json: async () => ({ ngo_id: "abc-123" }),
    })));
  });

  it("posts to /ngos and returns the ngo_id", async () => {
    const result = await onboardNgo({
      legal_name: "Acme Foundation",
      mission_statement: "We provide clean water access.",
      cause_area: "environment",
      geography_bucket: "US-CA",
      org_type: "501c3",
      budget_range: "100k-500k",
      org_size_bucket: "1-10",
    });
    expect(result.ngo_id).toBe("abc-123");
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/ngos"),
      expect.objectContaining({ method: "POST" })
    );
  });
});

describe("fetchMatches", () => {
  it("sends the current session's bearer token and no ngoId in the URL", async () => {
    const { fetchMatches } = await import("./api");
    const fetchSpy = vi.spyOn(global, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
    );

    await fetchMatches({ sort: "deadline", limit: 15, offset: 0 });

    const [url, options] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/ngos/me/matches");
    expect(String(url)).not.toContain("ngoId");
    expect((options?.headers as Record<string, string>)?.Authorization).toBe("Bearer tok-abc");
  });
});
