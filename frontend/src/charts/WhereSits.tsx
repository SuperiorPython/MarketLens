import { rankLabel } from "../format";
import { rankAmong, sortedValues } from "../stats";
import type { IndustryPoint } from "../types";

type Key = "revenue_growth" | "net_margin" | "roe";
const METRICS: { key: Key; label: string }[] = [
  { key: "revenue_growth", label: "Revenue growth" },
  { key: "net_margin", label: "Net margin" },
  { key: "roe", label: "Return on equity" },
];

interface Props {
  points: IndustryPoint[];
  selected: IndustryPoint;
}

/** The selected company's rank on each figure, with a dot showing where that falls in the field. */
export function WhereSits({ points, selected }: Props) {
  return (
    <div>
      {METRICS.map(({ key, label }) => {
        const value = selected[key];
        const sorted = sortedValues(points.map((p) => p[key]));
        const { rank, peers } = value == null ? { rank: null, peers: sorted.length } : rankAmong(sorted, value);
        const pos = rank == null ? null : peers > 1 ? (1 - (rank - 1) / (peers - 1)) * 100 : 100;
        return (
          <div className="where" key={key}>
            <div className="where-head">
              <span className="where-label">{label}</span>
              <span className="where-rank">{rank == null ? "Not reported" : rankLabel(rank, peers)}</span>
            </div>
            <div className="where-track" role="img" aria-label={rank == null ? `${label}: not reported` : `${label}: ranked ${rankLabel(rank, peers)}`}>
              {pos != null && (
                <>
                  <div className="where-fill" style={{ width: `${pos}%` }} />
                  <div className="where-dot" style={{ left: `${pos}%` }} />
                </>
              )}
            </div>
            <div className="where-ends muted"><span>Last</span><span>First</span></div>
          </div>
        );
      })}
    </div>
  );
}
