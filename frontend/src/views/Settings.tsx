import { FormEvent, useState } from "react";
import { api } from "../api";
import { ErrorBanner, Loading, useApi } from "../components/ui";
import type { SettingsResponse } from "../types";

export default function Settings() {
  const { data, error, loading, reload } = useApi<SettingsResponse>("/settings");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!data) return;
    setSaving(true);
    setNotice(null);
    const form = new FormData(event.currentTarget);
    const values: Record<string, number> = {};
    for (const [key, raw] of form.entries()) {
      const original = data.values[key];
      const text = String(raw);
      values[key] = Number.isInteger(original) ? Number.parseInt(text, 10) : Number.parseFloat(text);
    }
    try {
      await api.put("/settings", { values });
      setNotice("Settings applied for this process and persisted for the next start.");
      reload();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const runDemoAction = async (label: string, path: string) => {
    setBusy(label);
    setNotice(null);
    try {
      const result = await api.post<Record<string, unknown>>(path, {});
      setNotice(`${label}: ${JSON.stringify(result).slice(0, 320)}`);
    } catch (err) {
      setNotice(`${label} failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(null);
    }
  };

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;

  const env = data.environment;

  return (
    <>
      {notice && <div className="banner info"><span className="small">{notice}</span></div>}

      <div className="grid cols-2">
        <form className="card" onSubmit={save}>
          <h2>Selection &amp; staking thresholds</h2>
          <p className="small muted" style={{ marginTop: 0 }}>
            Initial configurable thresholds, subject to validation. Raising them makes the app quieter, not luckier.
          </p>
          {Object.entries(data.values).map(([key, value]) => (
            <div className="form-row" key={key}>
              <label htmlFor={key}>{key}</label>
              <input id={key} name={key} type="number" step="any" defaultValue={value} />
            </div>
          ))}
          <div className="buttons" style={{ marginTop: 14 }}>
            <button className="btn primary" type="submit" disabled={saving}>
              {saving ? "Saving…" : "Save thresholds"}
            </button>
          </div>
        </form>

        <div>
          <div className="card" style={{ marginBottom: 16 }}>
            <h2>Environment</h2>
            <table className="data">
              <tbody>
                <tr><td className="muted">API-Football key</td><td className="right">{env.api_configured ? <span className="good">configured</span> : <span className="bad">missing</span>}</td></tr>
                <tr><td className="muted">API host</td><td className="right mono small">{String(env.api_host)}</td></tr>
                <tr><td className="muted">Demo mode</td><td className="right">{env.demo_mode ? "on" : "off"}</td></tr>
                <tr><td className="muted">Scheduler</td><td className="right">{env.scheduler ? "running" : "off"}</td></tr>
                <tr><td className="muted">Timezone</td><td className="right">{String(env.timezone)}</td></tr>
                <tr><td className="muted">Database driver</td><td className="right mono small">{String(env.database)}</td></tr>
                <tr><td className="muted">Accumulator bands</td><td className="right mono small">{String(env.acca_bands)}</td></tr>
                <tr><td className="muted">Environment</td><td className="right">{String(env.app_env)}</td></tr>
              </tbody>
            </table>
          </div>

          <div className="card">
            <h2>Data tools</h2>
            <p className="small muted" style={{ marginTop: 0 }}>
              Demo seeding only runs on an empty database. Simulating results settles today&apos;s scheduled demo
              fixtures so ticket tracking can be exercised.
            </p>
            <div className="buttons">
              <button className="btn" disabled={!!busy} onClick={() => runDemoAction("Seed demo universe", "/demo/seed")}>
                {busy === "Seed demo universe" ? "Seeding…" : "Seed demo universe"}
              </button>
              <button className="btn" disabled={!!busy} onClick={() => runDemoAction("Simulate results", "/demo/simulate")}>
                {busy === "Simulate results" ? "Simulating…" : "Simulate results & settle"}
              </button>
              <button className="btn" disabled={!!busy || !env.api_configured} onClick={() => runDemoAction("Sync API data", "/data/sync")}>
                Sync API data
              </button>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
