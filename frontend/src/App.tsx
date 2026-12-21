import { useEffect, useState } from "react";
import { useApi } from "./components/ui";
import type { Health } from "./types";
import Dashboard from "./views/Dashboard";
import Fixtures from "./views/Fixtures";
import MarketSelection from "./views/MarketSelection";
import Accumulators from "./views/Accumulators";
import PerformanceView from "./views/Performance";
import TicketHistory from "./views/TicketHistory";
import Models from "./views/Models";
import Settings from "./views/Settings";

const NAV = [
  { id: "dashboard", label: "Executive Dashboard", icon: "◈" },
  { id: "fixtures", label: "Daily Fixtures", icon: "⚽" },
  { id: "market", label: "Market Selection", icon: "◎" },
  { id: "accumulators", label: "Daily Accumulators", icon: "▤" },
  { id: "performance", label: "Performance & ROI", icon: "↗" },
  { id: "tickets", label: "Ticket History", icon: "▥" },
  { id: "models", label: "Models & Calibration", icon: "◇" },
  { id: "settings", label: "API & System Settings", icon: "⚙" },
] as const;

type ViewId = (typeof NAV)[number]["id"];

export default function App() {
  const [view, setView] = useState<ViewId>("dashboard");
  const [day, setDay] = useState("");
  const health = useApi<Health>("/health");

  useEffect(() => {
    if (!day && health.data?.today) setDay(health.data.today);
  }, [health.data, day]);

  const title = NAV.find((item) => item.id === view)?.label ?? "QwantEj";

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">Q</div>
          <div>
            <div className="brand-title">QwantEj</div>
            <div className="brand-sub">Intelligence</div>
          </div>
        </div>
        <nav className="nav">
          {NAV.map((item) => (
            <button
              key={item.id}
              className={view === item.id ? "active" : ""}
              onClick={() => setView(item.id)}
            >
              <span className="icon">{item.icon}</span>
              {item.label}
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div>
            <span className={`dot ${health.data ? "on" : ""}`} />
            {health.data ? "Backend online" : "Backend offline"}
          </div>
          <div>{health.data?.demo_mode ? "Demo mode" : "Live mode"} · {health.data?.timezone ?? "CAT"}</div>
          <div style={{ marginTop: 6, opacity: 0.7 }}>EV over win rate. CLV is the north star.</div>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <h1>{title}</h1>
          <div className="spacer" />
          <input
            type="date"
            className="date-input"
            value={day}
            onChange={(event) => setDay(event.target.value)}
            aria-label="Selected day"
          />
        </header>

        <main className="content">
          {view === "dashboard" && <Dashboard day={day} demoMode={health.data?.demo_mode ?? true} />}
          {view === "fixtures" && <Fixtures day={day} />}
          {view === "market" && <MarketSelection day={day} />}
          {view === "accumulators" && <Accumulators day={day} />}
          {view === "performance" && <PerformanceView />}
          {view === "tickets" && <TicketHistory />}
          {view === "models" && <Models />}
          {view === "settings" && <Settings />}
        </main>
      </div>
    </div>
  );
}
