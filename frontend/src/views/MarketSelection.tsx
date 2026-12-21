import { useMemo, useState } from "react";
import { kickoff, odds, pct, pp, signedPct } from "../api";
import { Empty, ErrorBanner, Loading, TierBadge, useApi } from "../components/ui";
import type { Selection } from "../types";

const TIERS = ["ALL", "A", "B", "C", "UNQUALIFIED"];

function Metric({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div>
      <div className="muted small">{label}</div>
      <div className={`mono ${tone ?? ""}`} style={{ fontWeight: 600 }}>
        {value}
      </div>
    </div>
  );
}

export default function MarketSelection({ day }: { day: string }) {
  const [tier, setTier] = useState("ALL");
  const [market, setMarket] = useState("ALL");
  const { data, error, loading } = useApi<Selection[]>(day ? `/selections?day=${day}` : null);

  const markets = useMemo(
    () => ["ALL", ...Array.from(new Set((data ?? []).map((row) => row.market))).sort()],
    [data],
  );
  const filtered = (data ?? []).filter(
    (row) => (tier === "ALL" || row.tier === tier) && (market === "ALL" || row.market === market),
  );

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;

  return (
    <>
      <div className="filters">
        {TIERS.map((option) => (
          <button key={option} className={`chip ${tier === option ? "active" : ""}`} onClick={() => setTier(option)}>
            {option === "ALL" ? "All tiers" : option === "UNQUALIFIED" ? "No value" : `Tier ${option}`}
          </button>
        ))}
        <select
          className="date-input"
          value={market}
          onChange={(event) => setMarket(event.target.value)}
          style={{ marginLeft: "auto" }}
        >
          {markets.map((option) => (
            <option key={option} value={option}>
              {option === "ALL" ? "All markets" : option}
            </option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <Empty title="No selections for this filter">
          Run the daily pipeline to evaluate today&apos;s fixtures against the bookmaker odds.
        </Empty>
      ) : (
        <div className="grid" style={{ gap: 14 }}>
          {filtered.map((row) => (
            <div className="card" key={row.id}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                <div>
                  <strong>
                    {row.home} vs {row.away}
                  </strong>
                  <div className="muted small">
                    {row.league} · {kickoff(row.kickoff)}
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <span className="badge tier-UNQUALIFIED">{row.market_label}</span>
                  <TierBadge tier={row.tier} />
                </div>
              </div>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(118px, 1fr))",
                  gap: 12,
                  marginTop: 14,
                }}
              >
                <Metric label="Calibrated probability" value={pct(row.calibrated_probability)} tone="good" />
                <Metric label="Raw model probability" value={pct(row.raw_probability)} />
                <Metric label="Bookmaker odds" value={odds(row.bookmaker_odds)} />
                <Metric label="Fair odds" value={odds(row.fair_odds)} />
                <Metric label="Implied probability" value={pct(row.implied_probability)} />
                <Metric label="Probability edge" value={pp(row.edge)} tone={row.edge > 0 ? "good" : "bad"} />
                <Metric
                  label="Expected value"
                  value={signedPct(row.expected_value)}
                  tone={row.expected_value > 0 ? "good" : "bad"}
                />
                <Metric label="Historical hit rate" value={pct(row.historical_hit_rate)} />
                <Metric
                  label="Historical ROI"
                  value={signedPct(row.historical_roi)}
                  tone={(row.historical_roi ?? 0) > 0 ? "good" : "bad"}
                />
                <Metric label="Historical sample" value={row.historical_sample.toString()} />
                <Metric label="Model reliability" value={pct(row.reliability, 0)} />
                <Metric label="Data quality" value={pct(row.data_quality, 0)} />
              </div>

              <div className="small muted" style={{ marginTop: 12 }}>
                Status: <strong>{row.status}</strong>
                {row.result ? (
                  <>
                    {" "}· Settled: <strong>{row.result}</strong>
                  </>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
