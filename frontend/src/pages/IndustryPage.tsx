import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api";
import { Scatter } from "../charts/Scatter";
import { Strips } from "../charts/Strips";
import { WhereSits } from "../charts/WhereSits";
import { compactMoney, percent, ratio, rankLabel } from "../format";
import { quantile, sortedValues } from "../stats";
import type { IndustryPoint, IndustryResponse, PointsResponse } from "../types";

type Sort = "growth" | "margin" | "roe" | "revenue";

const SORTS: { value: Sort; label: string }[] = [
  { value: "growth", label: "Revenue growth rank" },
  { value: "margin", label: "Net margin rank" },
  { value: "roe", label: "ROE rank" },
  { value: "revenue", label: "Revenue" },
];

type Loaded<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

export function IndustryPage() {
  const { sic } = useParams();
  const [params] = useSearchParams();
  const [sort, setSort] = useState<Sort>("growth");
  const [table, setTable] = useState<Loaded<IndustryResponse>>({ status: "loading" });
  const [points, setPoints] = useState<Loaded<PointsResponse>>({ status: "loading" });
  const [chosen, setChosen] = useState<number | null>(null);

  useEffect(() => setChosen(null), [sic]);

  useEffect(() => {
    const controller = new AbortController();
    setPoints({ status: "loading" });
    api<PointsResponse>(`/industries/${encodeURIComponent(sic ?? "")}/points`, { signal: controller.signal })
      .then((data) => setPoints({ status: "ready", data }))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setPoints({ status: "error", message: (err as ApiError).message });
      });
    return () => controller.abort();
  }, [sic]);

  useEffect(() => {
    const controller = new AbortController();
    setTable({ status: "loading" });
    api<IndustryResponse>(`/industries/${encodeURIComponent(sic ?? "")}?sort=${sort}`, {
      signal: controller.signal,
    })
      .then((data) => {
        setTable({ status: "ready", data });
        document.title = `${data.description} · MarketLens`;
      })
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setTable({ status: "error", message: (err as ApiError).message });
      });
    return () => {
      controller.abort();
      document.title = "MarketLens";
    };
  }, [sic, sort]);

  const allPoints = points.status === "ready" ? points.data.points : [];
  const wanted = (params.get("company") ?? "").toUpperCase();
  const selectedCik = useMemo(() => {
    if (chosen != null) return chosen;
    const fromLink = wanted ? allPoints.find((p) => p.ticker?.toUpperCase() === wanted) : undefined;
    if (fromLink) return fromLink.cik;
    return table.status === "ready" ? (table.data.results[0]?.cik ?? null) : null;
  }, [chosen, wanted, allPoints, table]);
  const selected: IndustryPoint | null = allPoints.find((p) => p.cik === selectedCik) ?? null;

  const medians = useMemo(() => {
    const med = (key: "revenue_growth" | "net_margin" | "roe") =>
      quantile(sortedValues(allPoints.map((p) => p[key])), 0.5);
    return {
      growth: med("revenue_growth"),
      margin: med("net_margin"),
      roe: med("roe"),
      roeCount: sortedValues(allPoints.map((p) => p.roe)).length,
    };
  }, [allPoints]);

  if (table.status === "error") {
    return (
      <section className="wide">
        <p role="alert" className="error">
          {table.message}
        </p>
        <p>
          <Link to="/industries">Back to all industries</Link>
        </p>
      </section>
    );
  }
  if (table.status === "loading" && points.status === "loading") {
    return <p className="muted wide">Loading industry…</p>;
  }
  if (table.status === "loading") return <p className="muted wide">Loading industry…</p>;

  const data = table.data;
  const shown = data.results.length;
  return (
    <section className="wide">
      <p className="small">
        <Link to="/industries">← All industries</Link>
      </p>
      <h1 className="title">{data.description}</h1>
      <p className="subtitle muted">SIC {data.sic}</p>
      <p className="lede">
        {data.total.toLocaleString("en-US")} {data.total === 1 ? "company" : "companies"} with a
        recent annual report. A rank of 1 is best. Ranks only count companies that have that
        figure, so the number of peers can differ between columns.
      </p>

      {points.status === "ready" && (
        <div className="tiles">
          <div className="tile"><div className="tile-label">Companies</div><div className="tile-value">{data.total.toLocaleString("en-US")}</div><div className="tile-note">with a recent annual report</div></div>
          <div className="tile"><div className="tile-label">Median revenue growth</div><div className="tile-value">{percent(medians.growth)}</div><div className="tile-note">industry median</div></div>
          <div className="tile"><div className="tile-label">Median net margin</div><div className="tile-value">{percent(medians.margin)}</div><div className="tile-note">industry median</div></div>
          <div className="tile"><div className="tile-label">Median ROE</div><div className="tile-value">{percent(medians.roe)}</div><div className="tile-note">{medians.roeCount.toLocaleString("en-US")} companies report it</div></div>
        </div>
      )}

      {points.status === "loading" && <p className="muted">Loading charts…</p>}
      {points.status === "error" && (
        <p role="alert" className="error">
          Charts unavailable: {points.message}
        </p>
      )}
      {points.status === "ready" && (
        <>
          <div className="chart-grid">
            <div className="card chart-main">
              <h2>Growth and profitability</h2>
              <p className="muted small">Each dot is a company. Lines mark the industry median. Click a dot to highlight it.</p>
              <Scatter points={allPoints} selectedCik={selectedCik} onSelect={setChosen} />
            </div>
            <div className="card">
              <h2>{selected ? `Where ${selected.ticker ?? selected.name} sits` : "Where a company sits"}</h2>
              <p className="muted small">Rank among peers; the dot marks its place in the field.</p>
              {selected ? (
                <WhereSits points={allPoints} selected={selected} />
              ) : (
                <p className="muted">Pick a company in the table to see its ranks.</p>
              )}
            </div>
          </div>
          <div className="card">
            <h2>How the industry is spread</h2>
            <p className="muted small">The shaded band is the middle half of companies; the tick is the median.</p>
            <Strips points={allPoints} selected={selected} />
          </div>
        </>
      )}

      <div className="toolbar">
        <div className="screen-field">
          <label htmlFor="company-sort">Sort by</label>
          <select id="company-sort" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {shown === 0 ? (
        <p className="muted">No companies in this industry have recent figures.</p>
      ) : (
        <>
          {shown < data.total && (
            <p className="muted small">Showing the first {shown} of {data.total.toLocaleString("en-US")}.</p>
          )}
          <div className="table-wrap">
            <table className="results">
              <caption className="sr-only">Companies in {data.description}, with ranks</caption>
              <thead>
                <tr>
                  <th scope="col"><span className="sr-only">Highlight</span></th>
                  <th scope="col">Company</th>
                  <th scope="col" className="num">Revenue</th>
                  <th scope="col" className="num">Revenue growth</th>
                  <th scope="col" className="num">Growth rank</th>
                  <th scope="col" className="num">Net margin</th>
                  <th scope="col" className="num">Margin rank</th>
                  <th scope="col" className="num">ROE</th>
                  <th scope="col" className="num">ROE rank</th>
                  <th scope="col" className="num">Debt / equity</th>
                  <th scope="col" className="num">Free cash flow</th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((c) => (
                  <tr key={c.cik} className={c.cik === selectedCik ? "row-selected" : undefined}>
                    <td className="pick">
                      <button
                        type="button"
                        className="pick-button"
                        aria-pressed={c.cik === selectedCik}
                        aria-label={`Highlight ${c.ticker ?? c.name} in the charts`}
                        onClick={() => setChosen(c.cik)}
                      />
                    </td>
                    <th scope="row">
                      {c.ticker ? (
                        <Link to={`/report/${encodeURIComponent(c.ticker)}`}>{c.ticker}</Link>
                      ) : null}{" "}
                      <span className="company-name">{c.name}</span>
                    </th>
                    <td className="num">{compactMoney(c.revenue)}</td>
                    <td className="num">{percent(c.revenue_growth)}</td>
                    <td className="num">{rankLabel(c.growth_rank, c.growth_peers)}</td>
                    <td className="num">{percent(c.net_margin)}</td>
                    <td className="num">{rankLabel(c.margin_rank, c.margin_peers)}</td>
                    <td className="num">{percent(c.roe)}</td>
                    <td className="num">{rankLabel(c.roe_rank, c.roe_peers)}</td>
                    <td className="num">{ratio(c.debt_to_equity)}</td>
                    <td className="num">{compactMoney(c.free_cash_flow)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
