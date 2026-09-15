import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Avatar } from "../../components/Avatar";
import { competitionDisplayName } from "../../utils/competitions";
import type { Match } from "../../types/api";

interface Props {
  selectedMatchId: string | null;
  onSelect: (matchId: string) => void;
}

// Buckets matches under their competition name, preserving the order each
// competition first appears in — no backend grouping endpoint exists, so
// this is done client-side against the flat Match[] the API already returns.
function groupByCompetition(matches: Match[]): { competition: string; matches: Match[] }[] {
  const order: string[] = [];
  const byCompetition = new Map<string, Match[]>();
  for (const m of matches) {
    if (!byCompetition.has(m.competition)) {
      byCompetition.set(m.competition, []);
      order.push(m.competition);
    }
    byCompetition.get(m.competition)!.push(m);
  }
  return order.map((competition) => ({ competition, matches: byCompetition.get(competition)! }));
}

function FixtureRow({ match, active, onClick, live }: { match: Match; active: boolean; onClick: () => void; live: boolean }) {
  return (
    <button type="button" className={active ? "fixture-row active" : "fixture-row"} onClick={onClick}>
      <div className="fixture-card">
        <div className="fixture-side home">
          <Avatar name={match.home_team} ring="gold" size="sm" />
          <span className="fixture-team">{match.home_team}</span>
        </div>
        <div className="fixture-score">
          {match.home_score}&ndash;{match.away_score}
        </div>
        <div className="fixture-side away">
          <span className="fixture-team">{match.away_team}</span>
          <Avatar name={match.away_team} ring="gold" size="sm" />
        </div>
      </div>
      <div className="fixture-meta">
        {live ? (
          <div className="live">
            <span className="dot" />
            {match.current_minute}&apos;
          </div>
        ) : (
          <div className="ft">FT</div>
        )}
      </div>
    </button>
  );
}

function LeagueGroup({ competition, matches, selectedMatchId, onSelect, live }: {
  competition: string;
  matches: Match[];
  selectedMatchId: string | null;
  onSelect: (matchId: string) => void;
  live: boolean;
}) {
  return (
    <div className="league-group">
      <div className="league-header">{competitionDisplayName(competition)}</div>
      <ul>
        {matches.map((m) => (
          <li key={m.id}>
            <FixtureRow match={m} active={m.id === selectedMatchId} onClick={() => onSelect(m.id)} live={live} />
          </li>
        ))}
      </ul>
    </div>
  );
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
    <aside className="match-list panel">
      <div className="panel-title">
        <h2>Matches</h2>
        <button type="button" onClick={load} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {error && <p className="error">{error}</p>}

      <h3>Live</h3>
      {live.length === 0 && <p className="muted">No live matches right now.</p>}
      {groupByCompetition(live).map((group) => (
        <LeagueGroup
          key={group.competition}
          competition={group.competition}
          matches={group.matches}
          selectedMatchId={selectedMatchId}
          onSelect={onSelect}
          live
        />
      ))}

      <h3>Recent (7 days)</h3>
      {history.length === 0 && <p className="muted">No finished matches yet.</p>}
      {groupByCompetition(history).map((group) => (
        <LeagueGroup
          key={group.competition}
          competition={group.competition}
          matches={group.matches}
          selectedMatchId={selectedMatchId}
          onSelect={onSelect}
          live={false}
        />
      ))}
    </aside>
  );
}
