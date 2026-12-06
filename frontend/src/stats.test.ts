import { describe, expect, it } from "vitest";
import { bucketOf, chartDomain, clamp, jitter, niceTicks, quantile, rankAmong, sortedValues } from "./stats";

describe("stats", () => {
  it("sorts and drops missing values", () => {
    expect(sortedValues([3, null, 1, undefined, 2, NaN])).toEqual([1, 2, 3]);
  });

  it("interpolates quantiles like percentile_cont", () => {
    const xs = [10, 20, 30, 40];
    expect(quantile(xs, 0.5)).toBe(25);
    expect(quantile(xs, 0)).toBe(10);
    expect(quantile(xs, 1)).toBe(40);
    expect(quantile(xs, 0.25)).toBeCloseTo(17.5);
    expect(quantile([], 0.5)).toBeNull();
  });

  it("ranks the highest value first and lets ties share a rank", () => {
    const xs = sortedValues([5, 9, 9, 1]);
    expect(rankAmong(xs, 9)).toEqual({ rank: 1, peers: 4 });
    expect(rankAmong(xs, 5)).toEqual({ rank: 3, peers: 4 });
    expect(rankAmong(xs, 1)).toEqual({ rank: 4, peers: 4 });
  });

  it("builds a domain that includes zero and ignores extreme outliers", () => {
    const xs = sortedValues([...Array.from({ length: 98 }, (_, i) => 0.1 + i * 0.002), 50, -40]);
    const d = chartDomain(xs);
    expect(d.lo).toBeLessThan(0);
    expect(d.hi).toBeGreaterThan(0.29);
    expect(d.hi).toBeLessThan(1);
    expect(chartDomain([])).toEqual({ lo: -1, hi: 1 });
    const flat = chartDomain([2, 2, 2]);
    expect(flat.hi - flat.lo).toBeGreaterThan(0);
  });

  it("picks round ticks inside the range", () => {
    expect(niceTicks(-0.4, 0.8, 6)).toEqual([-0.4, -0.2, 0, 0.2, 0.4, 0.6, 0.8]);
    expect(niceTicks(0, 0, 6)).toEqual([]);
  });

  it("clamps and gives a stable jitter", () => {
    expect(clamp(5, 0, 1)).toBe(1);
    expect(clamp(-5, 0, 1)).toBe(0);
    expect(jitter(42)).toBe(jitter(42));
    for (const id of [1, 2, 3, 1280058]) expect(Math.abs(jitter(id))).toBeLessThanOrEqual(1);
  });

  it("sorts values into equal-sized groups, lowest first", () => {
    const xs = sortedValues([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(bucketOf(xs, 1, 5)).toBe(0);
    expect(bucketOf(xs, 4, 5)).toBe(1);
    expect(bucketOf(xs, 10, 5)).toBe(4);
    expect(bucketOf([], 3, 5)).toBe(0);
    expect(bucketOf([7], 7, 5)).toBe(0);
  });
});
