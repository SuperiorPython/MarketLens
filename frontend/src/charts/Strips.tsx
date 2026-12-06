import { percent } from "../format";
import { chartDomain, clamp, jitter, niceTicks, quantile, sortedValues } from "../stats";
import type { IndustryPoint } from "../types";

const W = 560;
const LEFT = 14;
const RIGHT = 546;

type Key = "revenue_growth" | "net_margin" | "roe";
const METRICS: { key: Key; label: string }[] = [
  { key: "revenue_growth", label: "Revenue growth" },
  { key: "net_margin", label: "Net margin" },
  { key: "roe", label: "Return on equity" },
];

interface Props {
  points: IndustryPoint[];
  selected: IndustryPoint | null;
}

/** One strip per figure: every company as a dot, the middle half shaded, the median marked. */
export function Strips({ points, selected }: Props) {
  const rows = METRICS.map(({ key, label }) => {
    const sorted = sortedValues(points.map((p) => p[key]));
    const d = chartDomain(sorted);
    const px = (v: number) => LEFT + ((clamp(v, d.lo, d.hi) - d.lo) / (d.hi - d.lo)) * (RIGHT - LEFT);
    const q1 = quantile(sorted, 0.25);
    const med = quantile(sorted, 0.5);
    const q3 = quantile(sorted, 0.75);
    const mine = selected ? selected[key] : null;
    return {
      key, label, d, px, q1, med, q3, mine,
      count: sorted.length,
      dots: points.filter((p) => p[key] != null && p.cik !== selected?.cik),
      ticks: niceTicks(d.lo, d.hi, 5),
    };
  });

  return (
    <div>
      {rows.map((r) => (
        <div className="strip" key={r.key}>
          <div className="strip-label">
            <div className="strip-name">{r.label}</div>
            <div className="muted small">median {percent(r.med)}</div>
          </div>
          {r.count === 0 ? (
            <p className="muted small">No company reports this.</p>
          ) : (
            <svg
              viewBox={`0 0 ${W} 76`}
              role="img"
              aria-label={`${r.label} for ${r.count} companies: middle half from ${percent(r.q1)} to ${percent(r.q3)}, median ${percent(r.med)}${r.mine != null && selected ? `; ${selected.ticker ?? selected.name} at ${percent(r.mine)}` : ""}`}
              className="chart-svg"
            >
              {r.q1 != null && r.q3 != null && (
                <rect x={r.px(r.q1)} y={10} width={Math.max(2, r.px(r.q3) - r.px(r.q1))} height={40} rx={4} className="band" />
              )}
              {r.med != null && <line x1={r.px(r.med)} x2={r.px(r.med)} y1={8} y2={52} className="median-tick" />}
              {r.dots.map((p) => (
                <circle key={p.cik} cx={r.px(p[r.key] as number)} cy={30 + jitter(p.cik) * 14} r={3.5} className="dot" />
              ))}
              {r.mine != null && selected && (
                <>
                  <circle cx={r.px(r.mine)} cy={30} r={6} className="dot-selected" />
                  <text
                    x={r.px(r.mine)}
                    y={8}
                    textAnchor={r.px(r.mine) > RIGHT - 70 ? "end" : r.px(r.mine) < LEFT + 70 ? "start" : "middle"}
                    className="dot-label"
                  >
                    {(selected.ticker ?? selected.name) + " " + percent(r.mine)}
                  </text>
                </>
              )}
              {r.ticks.map((t) => (
                <text key={t} x={r.px(t)} y={70} textAnchor="middle" className="tick-label">{Math.round(t * 100)}%</text>
              ))}
            </svg>
          )}
        </div>
      ))}
      <details className="table-view">
        <summary>View as a table</summary>
        <table className="results">
          <thead>
            <tr>
              <th scope="col">Figure</th>
              <th scope="col" className="num">Lower quartile</th>
              <th scope="col" className="num">Median</th>
              <th scope="col" className="num">Upper quartile</th>
              <th scope="col" className="num">{selected ? (selected.ticker ?? selected.name) : "Selected"}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.label}</th>
                <td className="num">{percent(r.q1)}</td>
                <td className="num">{percent(r.med)}</td>
                <td className="num">{percent(r.q3)}</td>
                <td className="num">{percent(r.mine)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
