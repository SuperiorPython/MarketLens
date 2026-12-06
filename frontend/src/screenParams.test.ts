import { describe, expect, it } from "vitest";
import { buildScreenQuery, DEFAULT_FORM, type ScreenForm } from "./screenParams";

const form = (over: Partial<ScreenForm>): ScreenForm => ({ ...DEFAULT_FORM, ...over });

function query(over: Partial<ScreenForm>): Record<string, string> {
  const built = buildScreenQuery(form(over));
  if (!built.ok) throw new Error(JSON.stringify(built.errors));
  return Object.fromEntries(new URLSearchParams(built.query));
}

describe("buildScreenQuery", () => {
  it("sends the visible defaults, in the API's units", () => {
    expect(query({})).toEqual({ min_revenue: "10000000", max_age_months: "18" });
  });

  it("turns percentages into fractions without float noise", () => {
    expect(query({ minGrowth: "7", minMargin: "12.5", minRoe: "15" })).toMatchObject({
      min_revenue_growth: "0.07",
      min_net_margin: "0.125",
      min_roe: "0.15",
    });
  });

  it("scales millions into dollars and passes plain ratios through", () => {
    expect(query({ minRevenue: "250", maxDebt: "1.5" })).toMatchObject({
      min_revenue: "250000000",
      max_debt_to_equity: "1.5",
    });
  });

  it("sends 0 for a blanked default so the server's default does not come back", () => {
    expect(query({ minRevenue: "", maxAge: "" })).toEqual({ min_revenue: "0", max_age_months: "0" });
  });

  it("accepts commas and spaces, and the fcf checkbox", () => {
    expect(query({ minRevenue: " 1,500 ", positiveFcf: true })).toMatchObject({
      min_revenue: "1500000000",
      positive_fcf: "true",
    });
  });

  it("reports each bad field", () => {
    const built = buildScreenQuery(
      form({ minGrowth: "abc", minYears: "2.5", maxDebt: "-1", maxAge: "999", minMargin: "101" }),
    );
    expect(built.ok).toBe(false);
    if (!built.ok) {
      expect(Object.keys(built.errors).sort()).toEqual(
        ["maxAge", "maxDebt", "minGrowth", "minMargin", "minYears"].sort(),
      );
    }
  });

  it("rejects number-like text that Number() would accept", () => {
    for (const bad of ["1e3", "0x10", "Infinity", "--1", "1 2"]) {
      expect(buildScreenQuery(form({ minGrowth: bad })).ok).toBe(false);
    }
  });
});
