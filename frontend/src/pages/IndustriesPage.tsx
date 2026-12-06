import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { percent } from "../format";
import type { Industry } from "../types";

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
            {shown.length > 0 && (
              <div className="table-wrap">
                <table className="results">
                  <caption className="sr-only">Industries and their median figures</caption>
                  <thead>
                    <tr>
                      <th scope="col">Industry</th>
                      <th scope="col" className="num">Companies</th>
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
                        <td className="num">{i.companies.toLocaleString("en-US")}</td>
                        <td className="num">{percent(i.median_revenue_growth)}</td>
                        <td className="num">{percent(i.median_net_margin)}</td>
                        <td className="num">{percent(i.median_roe)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
