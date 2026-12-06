import { Navigate, Route, Routes } from "react-router-dom";
import { Header } from "./components/Header";
import { Home } from "./pages/Home";
import { IndustriesPage } from "./pages/IndustriesPage";
import { IndustryPage } from "./pages/IndustryPage";
import { ReportPage } from "./pages/ReportPage";
import { ScreenerPage } from "./pages/ScreenerPage";

export default function App() {
  return (
    <>
      <Header />
      <main className="page">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/screener" element={<ScreenerPage />} />
          <Route path="/industries" element={<IndustriesPage />} />
          <Route path="/industries/:sic" element={<IndustryPage />} />
          <Route path="/report/:ticker" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}
