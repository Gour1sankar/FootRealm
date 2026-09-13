import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Match } from "../../types/api";

interface Props {
  selectedMatchId: string | null;
  onSelect: (matchId: string) => void;
}

export function MatchListPage({ selectedMatchId, onSelect }: Props) {
  const [live, setLive] = useState<Match[]>([]);
  const [history, setHistory] = useState<Match[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [liveMatches, historyMatches] = await Promise.all([api.liveMatches(), api.matchHistory(7)]);
      setLive(liveMatches);
      setHistory(historyMatches);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load matches");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <aside className="match-list">
      <div className="match-list-header">
        <h2>Matches</h2>
        <button type="button" onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {error && <p className="error">{error}</p>}

      <h3>Live</h3>
      {live.length === 0 && <p className="muted">No live matches right now.</p>}
      <ul>
        {live.map((m) => (
          <li key={m.id}>
            <button
              type="button"
              className={m.id === selectedMatchId ? "active" : ""}
              onClick={() => onSelect(m.id)}
            >
              {m.home_team} {m.home_score}–{m.away_score} {m.away_team}
              <span className="muted"> · {m.current_minute}'</span>
            </button>
          </li>
        ))}
      </ul>

      <h3>Recent (7 days)</h3>
      {history.length === 0 && <p className="muted">No finished matches yet.</p>}
      <ul>
        {history.map((m) => (
          <li key={m.id}>
            <button
              type="button"
              className={m.id === selectedMatchId ? "active" : ""}
              onClick={() => onSelect(m.id)}
            >
              {m.home_team} {m.home_score}–{m.away_score} {m.away_team}
              <span className="muted"> · full-time</span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
