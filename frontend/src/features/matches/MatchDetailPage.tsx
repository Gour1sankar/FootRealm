import { useEffect, useState } from "react";
import { connectMatchSocket } from "../../api/ws";
import type { Match, WinProb } from "../../types/api";

interface Props {
  matchId: string;
}

export function MatchDetailPage({ matchId }: Props) {
  const [match, setMatch] = useState<Match | null>(null);
  const [winProb, setWinProb] = useState<WinProb | null>(null);

  useEffect(() => {
    setMatch(null);
    setWinProb(null);

    const close = connectMatchSocket(matchId, (msg) => {
      if (msg.type === "match_state") {
        setMatch(msg.data);
      } else {
        setWinProb(msg.data);
      }
    });

    return close;
  }, [matchId]);

  if (!match) {
    return <p className="muted">Waiting for match data…</p>;
  }

  return (
    <section className="match-detail">
      <h2>
        {match.home_team} vs {match.away_team}
      </h2>
      <p className="competition">{match.competition}</p>

      <div className="score">
        <span>{match.home_score}</span>
        <span className="dash">—</span>
        <span>{match.away_score}</span>
      </div>
      <p className="status">
        {match.status} · minute {match.current_minute}
      </p>

      {winProb ? (
        <div className="winprob">
          <h3>Win Probability</h3>
          <div className="winprob-bar">
            <div className="segment home" style={{ width: `${winProb.home_prob * 100}%` }} />
            <div className="segment draw" style={{ width: `${winProb.draw_prob * 100}%` }} />
            <div className="segment away" style={{ width: `${winProb.away_prob * 100}%` }} />
          </div>
          <p className="winprob-legend">
            <span className="home">Home {Math.round(winProb.home_prob * 100)}%</span>
            <span className="draw">Draw {Math.round(winProb.draw_prob * 100)}%</span>
            <span className="away">Away {Math.round(winProb.away_prob * 100)}%</span>
          </p>
        </div>
      ) : (
        <p className="muted">No win-probability prediction yet.</p>
      )}
    </section>
  );
}
