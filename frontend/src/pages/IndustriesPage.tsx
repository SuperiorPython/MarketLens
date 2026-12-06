import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { percent } from "../format";
import { bucketOf, sortedValues } from "../stats";
import type { Industry } from "../types";

const HEAT_STEPS = 5;

type Sort = "companies" | "name" | "growth" | "margin" | "roe";

const SORTS: { value: Sort; label: string }[] = [
  { value: "companies", label: "Most companies" },
  { value: "name", label: "Name" },
  { value: "growth", label: "Median revenue growth" },
  { value: "margin", label: "Median net margin" },
  { value: "roe", label: "Median ROE" },
];

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; industries: Industry[] };

export function IndustriesPage() {
  const [sort, setSort] = useState<Sort>("companies");
  const [search, setSearch] = useState("");
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    document.title = "Industries · MarketLens";
    return () => {
      document.title = "MarketLens";
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    api<{ results: Industry[] }>(`/industries?sort=${sort}`, { signal: controller.signal })
      .then((data) => setState({ status: "ready", industries: data.results }))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setState({ status: "error", message: (err as ApiError).message });
      });
    return () => controller.abort();
  }, [sort]);

  const shown = useMemo(() => {
    if (state.status !== "ready") return [];
    const needle = search.trim().toLowerCase();
    if (!needle) return state.industries;
    return state.industries.filter(
      (i) => i.description.toLowerCase().includes(needle) || String(i.sic).startsWith(needle),
    );
  }, [state, search]);

  // Shading compares each industry with the others in the same column, over the whole list.
  const shades = useMemo(() => {
    if (state.status !== "ready") return null;
    const column = (pick: (i: Industry) => number | null) => {
      const sorted = sortedValues(state.industries.map(pick));
      return (i: Industry): number | null => {
        const v = pick(i);
        return v == null ? null : bucketOf(sorted, v, HEAT_STEPS);
      };
    };
    return {
      growth: column((i) => i.median_revenue_growth),
      margin: column((i) => i.median_net_margin),
      roe: column((i) => i.median_roe),
      most: Math.max(1, ...state.industries.map((i) => i.companies)),
    };
  }, [state]);

  return (
    <section className="wide">
      <h1 className="title">Industries</h1>
      <p className="lede">
        Companies grouped by their SEC industry code. Each row shows the middle (median) company
        in that industry for its latest year. Open one to see how its companies rank against each
        other.
      </p>

      <div className="toolbar">
        <div className="screen-field">
          <label htmlFor="industry-search">Find an industry</label>
          <input
            id="industry-search"
            value={search}
            autoComplete="off"
            placeholder="software, banks, 7372…"
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="screen-field">
          <label htmlFor="industry-sort">Sort by</label>
          <select id="industry-sort" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div aria-live="polite">
        {state.status === "loading" && <p className="muted">Loading industries…</p>}
        {state.status === "error" && (
          <p role="alert" className="error">
            {state.message}
          </p>
        )}
        {state.status === "ready" && (
          <>
            <p className="muted small">
              {shown.length.toLocaleString("en-US")} industries with at least 5 companies
              {search.trim() ? " match your search" : ""}.
            </p>
            {shown.length > 0 && shades && (
              <>
                <div className="heat-legend muted small" aria-hidden="true">
                  <span>Lower in column</span>
                  {Array.from({ length: HEAT_STEPS }, (_, n) => (
                    <span key={n} className={`heat-swatch heat-${n}`} />
                  ))}
                  <span>Higher</span>
                </div>
                <div className="table-wrap">
                  <table className="results heat">
                    <caption className="sr-only">Industries and their median figures, shaded within each column</caption>
                    <thead>
                      <tr>
                        <th scope="col">Industry</th>
                        <th scope="col">Companies</th>
                        <th scope="col" className="num">Median revenue growth</th>
                        <th scope="col" className="num">Median net margin</th>
                        <th scope="col" className="num">Median ROE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((i) => (
                        <tr key={i.sic}>
                          <th scope="row">
                            <Link to={`/industries/${i.sic}`}>{i.description}</Link>{" "}
                            <span className="company-name">{i.sic}</span>
                          </th>
                          <td>
                            <span className="count-cell">
                              <span className="count-track" aria-hidden="true">
                                <span className="count-fill" style={{ width: `${(i.companies / shades.most) * 100}%` }} />
                              </span>
                              <span className="count-number">{i.companies.toLocaleString("en-US")}</span>
                            </span>
                          </td>
                          <HeatCell value={i.median_revenue_growth} step={shades.growth(i)} />
                          <HeatCell value={i.median_net_margin} step={shades.margin(i)} />
                          <HeatCell value={i.median_roe} step={shades.roe(i)} />
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function HeatCell({ value, step }: { value: number | null; step: number | null }) {
  return (
    <td className={step == null ? "num" : `num heat-cell heat-${step}`}>{percent(value)}</td>
  );
}
