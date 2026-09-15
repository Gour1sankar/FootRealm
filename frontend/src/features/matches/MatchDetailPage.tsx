import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { connectMatchSocket } from "../../api/ws";
import { Avatar } from "../../components/Avatar";
import { competitionDisplayName } from "../../utils/competitions";
import type { Match, MatchEvent, WinProb } from "../../types/api";

interface Props {
  matchId: string;
}

function formatKickoff(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// Real event_type values, per the CLAUDE.md §4 event catalog — always
// "match.*", never the bare noun.
const EVENT_LABEL: Record<string, string> = {
  "match.scheduled": "Scheduled",
  "match.kickoff": "Kickoff",
  "match.score_update": "Score update",
  "match.goal": "Goal",
  "match.card": "Card",
  "match.substitution": "Substitution",
  "match.halftime": "Half-time",
  "match.fulltime": "Full-time",
};

function eventLabel(event: MatchEvent): string {
  return EVENT_LABEL[event.event_type] ?? event.event_type;
}

// payload is free-form JSONB on the backend (ingestion/providers/*) — the
// only fields it ever actually carries are team ("home"/"away"), scorer,
// player, card_type, player_out/player_in; pick out whichever apply and
// resolve "team" against the match's real team names rather than showing
// the bare "home"/"away" string.
function eventDetail(event: MatchEvent, match: Match): string | null {
  const payload = event.payload ?? {};
  const parts: string[] = [];
  const team = payload.team;
  if (team === "home" || team === "away") {
    parts.push(team === "home" ? match.home_team : match.away_team);
  }
  for (const key of ["scorer", "card_type", "player"]) {
    const value = payload[key];
    if (typeof value === "string") parts.push(value);
  }
  if (typeof payload.player_out === "string" && typeof payload.player_in === "string") {
    parts.push(`${payload.player_out} → ${payload.player_in}`);
  }
  return parts.length > 0 ? parts.join(" — ") : null;
}

// CLAUDE.md §7/§10 pattern: this page combines a REST fetch (so it's never
// blank on open) with the live WS subscription layering updates on top —
// match/winprob previously relied on the WS push alone, which meant an
// empty page until the first message happened to arrive.
export function MatchDetailPage({ matchId }: Props) {
  const [match, setMatch] = useState<Match | null>(null);
  const [winProb, setWinProb] = useState<WinProb | null>(null);
  const [events, setEvents] = useState<MatchEvent[]>([]);

  useEffect(() => {
    setMatch(null);
    setWinProb(null);
    setEvents([]);
    let cancelled = false;

    api
      .getMatch(matchId)
      .then((m) => !cancelled && setMatch(m))
      .catch(() => undefined);
    api
      .winProbCurrent(matchId)
      .then((w) => !cancelled && setWinProb(w))
      .catch(() => undefined);
    api
      .matchEvents(matchId)
      .then((e) => !cancelled && setEvents(e))
      .catch(() => undefined);

    const close = connectMatchSocket(matchId, (msg) => {
      if (msg.type === "match_state") {
        setMatch(msg.data);
        // Goals/cards/subs land as new match events too — re-fetch on every
        // state change so the timeline stays current without a dedicated
        // WS event type for it.
        api
          .matchEvents(matchId)
          .then((e) => !cancelled && setEvents(e))
          .catch(() => undefined);
      } else {
        setWinProb(msg.data);
      }
    });

    return () => {
      cancelled = true;
      close();
    };
  }, [matchId]);

  if (!match) {
    return (
      <div className="panel">
        <p className="muted">Loading match…</p>
      </div>
    );
  }

  const isLive = match.status !== "finished" && match.status !== "scheduled";
  // The match-events stream is at-least-once delivery (CLAUDE.md §4), so the
  // same goal/card/sub can land as more than one identical DB row — collapse
  // those here rather than showing visible duplicates.
  const seenEventKeys = new Set<string>();
  const sortedEvents = [...events]
    .sort((a, b) => a.minute - b.minute)
    .filter((ev) => {
      const key = `${ev.event_type}:${ev.minute}:${JSON.stringify(ev.payload)}`;
      if (seenEventKeys.has(key)) return false;
      seenEventKeys.add(key);
      return true;
    });

  return (
    <div className="match-detail">
      <section className="hero-card">
        <div className="hero-top">
          {isLive ? (
            <span className="hero-live-tag">
              <span className="dot" />
              LIVE &middot; {match.current_minute}&apos;
            </span>
          ) : (
            <span className="hero-live-tag" style={{ color: "var(--ink-faint)" }}>
              {match.status}
            </span>
          )}
          <span className="hero-competition">{competitionDisplayName(match.competition)}</span>
        </div>

        <div className="hero-matchup">
          <div className="hero-team">
            <Avatar name={match.home_team} ring="gold" size="lg" />
            <span className="hero-team-name">{match.home_team}</span>
          </div>
          <div className="hero-score score">
            <span>{match.home_score}</span>
            <span className="dash">&mdash;</span>
            <span>{match.away_score}</span>
          </div>
          <div className="hero-team">
            <Avatar name={match.away_team} ring="gold" size="lg" />
            <span className="hero-team-name">{match.away_team}</span>
          </div>
        </div>

        {winProb ? (
          <div className="prob">
            <div className="prob-labels">
              <span style={{ color: "var(--green)" }}>{match.home_team} {Math.round(winProb.home_prob * 100)}%</span>
              <span className="muted">Draw {Math.round(winProb.draw_prob * 100)}%</span>
              <span style={{ color: "var(--gold)" }}>{match.away_team} {Math.round(winProb.away_prob * 100)}%</span>
            </div>
            <div className="prob-track">
              <div className="home" style={{ width: `${winProb.home_prob * 100}%` }} />
              <div className="draw" style={{ width: `${winProb.draw_prob * 100}%` }} />
              <div className="away" style={{ width: `${winProb.away_prob * 100}%` }} />
            </div>
            <div className="prob-caption">win probability &middot; updated live</div>
          </div>
        ) : (
          <p className="muted" style={{ textAlign: "center" }}>
            No win-probability prediction yet.
          </p>
        )}
      </section>

      <div className="panel match-facts">
        <div className="panel-title">
          <h2>Match facts</h2>
        </div>
        <div className="match-facts-row">
          <span className="muted">Competition</span>
          <span>{competitionDisplayName(match.competition)}</span>
        </div>
        <div className="match-facts-row">
          <span className="muted">Kickoff</span>
          <span>{formatKickoff(match.kickoff_time)}</span>
        </div>
        <div className="match-facts-row">
          <span className="muted">Status</span>
          <span className="status-value">{match.status}</span>
        </div>
      </div>

      <div className="panel match-events-panel">
        <div className="panel-title">
          <h2>Match events</h2>
        </div>
        {sortedEvents.length === 0 ? (
          <p className="muted">No events yet.</p>
        ) : (
          <ul className="match-events">
            {sortedEvents.map((ev) => (
              <li key={ev.id} className={`match-event-row event-${ev.event_type.replace(".", "-")}`}>
                <span className="match-event-minute">{ev.minute}&apos;</span>
                <span className="match-event-label">{eventLabel(ev)}</span>
                {eventDetail(ev, match) && <span className="match-event-detail">{eventDetail(ev, match)}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
