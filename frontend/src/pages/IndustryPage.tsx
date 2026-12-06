import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api";
import { compactMoney, percent, ratio, rankLabel } from "../format";
import type { IndustryResponse } from "../types";

type Sort = "growth" | "margin" | "roe" | "revenue";

const SORTS: { value: Sort; label: string }[] = [
  { value: "growth", label: "Revenue growth rank" },
  { value: "margin", label: "Net margin rank" },
  { value: "roe", label: "ROE rank" },
  { value: "revenue", label: "Revenue" },
];

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: IndustryResponse };

export function IndustryPage() {
  const { sic } = useParams();
  const [sort, setSort] = useState<Sort>("growth");
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    api<IndustryResponse>(`/industries/${encodeURIComponent(sic ?? "")}?sort=${sort}`, {
      signal: controller.signal,
    })
      .then((data) => {
        setState({ status: "ready", data });
        document.title = `${data.description} · MarketLens`;
      })
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setState({ status: "error", message: (err as ApiError).message });
      });
    return () => {
      controller.abort();
      document.title = "MarketLens";
    };
  }, [sic, sort]);

  if (state.status === "error") {
    return (
      <section className="wide">
        <p role="alert" className="error">
          {state.message}
        </p>
        <p>
          <Link to="/industries">Back to all industries</Link>
        </p>
      </section>
    );
  }
  if (state.status === "loading") return <p className="muted">Loading industry…</p>;

  const { data } = state;
  const shown = data.results.length;
  return (
    <section className="wide">
      <p className="small">
        <Link to="/industries">All industries</Link>
      </p>
      <h1 className="title">{data.description}</h1>
      <p className="muted subtitle">SIC {data.sic}</p>
      <p className="lede">
        {data.total.toLocaleString("en-US")} {data.total === 1 ? "company" : "companies"} with a
        recent annual report. A rank of 1 is best. Ranks only count companies that have that
        figure, so the number of peers can differ between columns.
      </p>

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
                  <tr key={c.cik}>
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
