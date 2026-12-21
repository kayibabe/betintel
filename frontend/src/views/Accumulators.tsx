import { useState } from "react";
import { api, odds, pct, signedPct } from "../api";
import { BandBadge, Empty, ErrorBanner, Loading, useApi } from "../components/ui";
import type { AccumulatorDay, Band } from "../types";

function BandCard({ band }: { band: Band }) {
  const ticket = band.ticket;
  return (
    <div className={`card band-card ${band.band}`}>
      <div className="band-head">
        <div>
          <div className="band-title">{band.band === "LOW" ? "Lower odds" : band.band === "MEDIUM" ? "Medium odds" : "High odds"}</div>
          <div className="band-range">
            {band.min_odds.toFixed(2)} – {band.max_odds === null ? "∞" : band.max_odds.toFixed(2)}
          </div>
        </div>
        {ticket ? (
          <span className={`badge status-${ticket.status}`}>{ticket.status}</span>
        ) : (
          <span className="badge tier-C">NO BET</span>
        )}
      </div>

      {ticket ? (
        <>
          <div className="band-stats">
            <div className="band-stat">
              <div className="k">Combined odds</div>
              <div className="v mono">{odds(ticket.combined_odds)}</div>
            </div>
            <div className="band-stat">
              <div className="k">Est. probability</div>
              <div className="v mono">{pct(ticket.probability)}</div>
            </div>
            <div className="band-stat">
              <div className="k">Expected value</div>
              <div className={`v mono ${ticket.expected_value >= 0 ? "good" : "bad"}`}>
                {signedPct(ticket.expected_value)}
              </div>
            </div>
          </div>

          <div className="legs">
            {ticket.legs.map((leg, index) => (
              <div className="leg" key={leg.id}>
                <span className="num">{index + 1}</span>
                <span className="fixture">
                  {leg.fixture} <span className="muted">· {leg.market_label}</span>
                  {leg.result && (
                    <span className={`badge status-${leg.result}`} style={{ marginLeft: 8 }}>
                      {leg.result}
                    </span>
                  )}
                </span>
                <span className="price">{odds(leg.price)}</span>
              </div>
            ))}
          </div>

          <div className="small muted" style={{ marginTop: 12 }}>
            Stake {ticket.stake.toFixed(2)}u · {ticket.legs_count} legs
            {ticket.profit !== null && (
              <>
                {" "}· Profit <strong className={ticket.profit >= 0 ? "good" : "bad"}>{ticket.profit.toFixed(2)}u</strong>
              </>
            )}
          </div>
        </>
      ) : (
        <div style={{ marginTop: 14 }}>
          <Empty title="No qualifying ticket">
            Insufficient validated legs for this band. The system does not force a ticket.
          </Empty>
        </div>
      )}
    </div>
  );
}

export default function Accumulators({ day }: { day: string }) {
  const { data, error, loading, reload } = useApi<AccumulatorDay>(day ? `/accumulators?day=${day}` : null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const generate = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await api.post<Record<string, unknown>>("/accumulators/generate", day ? { day } : {});
      setNotice(JSON.stringify(result).slice(0, 300));
      reload();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;

  return (
    <>
      <div className="buttons" style={{ marginBottom: 16 }}>
        <button className="btn primary" onClick={generate} disabled={busy}>
          {busy ? "Generating…" : "Generate today's tickets"}
        </button>
        {notice && <span className="small muted" style={{ alignSelf: "center" }}>{notice}</span>}
      </div>

      {data?.no_bet && (
        <div className="banner no-bet">
          <div>
            <strong>NO BET TODAY</strong>
            <span className="small">No band could be filled from validated selections.</span>
          </div>
        </div>
      )}

      <div className="grid cols-3">
        {(data?.bands ?? []).map((band) => (
          <BandCard key={band.band} band={band} />
        ))}
      </div>

      <div className="banner info" style={{ marginTop: 18 }}>
        <div>
          <strong>How to read a ticket</strong>
          <span className="small">
            Combined odds are the product of the leg prices recorded at generation time. The estimated probability
            assumes independent legs (with a haircut for same-league pairs). A profitable high-odds strategy can still
            lose on most days.
          </span>
        </div>
      </div>
    </>
  );
}
