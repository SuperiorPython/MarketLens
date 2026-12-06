/** Turns the screener form (as typed) into the API's query string, or says what is wrong. */

export interface ScreenForm {
  minGrowth: string; // percent
  minMargin: string; // percent
  minRoe: string; // percent
  maxDebt: string; // debt / equity, a plain ratio
  minYears: string; // consecutive years of revenue growth
  positiveFcf: boolean;
  minRevenue: string; // millions of dollars; 0 = no minimum
  maxAge: string; // months since the latest fiscal year ended; 0 = no limit
}

export const DEFAULT_FORM: ScreenForm = {
  minGrowth: "",
  minMargin: "",
  minRoe: "",
  maxDebt: "",
  minYears: "",
  positiveFcf: false,
  minRevenue: "10",
  maxAge: "18",
};

export type ScreenField = Exclude<keyof ScreenForm, "positiveFcf">;

export type Built =
  | { ok: true; query: string }
  | { ok: false; errors: Partial<Record<ScreenField, string>> };

interface Rule {
  field: ScreenField;
  param: string;
  min: number;
  max: number;
  integer?: boolean;
  scale: number; // typed value * scale = the API's value
  unit: string; // for the error message
}

const RULES: Rule[] = [
  { field: "minGrowth", param: "min_revenue_growth", min: -100, max: 100000, scale: 0.01, unit: "%" },
  { field: "minMargin", param: "min_net_margin", min: -1000, max: 100, scale: 0.01, unit: "%" },
  { field: "minRoe", param: "min_roe", min: -1000, max: 10000, scale: 0.01, unit: "%" },
  { field: "maxDebt", param: "max_debt_to_equity", min: 0, max: 1000, scale: 1, unit: "" },
  { field: "minYears", param: "min_growth_years", min: 1, max: 50, integer: true, scale: 1, unit: "" },
  { field: "minRevenue", param: "min_revenue", min: 0, max: 10_000_000, scale: 1e6, unit: "M" },
  { field: "maxAge", param: "max_age_months", min: 0, max: 600, integer: true, scale: 1, unit: "" },
];

const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)$/;

function clean(n: number): string {
  return String(Number(n.toPrecision(12))); // 0.07 * 100 style noise, not 7.000000000000001
}

export function buildScreenQuery(form: ScreenForm): Built {
  const errors: Partial<Record<ScreenField, string>> = {};
  const params = new URLSearchParams();

  for (const rule of RULES) {
    const text = form[rule.field].trim().replace(/,/g, "");
    if (text === "") {
      // The two filters with defaults must say so explicitly, or the server's default applies.
      if (rule.field === "minRevenue" || rule.field === "maxAge") params.set(rule.param, "0");
      continue;
    }
    const value = Number(text);
    if (!NUMBER.test(text) || !Number.isFinite(value)) {
      errors[rule.field] = "Enter a number.";
    } else if (rule.integer && !Number.isInteger(value)) {
      errors[rule.field] = "Enter a whole number.";
    } else if (value < rule.min || value > rule.max) {
      errors[rule.field] = `Enter a value from ${rule.min} to ${rule.max}${rule.unit}.`;
    } else {
      params.set(rule.param, clean(value * rule.scale));
    }
  }

  if (Object.keys(errors).length > 0) return { ok: false, errors };
  if (form.positiveFcf) params.set("positive_fcf", "true");
  return { ok: true, query: params.toString() };
}
