import { Link, NavLink, useLocation } from "react-router-dom";
import { TickerForm } from "./TickerForm";

function Mark() {
  return (
    <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <mask id="brand-cut" maskUnits="userSpaceOnUse" x="0" y="0" width="32" height="32">
          <rect width="32" height="32" fill="#fff" />
          <polyline points="6.9,22.4 12.8,17.8 16.9,20.1 26,9.6" fill="none" stroke="#000"
            strokeWidth="4.6" strokeLinecap="round" strokeLinejoin="round" />
        </mask>
      </defs>
      <circle cx="16" cy="16" r="10.5" fill="none" stroke="#f2b84b" strokeWidth="3" mask="url(#brand-cut)" />
      <polyline points="6.9,22.4 12.8,17.8 16.9,20.1 26,9.6" fill="none" stroke="#f0934e"
        strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Header() {
  const { pathname } = useLocation();
  return (
    <header className="header">
      <Link to="/" className="brand">
        <Mark />
        MarketLens
      </Link>
      <nav className="nav" aria-label="Main">
        <NavLink to="/" end>
          Look up
        </NavLink>
        <NavLink to="/screener">Screener</NavLink>
        <NavLink to="/industries">Industries</NavLink>
      </nav>
      {pathname !== "/" && <TickerForm compact />}
    </header>
  );
}
