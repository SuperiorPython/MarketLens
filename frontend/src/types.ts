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

export interface Industry {
  sic: number;
  description: string;
  companies: number;
  median_revenue_growth: number | null;
  median_net_margin: number | null;
  median_roe: number | null;
}

export interface IndustryCompany {
  cik: number;
  ticker: string | null;
  name: string;
  period_end: string;
  revenue: number | null;
  revenue_growth: number | null;
  net_margin: number | null;
  roe: number | null;
  debt_to_equity: number | null;
  free_cash_flow: number | null;
  growth_rank: number | null;
  growth_peers: number;
  margin_rank: number | null;
  margin_peers: number;
  roe_rank: number | null;
  roe_peers: number;
}

export interface IndustryResponse {
  sic: number;
  description: string;
  total: number;
  limit: number;
  results: IndustryCompany[];
}

export interface IndustryPoint {
  cik: number;
  ticker: string | null;
  name: string;
  revenue_growth: number | null;
  net_margin: number | null;
  roe: number | null;
}

export interface PointsResponse {
  sic: number;
  description: string;
  total: number;
  points: IndustryPoint[];
}

export interface Stats {
  companies: number;
  company_years: number;
  industries: number;
  facts: number;
  latest_filing: string | null;
}
