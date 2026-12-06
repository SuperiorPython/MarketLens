export type CategoryKey = "growth" | "profitability" | "financial_health";
export type Rating = "Strong" | "Moderate" | "Weak" | "Unavailable";

export interface Signal {
  id: string;
  label: string;
  value: number | null;
  points: number | null; // 0, 0.5, 1; null = shown but not scored
  finding: string;
  rule: string;
}

export interface Category {
  title: string;
  rating: Rating;
  score: number | null; // 0-100
  signals: Signal[];
}

export interface DataQualityNote {
  level: "warn" | "info";
  text: string;
}

export interface KeyFigures {
  latest_fiscal_year_end: string | null;
  latest_fiscal_year_available_from: string | null;
  ttm_through: string | null;
  revenue: number | null;
  net_income: number | null;
  free_cash_flow: number | null;
}

export interface Report {
  ticker: string;
  entity_name: string | null;
  cik: number | null;
  sic: number | null;
  sic_description: string | null;
  is_financial: boolean;
  as_of: string;
  summary: string;
  categories: Record<CategoryKey, Category>;
  key_figures: KeyFigures;
  data_quality: DataQualityNote[];
  method: { scoring: string; disclaimer: string };
}

export interface ScreenResult {
  cik: number;
  ticker: string | null;
  name: string;
  period_end: string;
  revenue_growth: number | null;
  net_margin: number | null;
  roe: number | null;
  debt_to_equity: number | null;
  free_cash_flow: number | null;
  growth_years: number;
}

export interface ScreenResponse {
  total: number;
  limit: number;
  results: ScreenResult[];
}
