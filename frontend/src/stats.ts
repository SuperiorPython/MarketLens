/** Small statistics helpers for the industry charts. Inputs are plain numbers. */

/** The values that are present, lowest first. */
export function sortedValues(xs: (number | null | undefined)[]): number[] {
  return xs.filter((x): x is number => x != null && Number.isFinite(x)).sort((a, b) => a - b);
}

/** A quantile of a sorted list by linear interpolation (what SQL's percentile_cont does). */
export function quantile(sorted: number[], p: number): number | null {
  if (sorted.length === 0) return null;
  const pos = (sorted.length - 1) * p;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

export function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

export interface Domain {
  lo: number;
  hi: number;
}

/**
 * An axis range that shows the bulk of the data: the 2nd to 98th percentile, always
 * including zero, with a little padding. A few extreme companies would otherwise squash
 * everyone else into a corner; those are drawn at the edge instead.
 */
export function chartDomain(sorted: number[]): Domain {
  if (sorted.length === 0) return { lo: -1, hi: 1 };
  let lo = Math.min(quantile(sorted, 0.02) ?? 0, 0);
  let hi = Math.max(quantile(sorted, 0.98) ?? 0, 0);
  if (hi - lo < 1e-9) {
    lo -= 0.5;
    hi += 0.5;
  }
  const pad = (hi - lo) * 0.05;
  return { lo: lo - pad, hi: hi + pad };
}

/** Round-number ticks inside a range, about `target` of them. */
export function niceTicks(lo: number, hi: number, target = 6): number[] {
  const rough = (hi - lo) / target;
  if (!(rough > 0)) return [];
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= rough * (1 - 1e-9)) ?? 10 * power;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + step * 1e-9; t += step) {
    ticks.push(Number((Math.round(t / step) * step).toFixed(10)) + 0); // no 0.6000000000000001, no -0
  }
  return ticks;
}

/** Rank among peers, 1 = highest; ties share a rank (like SQL's rank()). */
export function rankAmong(sorted: number[], value: number): { rank: number; peers: number } {
  return { rank: sorted.filter((x) => x > value).length + 1, peers: sorted.length };
}

/** A repeatable offset in -1..1 for a company, so strip plots do not shuffle on every render. */
export function jitter(id: number): number {
  const h = Math.imul(id | 0, 2654435761) >>> 0;
  return (h % 1000) / 500 - 1;
}

/** Which of `buckets` equal-sized groups a value falls in among its peers: 0 = lowest. */
export function bucketOf(sorted: number[], value: number, buckets: number): number {
  if (sorted.length === 0) return 0;
  const below = sorted.filter((x) => x < value).length;
  return Math.min(buckets - 1, Math.floor((below / sorted.length) * buckets));
}
