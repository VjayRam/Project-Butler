import { describe, it, expect, vi, beforeEach } from "vitest";
import { onboardNgo } from "./api";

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
