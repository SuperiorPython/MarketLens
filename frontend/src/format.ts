import type { Rating } from "./types";

const DASH = "–";

export function compactMoney(n: number | null | undefined): string {
  if (n == null) return DASH;
  const abs = Math.abs(n);
  const units: [number, string][] = [
    [1e12, "T"],
    [1e9, "B"],
    [1e6, "M"],
  ];
  const sign = n < 0 ? "-" : "";
  for (const [size, suffix] of units) {
    if (abs >= size) return `${sign}$${(abs / size).toFixed(2)}${suffix}`;
  }
  return `${sign}$${Math.round(abs).toLocaleString("en-US")}`;
}

/** A fraction as a percentage: 0.153 -> "15.3%". */
export function percent(n: number | null | undefined): string {
  if (n == null) return DASH;
  return `${(n * 100).toLocaleString("en-US", { maximumFractionDigits: 1 })}%`;
}

export function ratio(n: number | null | undefined): string {
  return n == null ? DASH : n.toFixed(2);
}

export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export type Tone = "good" | "mid" | "low" | "none";

export function ratingTone(rating: Rating): Tone {
  switch (rating) {
    case "Strong":
      return "good";
    case "Moderate":
      return "mid";
    case "Weak":
      return "low";
    default:
      return "none";
  }
}

export function signalVerdict(points: number | null): { text: string; tone: Tone } {
  if (points === null) return { text: "Not scored", tone: "none" };
  if (points >= 1) return { text: "Meets the rule", tone: "good" };
  if (points > 0) return { text: "Partly meets it", tone: "mid" };
  return { text: "Misses the rule", tone: "low" };
}

/** Labels for the low / middle / high zones of a 0-100 scale. */
export const ZONE_LABELS = ["Weak", "Moderate", "Strong"] as const;

/** Matches the API's cutoffs: 34+ is the middle band, 67+ the top. */
export const MODERATE_CUTOFF = 34;
export const STRONG_CUTOFF = 67;

/** A rank among peers: (3, 155) -> "3 of 155"; no rank (a blank figure) -> a dash. */
export function rankLabel(rank: number | null | undefined, peers: number): string {
  return rank == null ? DASH : `${rank.toLocaleString("en-US")} of ${peers.toLocaleString("en-US")}`;
}
