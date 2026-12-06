import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { Scatter } from "../charts/Scatter";
import { TickerForm } from "../components/TickerForm";
import { dateLabel } from "../format";
import type { PointsResponse, Stats } from "../types";

const SHOWCASE_SIC = 7372; // software: large enough to make a good picture
const REPO = "https://github.com/SuperiorPython/MarketLens";

const FEATURES = [
  {
    to: "/report/AAPL",
    title: "Look up a company",
    text: "A plain-language report from its SEC filings: growth, profitability and financial health, with the numbers and the rule behind every rating.",
    cta: "Try AAPL",
  },
  {
    to: "/screener",
    title: "Screen thousands",
    text: "Filter every company by growth, margins, returns, debt and cash flow, at the latest report or as it stood on an earlier date.",
    cta: "Open the screener",
  },
  {
    to: "/industries",
    title: "Compare an industry",
    text: "See how each industry's companies are spread, rank them against their peers, and find where one company sits.",
    cta: "Browse industries",
  },
];

export function Home() {
  const navigate = useNavigate();
  const [stats, setStats] = useState<Stats | null>(null);
  const [showcase, setShowcase] = useState<PointsResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const quiet = () => undefined; // the page works without these, so a failure just hides them
    api<Stats>("/stats", { signal: controller.signal }).then(setStats).catch(quiet);
    api<PointsResponse>(`/industries/${SHOWCASE_SIC}/points`, { signal: controller.signal })
      .then(setShowcase)
      .catch(quiet);
    return () => controller.abort();
  }, []);

  const number = (n: number) => n.toLocaleString("en-US");
  return (
    <section className="wide home">
      <div className="hero">
        <div className="hero-text">
          <p className="kicker">SEC filings, made comparable</p>
          <h1 className="hero-title">Read the numbers behind the filings.</h1>
          <p className="lede">
            MarketLens turns public SEC filings into figures you can compare. Look up one company,
            screen thousands, or see where a company sits among its industry peers.
          </p>
          <TickerForm />
          <p className="muted small hero-links">
            Try <Link to="/report/MSFT">MSFT</Link>, <Link to="/report/JPM">JPM</Link> or{" "}
            <Link to="/report/XOM">XOM</Link>.
          </p>
        </div>
        {showcase && showcase.points.length > 0 && (
          <div className="card hero-chart">
            <h2>{showcase.description}</h2>
            <p className="muted small">
              Every dot is a company, plotted by revenue growth and net margin. Click one to see its
              industry.
            </p>
            <Scatter
              points={showcase.points}
              selectedCik={null}
              onSelect={(cik) => {
                const hit = showcase.points.find((p) => p.cik === cik);
                navigate(
                  `/industries/${SHOWCASE_SIC}${hit?.ticker ? `?company=${encodeURIComponent(hit.ticker)}` : ""}`,
                );
              }}
              label={`Scatter plot of revenue growth against net margin for ${showcase.points.length} software companies`}
            />
          </div>
        )}
      </div>

      {stats && stats.companies > 0 && (
        <div className="tiles">
          <div className="tile"><div className="tile-label">Companies</div><div className="tile-value">{number(stats.companies)}</div><div className="tile-note">with annual figures</div></div>
          <div className="tile"><div className="tile-label">Company-years</div><div className="tile-value">{number(stats.company_years)}</div><div className="tile-note">of annual results</div></div>
          <div className="tile"><div className="tile-label">Industries</div><div className="tile-value">{number(stats.industries)}</div><div className="tile-note">SEC industry codes</div></div>
          <div className="tile"><div className="tile-label">Facts stored</div><div className="tile-value">{number(stats.facts)}</div><div className="tile-note">{stats.latest_filing ? `latest filing ${dateLabel(stats.latest_filing)}` : "from SEC filings"}</div></div>
        </div>
      )}

      <div className="feature-grid">
        {FEATURES.map((f) => (
          <Link key={f.to} to={f.to} className="card feature">
            <h2>{f.title}</h2>
            <p className="muted">{f.text}</p>
            <span className="feature-cta">{f.cta} →</span>
          </Link>
        ))}
      </div>

      <div className="card about">
        <div>
          <h2>Where the data comes from</h2>
          <p className="muted">
            SEC EDGAR's public XBRL data, loaded into PostgreSQL. Every figure is the one a company
            first reported for that year, so past screens show what was known at the time.
          </p>
        </div>
        <div>
          <h2>What it leaves out</h2>
          <p className="muted">
            Stock prices and valuation, and any AI-written commentary. The ratings are fixed rules
            you can read, and nothing here is investment advice.
          </p>
        </div>
        <div>
          <h2>How it is built</h2>
          <p className="muted">
            SQL does the screening, ranking and medians; FastAPI serves it and React draws it.{" "}
            <a href={REPO}>Read the source on GitHub</a>.
          </p>
        </div>
      </div>
    </section>
  );
}
