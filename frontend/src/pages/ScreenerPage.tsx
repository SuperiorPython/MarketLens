import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { compactMoney, dateLabel, percent, ratio } from "../format";
import { buildScreenQuery, DEFAULT_FORM, type ScreenField, type ScreenForm } from "../screenParams";
import type { ScreenResponse } from "../types";

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: ScreenResponse };

const FIELDS: { field: ScreenField; label: string; hint: string }[] = [
  { field: "minGrowth", label: "Revenue growth at least (%)", hint: "latest year vs the year before" },
  { field: "minMargin", label: "Net margin at least (%)", hint: "net income / revenue" },
  { field: "minRoe", label: "Return on equity at least (%)", hint: "on average equity" },
  { field: "maxDebt", label: "Debt to equity at most", hint: "not for banks and insurers" },
  { field: "minYears", label: "Years of growth at least", hint: "in a row, up to the latest year" },
  { field: "minRevenue", label: "Revenue at least ($ millions)", hint: "both years; 0 for no minimum" },
  { field: "maxAge", label: "Latest year ended within (months)", hint: "0 for no limit" },
];

export function ScreenerPage() {
  const [form, setForm] = useState<ScreenForm>(DEFAULT_FORM);
  const [errors, setErrors] = useState<Partial<Record<ScreenField, string>>>({});
  const [state, setState] = useState<State>({ status: "loading" });
  const controller = useRef<AbortController | null>(null);

  function run(values: ScreenForm) {
    const built = buildScreenQuery(values);
    if (!built.ok) {
      setErrors(built.errors);
      return;
    }
    setErrors({});
    controller.current?.abort();
    const next = new AbortController();
    controller.current = next;
    setState({ status: "loading" });
    api<ScreenResponse>(`/screen?${built.query}`, { signal: next.signal })
      .then((data) => setState({ status: "ready", data }))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setState({ status: "error", message: (err as ApiError).message });
      });
  }

  useEffect(() => {
    run(DEFAULT_FORM);
    document.title = "Screener · MarketLens";
    return () => {
      controller.current?.abort();
      document.title = "MarketLens";
    };
  }, []);

  function submit(e: FormEvent) {
    e.preventDefault();
    run(form);
  }

  function reset() {
    setForm(DEFAULT_FORM);
    run(DEFAULT_FORM);
  }

  return (
    <section className="wide">
      <h1 className="title">Screener</h1>
      <p className="lede">
        Filter companies by figures from their latest annual report. Results are ranked by revenue
        growth. Leave a box empty to skip that filter.
      </p>

      <form className="screen-form" onSubmit={submit} noValidate>
        {FIELDS.map(({ field, label, hint }) => (
          <div key={field} className="screen-field">
            <label htmlFor={`f-${field}`}>{label}</label>
            <input
              id={`f-${field}`}
              value={form[field]}
              inputMode="decimal"
              autoComplete="off"
              onChange={(e) => setForm({ ...form, [field]: e.target.value })}
              aria-invalid={errors[field] ? true : undefined}
              aria-describedby={`h-${field}`}
            />
            <span id={`h-${field}`} className={errors[field] ? "error small" : "muted small"}>
              {errors[field] ?? hint}
            </span>
          </div>
        ))}
        <div className="screen-field screen-check">
          <label>
            <input
              type="checkbox"
              checked={form.positiveFcf}
              onChange={(e) => setForm({ ...form, positiveFcf: e.target.checked })}
            />{" "}
            Positive free cash flow
          </label>
        </div>
        <div className="screen-actions">
          <button className="button">Apply filters</button>
          <button type="button" className="button secondary" onClick={reset}>
            Reset
          </button>
        </div>
      </form>

      <div aria-live="polite">
        {state.status === "loading" && <p className="muted">Screening…</p>}
        {state.status === "error" && (
          <p role="alert" className="error">
            {state.message}
          </p>
        )}
        {state.status === "ready" && <Results data={state.data} />}
      </div>
    </section>
  );
}

function Results({ data }: { data: ScreenResponse }) {
  if (data.results.length === 0) {
    return (
      <p className="muted">
        No companies match. If you have not loaded data yet, run{" "}
        <code>python -m marketlens.bulk</code>; otherwise loosen a filter.
      </p>
    );
  }
  const shown = data.results.length;
  return (
    <>
      <p className="muted small">
        {data.total.toLocaleString("en-US")} {data.total === 1 ? "company matches" : "companies match"}
        {shown < data.total && `; showing the top ${shown}`}.
      </p>
      <div className="table-wrap">
        <table className="results">
          <caption className="sr-only">Screening results, highest revenue growth first</caption>
          <thead>
            <tr>
              <th scope="col">Company</th>
              <th scope="col">Year ended</th>
              <th scope="col" className="num">Revenue growth</th>
              <th scope="col" className="num">Net margin</th>
              <th scope="col" className="num">ROE</th>
              <th scope="col" className="num">Debt / equity</th>
              <th scope="col" className="num">Free cash flow</th>
              <th scope="col" className="num">Growth years</th>
            </tr>
          </thead>
          <tbody>
            {data.results.map((r) => (
              <tr key={r.cik}>
                <th scope="row">
                  {r.ticker ? (
                    <Link to={`/report/${encodeURIComponent(r.ticker)}`}>{r.ticker}</Link>
                  ) : null}{" "}
                  <span className="company-name">{r.name}</span>
                </th>
                <td>{dateLabel(r.period_end)}</td>
                <td className="num">{percent(r.revenue_growth)}</td>
                <td className="num">{percent(r.net_margin)}</td>
                <td className="num">{percent(r.roe)}</td>
                <td className="num">{ratio(r.debt_to_equity)}</td>
                <td className="num">{compactMoney(r.free_cash_flow)}</td>
                <td className="num">{r.growth_years}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
