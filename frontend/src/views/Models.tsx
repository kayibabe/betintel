import { useState } from "react";
import { api, pct, signedPct } from "../api";
import { Empty, ErrorBanner, Loading, useApi } from "../components/ui";
import type { CalibrationReport, ModelRow } from "../types";

interface BacktestMarket {
  brier: number;
  log_loss: number;
  ece: number;
  sample: number;
  roi: number | null;
  hit_rate: number | null;
}

interface BacktestResult {
  windows: number;
  evaluated: number;
  variant: string;
  period: { start: string; end: string };
  odds_available: boolean;
  markets: Record<string, BacktestMarket>;
  note: string;
}

export default function Models() {
  const models = useApi<{ models: ModelRow[]; note: string }>("/models");
  const calibration = useApi<CalibrationReport>("/calibration");
  const [backtest, setBacktest] = useState<BacktestResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runBacktest = async (variant: "dixon_coles" | "poisson") => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.post<BacktestResult>("/backtest", { variant, window_days: 14 });
      setBacktest(result);
      models.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (models.error) return <ErrorBanner message={models.error} />;
  if (models.loading && !models.data) return <Loading />;

  const cal = calibration.data;
  const markets = backtest ? Object.entries(backtest.markets).sort((a, b) => b[1].sample - a[1].sample).slice(0, 12) : [];

  return (
    <>
      <div className="card" style={{ marginBottom: 16 }}>
        <h2>Model championship</h2>
        <p className="small muted" style={{ marginTop: 0 }}>
          A model only earns weight after demonstrable out-of-sample value. Rankings stay empty until backtesting has
          actually run.
        </p>
        <table className="data">
          <thead>
            <tr>
              <th>Model</th>
              <th>Status</th>
              <th className="right">Brier</th>
              <th className="right">Log loss</th>
              <th className="right">ECE</th>
              <th className="right">Hit rate</th>
              <th className="right">ROI</th>
              <th className="right">Sample</th>
            </tr>
          </thead>
          <tbody>
            {(models.data?.models ?? []).map((row) => (
              <tr key={row.model}>
                <td><strong>{row.model}</strong></td>
                <td className="muted">{row.status}</td>
                <td className="right mono">{row.brier === null ? "—" : row.brier.toFixed(4)}</td>
                <td className="right mono">{row.log_loss === null ? "—" : row.log_loss.toFixed(4)}</td>
                <td className="right mono">{row.ece === null || row.ece === undefined ? "—" : row.ece.toFixed(4)}</td>
                <td className="right mono">{pct(row.hit_rate ?? null)}</td>
                <td className={`right mono ${(row.roi ?? 0) >= 0 ? "good" : "bad"}`}>{signedPct(row.roi)}</td>
                <td className="right mono">{row.sample}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="buttons" style={{ marginTop: 14 }}>
          <button className="btn primary" disabled={busy} onClick={() => runBacktest("dixon_coles")}>
            {busy ? "Running…" : "Run walk-forward (Dixon-Coles)"}
          </button>
          <button className="btn" disabled={busy} onClick={() => runBacktest("poisson")}>
            Run walk-forward (Poisson baseline)
          </button>
          <span className="small muted" style={{ alignSelf: "center" }}>
            No look-ahead: each window is trained only on earlier matches.
          </span>
        </div>
        {error && <div style={{ marginTop: 12 }}><ErrorBanner message={error} /></div>}
        {backtest && (
          <div style={{ marginTop: 14 }}>
            <div className="small muted">
              {backtest.variant} · {backtest.windows} windows · {backtest.evaluated} evaluations ·{" "}
              {backtest.period.start} → {backtest.period.end} · odds {backtest.odds_available ? "available" : "not available"}
            </div>
            <table className="data" style={{ marginTop: 10 }}>
              <thead>
                <tr>
                  <th>Market</th>
                  <th className="right">n</th>
                  <th className="right">Brier</th>
                  <th className="right">Log loss</th>
                  <th className="right">ECE</th>
                  <th className="right">Hit rate</th>
                  <th className="right">ROI</th>
                </tr>
              </thead>
              <tbody>
                {markets.map(([market, row]) => (
                  <tr key={market}>
                    <td>{market}</td>
                    <td className="right mono">{row.sample}</td>
                    <td className="right mono">{row.brier.toFixed(4)}</td>
                    <td className="right mono">{row.log_loss.toFixed(4)}</td>
                    <td className="right mono">{row.ece.toFixed(4)}</td>
                    <td className="right mono">{pct(row.hit_rate)}</td>
                    <td className={`right mono ${(row.roi ?? 0) >= 0 ? "good" : "bad"}`}>{signedPct(row.roi)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="small muted">{backtest.note}</p>
          </div>
        )}
      </div>

      <div className="card">
        <h2>Probability calibration</h2>
        {calibration.error && <ErrorBanner message={calibration.error} />}
        {!cal && !calibration.error && <Loading />}
        {cal && (
          <>
            <div className="grid cols-2" style={{ marginBottom: 12 }}>
              <div className="card" style={{ boxShadow: "none" }}>
                <h3>Raw model</h3>
                <div className="mono">Brier {cal.raw.brier.toFixed(4)}</div>
                <div className="mono">Log loss {cal.raw.log_loss.toFixed(4)}</div>
                <div className="mono">ECE {cal.raw.ece.toFixed(4)}</div>
                <div className="muted small">n = {cal.raw.sample}</div>
              </div>
              <div className="card" style={{ boxShadow: "none" }}>
                <h3>Calibrated</h3>
                <div className="mono">Brier {cal.calibrated.brier.toFixed(4)}</div>
                <div className="mono">Log loss {cal.calibrated.log_loss.toFixed(4)}</div>
                <div className="mono">ECE {cal.calibrated.ece.toFixed(4)}</div>
                <div className="muted small">n = {cal.calibrated.sample}</div>
              </div>
            </div>
            {cal.curve.length === 0 ? (
              <Empty title="No settled predictions yet" />
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th>Probability bin</th>
                    <th className="right">Predicted</th>
                    <th className="right">Observed</th>
                    <th className="right">Count</th>
                  </tr>
                </thead>
                <tbody>
                  {cal.curve.map((row) => (
                    <tr key={row.bin}>
                      <td>{row.bin}</td>
                      <td className="right mono">{pct(row.predicted)}</td>
                      <td className="right mono">{pct(row.observed)}</td>
                      <td className="right mono">{row.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </div>
    </>
  );
}
