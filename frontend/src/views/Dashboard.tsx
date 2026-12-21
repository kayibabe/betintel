import { useState } from "react";
import { api, money, odds, pct, signedPct } from "../api";
import { BandBadge, Empty, ErrorBanner, Loading, Stat, useApi } from "../components/ui";
import type { PerformanceResponse, Summary } from "../types";

export default function Dashboard({ day, demoMode }: { day: string; demoMode: boolean }) {
  const summary = useApi<Summary>(day ? `/summary?day=${day}` : "/summary");
  const performance = useApi<PerformanceResponse>("/performance");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const run = async (label: string, path: string) => {
    setBusy(label);
    setNotice(null);
    try {
      const result = await api.post<Record<string, unknown>>(path, day ? { day } : {});
      setNotice(`${label} finished: ${JSON.stringify(result).slice(0, 260)}`);
      summary.reload();
      performance.reload();
    } catch (error) {
      setNotice(`${label} failed: ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setBusy(null);
    }
  };

  const s = summary.data;
  const p = performance.data;

  return (
    <>
      <div className="buttons" style={{ marginBottom: 16 }}>
        <button className="btn primary" disabled={!!busy} onClick={() => run("Daily pipeline", "/pipeline/run")}>
          {busy === "Daily pipeline" ? "Running…" : "Run daily pipeline"}
        </button>
        <button className="btn" disabled={!!busy} onClick={() => run("Accumulator generation", "/accumulators/generate")}>
          Generate accumulators
        </button>
      </div>

      {notice && (
        <div className="banner info">
          <span className="small">{notice}</span>
        </div>
      )}
      {summary.error && <ErrorBanner message={summary.error} />}
      {summary.loading && !s && <Loading />}

      {s && (
        <>
          <div className="grid cols-4" style={{ marginBottom: 16 }}>
            <Stat
              label="Overall ROI (tickets)"
              value={signedPct(p?.tickets.roi)}
              tone={(p?.tickets.roi ?? 0) > 0 ? "good" : (p?.tickets.roi ?? 0) < 0 ? "bad" : undefined}
              hint={`${p?.tickets.won ?? 0}W / ${p?.tickets.lost ?? 0}L from ${p?.tickets.total ?? 0} tickets`}
            />
            <Stat
              label="Selection hit rate"
              value={pct(p?.selections.hit_rate)}
              hint={`${p?.selections.won ?? 0}W / ${p?.selections.lost ?? 0}L settled`}
            />
            <Stat
              label="Qualified today"
              value={s.qualified}
              tone={s.qualified > 0 ? "good" : "warn"}
              hint={`A ${s.tiers.A ?? 0} · B ${s.tiers.B ?? 0} · C ${s.tiers.C ?? 0}`}
            />
            <Stat
              label="Tickets today"
              value={s.tickets.length}
              hint={s.tickets.length ? s.tickets.map((t) => t.band).join(" · ") : "No tickets generated"}
            />
          </div>

          {s.no_bet && (
            <div className="banner no-bet">
              <div>
                <strong>NO BET TODAY</strong>
                <span className="small">
                  No selection cleared its validation gate. That is a valid, deliberate outcome — the system does not
                  force tickets.
                </span>
              </div>
            </div>
          )}

          <div className="grid cols-2">
            <div className="card">
              <h2>Today&apos;s accumulators</h2>
              {s.tickets.length === 0 ? (
                <Empty title="No tickets yet">Run the pipeline, then generate accumulators.</Empty>
              ) : (
                <table className="data">
                  <thead>
                    <tr>
                      <th>Band</th>
                      <th>Odds</th>
                      <th>Probability</th>
                      <th>EV</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {s.tickets.map((t) => (
                      <tr key={t.id}>
                        <td>
                          <BandBadge band={t.band} label={t.band_label.split(" - ")[0]} />
                        </td>
                        <td className="mono">{odds(t.combined_odds)}</td>
                        <td className="mono">{pct(t.probability)}</td>
                        <td className={`mono ${t.expected_value >= 0 ? "good" : "bad"}`}>
                          {signedPct(t.expected_value)}
                        </td>
                        <td>
                          <span className={`badge status-${t.status}`}>{t.status}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="card">
              <h2>Portfolio snapshot</h2>
              <table className="data">
                <tbody>
                  <tr>
                    <td className="muted">Net profit (tickets)</td>
                    <td className="right mono">{money(p?.tickets.net_profit)}</td>
                  </tr>
                  <tr>
                    <td className="muted">Staked</td>
                    <td className="right mono">{p?.tickets.staked.toFixed(2)}u</td>
                  </tr>
                  <tr>
                    <td className="muted">Max drawdown</td>
                    <td className="right mono bad">{p?.tickets.max_drawdown.toFixed(2)}u</td>
                  </tr>
                  <tr>
                    <td className="muted">Avg ticket odds</td>
                    <td className="right mono">{odds(p?.tickets.avg_odds)}</td>
                  </tr>
                  <tr>
                    <td className="muted">Selections tracked</td>
                    <td className="right mono">{p?.selections.total ?? 0}</td>
                  </tr>
                  <tr>
                    <td className="muted">Selection ROI</td>
                    <td className={`right mono ${(p?.selections.roi ?? 0) >= 0 ? "good" : "bad"}`}>
                      {signedPct(p?.selections.roi)}
                    </td>
                  </tr>
                </tbody>
              </table>
              <p className="small muted" style={{ marginBottom: 0 }}>
                EV is an estimate, not a guarantee. Figures include all losing tickets.
              </p>
            </div>
          </div>

          <div className={`banner ${demoMode ? "info" : "info"}`} style={{ marginTop: 16 }}>
            <div>
              <strong>{demoMode ? "Demo mode" : "Live data mode"}</strong>
              <span className="small">
                {demoMode
                  ? "No API key configured. Seed demo data from Settings to explore every screen."
                  : "API-Football key detected. The pipeline will sync fixtures and odds for the selected day."}
              </span>
            </div>
          </div>
        </>
      )}
    </>
  );
}
