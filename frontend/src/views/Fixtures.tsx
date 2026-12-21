import { Empty, ErrorBanner, Loading, useApi } from "../components/ui";
import { kickoff } from "../api";
import type { Fixture } from "../types";

export default function Fixtures({ day }: { day: string }) {
  const { data, error, loading } = useApi<Fixture[]>(day ? `/fixtures?day=${day}` : null);

  if (error) return <ErrorBanner message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.length === 0) {
    return (
      <Empty title="No fixtures for this day">
        Sync the day from API-Football, or seed the demo universe from Settings.
      </Empty>
    );
  }

  return (
    <div className="card">
      <h2>Daily fixtures</h2>
      <table className="data">
        <thead>
          <tr>
            <th>Kickoff (CAT)</th>
            <th>League</th>
            <th>Match</th>
            <th className="right">Score</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {data.map((fixture) => (
            <tr key={fixture.id}>
              <td className="nowrap muted">{kickoff(fixture.kickoff)}</td>
              <td className="muted">{fixture.league}</td>
              <td>
                <strong>{fixture.home}</strong> <span className="muted">vs</span> <strong>{fixture.away}</strong>
              </td>
              <td className="right mono">
                {fixture.home_goals === null ? "—" : `${fixture.home_goals} - ${fixture.away_goals}`}
              </td>
              <td>
                <span className={`badge ${fixture.status === "FINISHED" ? "status-WON" : fixture.status === "LIVE" ? "status-PENDING" : "tier-UNQUALIFIED"}`}>
                  {fixture.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
