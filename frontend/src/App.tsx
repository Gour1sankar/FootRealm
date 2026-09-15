import { useState } from "react";
import { AuthProvider, useAuth } from "./features/auth/AuthContext";
import { AuthPage } from "./features/auth/AuthPage";
import { MatchDetailPage } from "./features/matches/MatchDetailPage";
import { MatchListPage } from "./features/matches/MatchListPage";
import { SocialPage } from "./features/social/SocialPage";
import { ClubsPage } from "./features/clubs/ClubsPage";
import { ChatPage } from "./features/chat/ChatPage";
import { ChatbotPage, Exchange } from "./features/chatbot/ChatbotPage";
import { NotificationBell } from "./features/notifications/NotificationBell";
import { UserMenu } from "./features/auth/UserMenu";
import { Wordmark } from "./components/BrandMark";
import { api } from "./api/client";

type Tab = "matches" | "social" | "clubs" | "chat" | "chatbot";

const TABS: { id: Tab; label: string }[] = [
  { id: "matches", label: "Matches" },
  { id: "social", label: "Social" },
  { id: "clubs", label: "Clubs" },
  { id: "chat", label: "Chat" },
  { id: "chatbot", label: "Playmaker" },
];

function SearchIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none">
      <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="2" />
      <line x1="21" y1="21" x2="16.65" y2="16.65" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

function Shell() {
  const { user, loading } = useAuth();
  const [tab, setTab] = useState<Tab>("matches");
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);
  const [chatTargetRoomId, setChatTargetRoomId] = useState<string | null>(null);
  // Owned here, not inside ChatbotPage, so the conversation survives
  // switching away to another tab and back — see ChatbotPage's own comment.
  const [chatbotConversationId, setChatbotConversationId] = useState<string | null>(null);
  const [chatbotExchanges, setChatbotExchanges] = useState<Exchange[]>([]);

  if (loading) {
    return (
      <div className="auth-screen">
        <p className="muted">Loading…</p>
      </div>
    );
  }

  if (!user) {
    return <AuthPage />;
  }

  async function openClubChat(clubId: string, clubName: string) {
    const room = await api.createClubRoom(clubId, clubName);
    setChatTargetRoomId(room.id);
    setTab("chat");
  }

  return (
    <div className="shell">
      <header className="topnav">
        <Wordmark />
        <nav className="topnav-links">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={tab === t.id ? "topnav-link active" : "topnav-link"}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <div className="topnav-right">
          <button type="button" className="icon-btn" title="Find people" onClick={() => setTab("social")}>
            <SearchIcon />
          </button>
          <NotificationBell />
          <UserMenu onViewProfile={() => setTab("social")} />
        </div>
      </header>
      <main className="shell-body">
        {tab === "matches" && (
          <div className="matches-main">
            <MatchListPage selectedMatchId={selectedMatchId} onSelect={setSelectedMatchId} />
            <div>
              {selectedMatchId ? (
                <MatchDetailPage matchId={selectedMatchId} />
              ) : (
                <div className="panel">
                  <p className="muted">Select a match to see live updates.</p>
                </div>
              )}
            </div>
          </div>
        )}
        {tab === "social" && <SocialPage />}
        {tab === "clubs" && <ClubsPage onOpenClubChat={openClubChat} />}
        {tab === "chat" && (
          <ChatPage targetRoomId={chatTargetRoomId} onTargetConsumed={() => setChatTargetRoomId(null)} />
        )}
        {tab === "chatbot" && (
          <ChatbotPage
            conversationId={chatbotConversationId}
            setConversationId={setChatbotConversationId}
            exchanges={chatbotExchanges}
            setExchanges={setChatbotExchanges}
          />
        )}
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
