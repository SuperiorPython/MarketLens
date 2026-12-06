import { Link, NavLink, useLocation } from "react-router-dom";
import { TickerForm } from "./TickerForm";

export function Header() {
  const { pathname } = useLocation();
  return (
    <header className="header">
      <Link to="/" className="brand">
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
