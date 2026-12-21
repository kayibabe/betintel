import { useState } from "react";
import { dateOnly, money, odds, pct, signedPct } from "../api";
import { BandBadge, Empty, ErrorBanner, Loading, useApi } from "../components/ui";
import type { Ticket } from "../types";

const BANDS = ["ALL", "LOW", "MEDIUM", "HIGH"];

export default function TicketHistory() {
  const [band, setBand] = useState("ALL");
  const path = band === "ALL" ? "/tickets?limit=100" : `/tickets?limit=100&band=${band}`;
  const { data, error, loading } = useApi<Ticket[]>(path);

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;

  return (
    <>
      <div className="filters">
        {BANDS.map((option) => (
          <button key={option} className={`chip ${band === option ? "active" : ""}`} onClick={() => setBand(option)}>
            {option === "ALL" ? "All bands" : option}
          </button>
        ))}
      </div>

      {!data || data.length === 0 ? (
        <Empty title="No tickets in history yet">
          Generated tickets appear here permanently, won or lost. Nothing is ever deleted.
        </Empty>
      ) : (
        <div className="grid" style={{ gap: 14 }}>
          {data.map((ticket) => (
            <div className="card" key={ticket.id}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                  <BandBadge band={ticket.band} label={ticket.band_label} />
                  <span className="muted small">{dateOnly(ticket.date)}</span>
                  <span className={`badge status-${ticket.status}`}>{ticket.status}</span>
                </div>
                <div className="mono">
                  <strong>{odds(ticket.combined_odds)}</strong>{" "}
                  <span className="muted small">· p {pct(ticket.probability)} · EV {signedPct(ticket.expected_value)}</span>
                </div>
              </div>

              <div className="legs">
                {ticket.legs.map((leg, index) => (
                  <div className="leg" key={leg.id}>
                    <span className="num">{index + 1}</span>
                    <span className="fixture">
                      {leg.fixture} <span className="muted">· {leg.market_label}</span>
                    </span>
                    {leg.result && <span className={`badge status-${leg.result}`}>{leg.result}</span>}
                    <span className="price">{odds(leg.price)}</span>
                  </div>
                ))}
              </div>

              <div className="small muted" style={{ marginTop: 10 }}>
                Stake {ticket.stake.toFixed(2)}u · Return {ticket.return_amount === null ? "—" : `${ticket.return_amount.toFixed(2)}u`} · Profit{" "}
                <strong className={(ticket.profit ?? 0) >= 0 ? "good" : "bad"}>
                  {ticket.profit === null ? "—" : money(ticket.profit)}
                </strong>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
