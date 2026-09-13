import { useState } from "react";
import { AuthProvider, useAuth } from "./features/auth/AuthContext";
import { AuthPage } from "./features/auth/AuthPage";
import { MatchDetailPage } from "./features/matches/MatchDetailPage";
import { MatchListPage } from "./features/matches/MatchListPage";

function Shell() {
  const { user, loading, logout } = useAuth();
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);

  if (loading) {
    return <p className="muted centered">Loading…</p>;
  }

  if (!user) {
    return <AuthPage />;
  }

  return (
    <div className="shell">
      <header>
        <h1>FootRealm</h1>
        <div className="user-bar">
          <span>{user.display_name}</span>
          <button type="button" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <main>
        <MatchListPage selectedMatchId={selectedMatchId} onSelect={setSelectedMatchId} />
        <div className="detail-pane">
          {selectedMatchId ? (
            <MatchDetailPage matchId={selectedMatchId} />
          ) : (
            <p className="muted">Select a match to see live updates.</p>
          )}
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
