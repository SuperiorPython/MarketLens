import { compactMoney, dateLabel } from "../format";
import type { KeyFigures as Figures } from "../types";

export function KeyFigures({ figures }: { figures: Figures }) {
  const period = figures.ttm_through
    ? `twelve months to ${dateLabel(figures.ttm_through)}`
    : "latest fiscal year";
  const items: [string, string, string?][] = [
    ["Revenue", compactMoney(figures.revenue), period],
    ["Net income", compactMoney(figures.net_income), period],
    ["Free cash flow", compactMoney(figures.free_cash_flow), period],
    [
      "Latest fiscal year",
      dateLabel(figures.latest_fiscal_year_end),
      figures.latest_fiscal_year_available_from
        ? `filed ${dateLabel(figures.latest_fiscal_year_available_from)}`
        : undefined,
    ],
  ];
  return (
    <div className="tiles">
      {items.map(([label, value, note]) => (
        <div className="tile" key={label}>
          <div className="tile-label">{label}</div>
          <div className="tile-value">{value}</div>
          {note && <div className="tile-note">{note}</div>}
        </div>
      ))}
    </div>
  );
}
