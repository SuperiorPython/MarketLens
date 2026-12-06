import { describe, expect, it } from "vitest";
import {
  compactMoney,
  dateLabel,
  percent,
  ratio,
  rankLabel,
  ratingTone,
  signalVerdict,
  ZONE_LABELS,
} from "./format";

describe("format", () => {
  it("compacts money", () => {
    expect(compactMoney(3.21e12)).toBe("$3.21T");
    expect(compactMoney(450e9)).toBe("$450.00B");
    expect(compactMoney(12.5e6)).toBe("$12.50M");
    expect(compactMoney(9500)).toBe("$9,500");
    expect(compactMoney(null)).toBe("–");
  });

  it("puts the minus sign before the dollar sign", () => {
    expect(compactMoney(-1.2e9)).toBe("-$1.20B");
    expect(compactMoney(-9500)).toBe("-$9,500");
  });

  it("formats fractions as percentages and ratios to two places", () => {
    expect(percent(0.153)).toBe("15.3%");
    expect(percent(-0.0449)).toBe("-4.5%");
    expect(percent(119.25)).toBe("11,925%");
    expect(percent(null)).toBe("–");
    expect(ratio(0.3571)).toBe("0.36");
    expect(ratio(undefined)).toBe("–");
  });

  it("formats dates without shifting by timezone", () => {
    expect(dateLabel("2025-09-27")).toBe("Sep 27, 2025");
    expect(dateLabel(null)).toBe("–");
    expect(dateLabel("garbage")).toBe("garbage");
  });

  it("maps ratings to tones", () => {
    expect(ratingTone("Strong")).toBe("good");
    expect(ratingTone("Weak")).toBe("low");
    expect(ratingTone("Moderate")).toBe("mid");
    expect(ratingTone("Unavailable")).toBe("none");
  });

  it("describes signal results", () => {
    expect(signalVerdict(1).tone).toBe("good");
    expect(signalVerdict(0.5).tone).toBe("mid");
    expect(signalVerdict(0).tone).toBe("low");
    expect(signalVerdict(null).text).toBe("Not scored");
  });

  it("labels the scale zones", () => {
    expect(ZONE_LABELS).toEqual(["Weak", "Moderate", "Strong"]);
  });

  it("labels a rank among peers", () => {
    expect(rankLabel(3, 155)).toBe("3 of 155");
    expect(rankLabel(1, 1200)).toBe("1 of 1,200");
    expect(rankLabel(null, 137)).toBe("–");
  });
});
