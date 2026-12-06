import { useMemo, useState, type MouseEvent } from "react";
import { percent } from "../format";
import { chartDomain, clamp, niceTicks, quantile, sortedValues } from "../stats";
import type { IndustryPoint } from "../types";

const W = 640;
const H = 340;
const LEFT = 56;
const RIGHT = 620;
const TOP = 16;
const BOTTOM = 306;
const HIT = 14; // pointer distance, in screen pixels, that still counts as "on" a dot

interface Props {
  points: IndustryPoint[];
  selectedCik: number | null;
  onSelect: (cik: number) => void;
  /** Replaces the default screen-reader description. */
  label?: string;
}

const pct0 = (v: number) => `${Math.round(v * 100)}%`;

/** Revenue growth (across) against net margin (up), one dot per company. */
export function Scatter({ points, selectedCik, onSelect, label }: Props) {
  const [hoverCik, setHoverCik] = useState<number | null>(null);

  const chart = useMemo(() => {
    const plotted = points.filter((p) => p.revenue_growth != null && p.net_margin != null);
    const gs = sortedValues(plotted.map((p) => p.revenue_growth));
    const ms = sortedValues(plotted.map((p) => p.net_margin));
    const dx = chartDomain(gs);
    const dy = chartDomain(ms);
    const sx = (v: number) => LEFT + ((clamp(v, dx.lo, dx.hi) - dx.lo) / (dx.hi - dx.lo)) * (RIGHT - LEFT);
    const sy = (v: number) => BOTTOM - ((clamp(v, dy.lo, dy.hi) - dy.lo) / (dy.hi - dy.lo)) * (BOTTOM - TOP);
    const dots = plotted.map((p) => ({
      p,
      cx: sx(p.revenue_growth as number),
      cy: sy(p.net_margin as number),
      off:
        (p.revenue_growth as number) < dx.lo || (p.revenue_growth as number) > dx.hi ||
        (p.net_margin as number) < dy.lo || (p.net_margin as number) > dy.hi,
    }));
    return {
      dots,
      xTicks: niceTicks(dx.lo, dx.hi, 7).map((t) => ({ t, x: sx(t) })),
      yTicks: niceTicks(dy.lo, dy.hi, 6).map((t) => ({ t, y: sy(t) })),
      medX: gs.length ? sx(quantile(gs, 0.5) as number) : null,
      medY: ms.length ? sy(quantile(ms, 0.5) as number) : null,
    };
  }, [points]);

  function nearest(e: MouseEvent<SVGSVGElement>): number | null {
    const rect = e.currentTarget.getBoundingClientRect();
    const k = W / rect.width;
    const x = (e.clientX - rect.left) * k;
    const y = (e.clientY - rect.top) * k;
    let best: number | null = null;
    let bestD = (HIT * k) ** 2;
    for (const d of chart.dots) {
      const dist = (d.cx - x) ** 2 + (d.cy - y) ** 2;
      if (dist <= bestD) {
        bestD = dist;
        best = d.p.cik;
      }
    }
    return best;
  }

  const selected = chart.dots.find((d) => d.p.cik === selectedCik);
  const hovered = chart.dots.find((d) => d.p.cik === hoverCik);
  const others = chart.dots.filter((d) => d.p.cik !== selectedCik);

  if (chart.dots.length === 0) {
    return <p className="muted">No company in this industry reports both growth and margin.</p>;
  }

  return (
    <div className="chart-wrap">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={
          label ??
          `Scatter plot of revenue growth against net margin for ${chart.dots.length} companies. The table below lists the same companies.`
        }
        className="chart-svg"
        onPointerMove={(e) => setHoverCik(nearest(e))}
        onPointerLeave={() => setHoverCik(null)}
        onClick={(e) => {
          const hit = nearest(e);
          if (hit != null) onSelect(hit);
        }}
      >
        {chart.xTicks.map(({ t, x }) => (
          <g key={`x${t}`}>
            <line x1={x} x2={x} y1={TOP} y2={BOTTOM} className="grid" />
            <text x={x} y={324} textAnchor="middle" className="tick-label">{pct0(t)}</text>
          </g>
        ))}
        {chart.yTicks.map(({ t, y }) => (
          <g key={`y${t}`}>
            <line x1={LEFT} x2={RIGHT} y1={y} y2={y} className="grid" />
            <text x={48} y={y + 4} textAnchor="end" className="tick-label">{pct0(t)}</text>
          </g>
        ))}
        {chart.medX != null && <line x1={chart.medX} x2={chart.medX} y1={TOP} y2={BOTTOM} className="median-line" />}
        {chart.medY != null && <line x1={LEFT} x2={RIGHT} y1={chart.medY} y2={chart.medY} className="median-line" />}
        {chart.medX != null && <text x={chart.medX + 6} y={28} className="tick-label">median growth</text>}
        {chart.medY != null && <text x={RIGHT - 6} y={chart.medY - 6} textAnchor="end" className="tick-label">median margin</text>}

        {others.map((d) => (
          <circle key={d.p.cik} cx={d.cx} cy={d.cy} r={4} className={d.off ? "dot dot-off" : "dot"} />
        ))}
        {hovered && hovered.p.cik !== selectedCik && (
          <circle cx={hovered.cx} cy={hovered.cy} r={6} className="dot dot-hover" />
        )}
        {selected && (
          <>
            <circle cx={selected.cx} cy={selected.cy} r={7} className="dot-selected" />
            <text
              x={selected.cx > RIGHT - 80 ? selected.cx - 12 : selected.cx + 12}
              y={selected.cy - 10}
              textAnchor={selected.cx > RIGHT - 80 ? "end" : "start"}
              className="dot-label"
            >
              {selected.p.ticker ?? selected.p.name}
            </text>
          </>
        )}
        <text x={(LEFT + RIGHT) / 2} y={338} textAnchor="middle" className="tick-label">Revenue growth, latest year</text>
        <text transform={`rotate(-90 12 ${(TOP + BOTTOM) / 2})`} x={12} y={(TOP + BOTTOM) / 2} textAnchor="middle" className="tick-label">
          Net margin
        </text>
      </svg>
      {hovered && (
        <div
          className="chart-tip"
          role="status"
          style={{ left: `${(hovered.cx / W) * 100}%`, top: `${(hovered.cy / H) * 100}%` }}
        >
          <div className="chart-tip-name">{hovered.p.ticker ? `${hovered.p.ticker} · ` : ""}{hovered.p.name}</div>
          <div><b>{percent(hovered.p.revenue_growth)}</b> growth</div>
          <div><b>{percent(hovered.p.net_margin)}</b> net margin</div>
        </div>
      )}
    </div>
  );
}
