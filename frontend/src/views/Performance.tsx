import { money, odds, pct, signedPct } from "../api";
import { Empty, ErrorBanner, Loading, Stat, useApi } from "../components/ui";
import type { Performance, PerformanceResponse } from "../types";

function EquityChart({ points }: { points: { date: string | null; cumulative_profit: number }[] }) {
  if (!points || points.length < 2) {
    return <Empty title="No equity curve yet">Settled tickets will draw the cumulative profit curve here.</Empty>;
  }
  const values = points.map((point) => point.cumulative_profit);
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const range = max - min || 1;
  const width = 620;
  const height = 160;
  const pad = 10;
  const coords = points.map((point, index) => {
    const x = pad + (index / (points.length - 1)) * (width - pad * 2);
    const y = height - pad - ((point.cumulative_profit - min) / range) * (height - pad * 2);
    return [x, y] as const;
  });
  const path = coords.map(([x, y], index) => `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const zeroY = height - pad - ((0 - min) / range) * (height - pad * 2);
  const last = values[values.length - 1];

  return (
    <svg className="sparkline" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none">
      <line x1={pad} x2={width - pad} y1={zeroY} y2={zeroY} stroke="#21304a" strokeDasharray="4 4" />
      <path d={`${path} L${coords[coords.length - 1][0]},${zeroY} L${coords[0][0]},${zeroY} Z`} fill={last >= 0 ? "rgba(61,220,151,0.12)" : "rgba(255,107,107,0.12)"} />
      <path d={path} fill="none" stroke={last >= 0 ? "#3ddc97" : "#ff6b6b"} strokeWidth="2.2" />
    </svg>
  );
}

function PerformanceTable({ rows }: { rows: Record<string, Performance> }) {
  const entries = Object.entries(rows);
  if (entries.length === 0) return <Empty title="Nothing settled yet" />;
  return (
    <table className="data">
      <thead>
        <tr>
          <th>Group</th>
          <th className="right">Bets</th>
          <th className="right">W / L / P</th>
          <th className="right">Hit rate</th>
          <th className="right">Staked</th>
          <th className="right">Profit</th>
          <th className="right">ROI</th>
          <th className="right">Drawdown</th>
          <th className="right">Avg odds</th>
        </tr>
      </thead>
      <tbody>
        {entries.map(([name, row]) => (
          <tr key={name}>
            <td><strong>{name}</strong></td>
            <td className="right mono">{row.total}</td>
            <td className="right mono">{row.won} / {row.lost} / {row.pending}</td>
            <td className="right mono">{pct(row.hit_rate)}</td>
            <td className="right mono">{row.staked.toFixed(2)}u</td>
            <td className={`right mono ${row.net_profit >= 0 ? "good" : "bad"}`}>{money(row.net_profit)}</td>
            <td className={`right mono ${(row.roi ?? 0) >= 0 ? "good" : "bad"}`}>{signedPct(row.roi)}</td>
            <td className="right mono bad">{row.max_drawdown.toFixed(2)}u</td>
            <td className="right mono">{odds(row.avg_odds)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function PerformanceView() {
  const { data, error, loading } = useApi<PerformanceResponse>("/performance");

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;

  const tickets = data.tickets;
  const selections = data.selections;
  const markets = Object.entries(selections.by_market ?? {})
    .filter(([, row]) => row.total > 0)
    .sort((a, b) => b[1].total - a[1].total)
    .slice(0, 12);

  return (
    <>
      <div className="grid cols-4" style={{ marginBottom: 16 }}>
        <Stat label="Ticket ROI" value={signedPct(tickets.roi)} tone={(tickets.roi ?? 0) >= 0 ? "good" : "bad"} hint={`${tickets.won}W / ${tickets.lost}L`} />
        <Stat label="Net profit" value={money(tickets.net_profit)} tone={tickets.net_profit >= 0 ? "good" : "bad"} hint={`${tickets.staked.toFixed(2)}u staked`} />
        <Stat label="Ticket hit rate" value={pct(tickets.hit_rate)} hint={`${tickets.total} tickets generated`} />
        <Stat label="Max drawdown" value={`${tickets.max_drawdown.toFixed(2)}u`} tone="bad" hint="Peak-to-trough of settled profit" />
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <h2>Cumulative paper profit</h2>
        <EquityChart points={data.equity} />
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <h2>Accumulator performance by band</h2>
        <PerformanceTable rows={tickets.bands ?? {}} />
      </div>

      <div className="grid cols-2">
        <div className="card">
          <h2>Selection performance by market</h2>
          {markets.length === 0 ? (
            <Empty title="No settled selections yet" />
          ) : (
            <table className="data">
              <thead>
                <tr>
                  <th>Market</th>
                  <th className="right">n</th>
                  <th className="right">Hit rate</th>
                  <th className="right">ROI</th>
                  <th className="right">Profit</th>
                </tr>
              </thead>
              <tbody>
                {markets.map(([market, row]) => (
                  <tr key={market}>
                    <td>{market}</td>
                    <td className="right mono">{row.total}</td>
                    <td className="right mono">{pct(row.hit_rate)}</td>
                    <td className={`right mono ${(row.roi ?? 0) >= 0 ? "good" : "bad"}`}>{signedPct(row.roi)}</td>
                    <td className={`right mono ${row.net_profit >= 0 ? "good" : "bad"}`}>{money(row.net_profit)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card">
          <h2>Selection portfolio</h2>
          <table className="data">
            <tbody>
              <tr><td className="muted">Settled selections</td><td className="right mono">{selections.won + selections.lost}</td></tr>
              <tr><td className="muted">Still pending</td><td className="right mono">{selections.pending}</td></tr>
              <tr><td className="muted">Hit rate</td><td className="right mono">{pct(selections.hit_rate)}</td></tr>
              <tr><td className="muted">Flat-stake ROI</td><td className={`right mono ${(selections.roi ?? 0) >= 0 ? "good" : "bad"}`}>{signedPct(selections.roi)}</td></tr>
              <tr><td className="muted">Net profit</td><td className={`right mono ${selections.net_profit >= 0 ? "good" : "bad"}`}>{money(selections.net_profit)}</td></tr>
              <tr><td className="muted">Max drawdown</td><td className="right mono bad">{selections.max_drawdown.toFixed(2)}u</td></tr>
            </tbody>
          </table>
          <p className="small muted">Every settled selection counts, including losers. Nothing is hidden from these totals.</p>
        </div>
      </div>
    </>
  );
}
