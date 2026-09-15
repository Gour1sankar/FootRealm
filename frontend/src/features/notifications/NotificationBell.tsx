import { useEffect, useRef, useState } from "react";
import { api, getAccessToken } from "../../api/client";
import { connectNotificationSocket } from "../../api/ws";
import type { Notification, NotificationPreferences } from "../../types/api";

const TYPE_LABEL: Record<string, (n: Notification) => string> = {
  "match.kickoff_reminder": (n) => `Kickoff soon: ${n.payload.home_team} vs ${n.payload.away_team}`,
  "match.kickoff": () => "Kickoff!",
  "match.goal": (n) => `GOAL! ${n.payload.scorer ?? ""} (${n.payload.home_score}-${n.payload.away_score})`,
  "match.halftime": (n) => `Half-time: ${n.payload.home_score}-${n.payload.away_score}`,
  "match.fulltime": (n) => `Full-time: ${n.payload.home_score}-${n.payload.away_score}`,
  "social.follow_created": () => "Someone followed you",
  "social.friend_request_accepted": () => "Your friend request was accepted",
  "club.member_joined": () => "Someone joined your club",
};

function describe(n: Notification): string {
  return TYPE_LABEL[n.type]?.(n) ?? n.type;
}

function BellIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none">
      <path
        d="M12 3a5 5 0 0 0-5 5v3.2c0 .5-.18.98-.5 1.36L5 14.5c-.6.7-.1 1.8.8 1.8h12.4c.9 0 1.4-1.1.8-1.8l-1.5-1.94a2.17 2.17 0 0 1-.5-1.36V8a5 5 0 0 0-5-5Z"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path d="M9.5 19a2.6 2.6 0 0 0 5 0" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

// CLAUDE.md §10: opened once at app shell mount, not per-page.
export function NotificationBell() {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [unseen, setUnseen] = useState(0);
  const [open, setOpen] = useState(false);
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);
  const openRef = useRef(open);
  openRef.current = open;

  useEffect(() => {
    const token = getAccessToken();
    if (!token) return;

    // Same StrictMode double-connect guard as ChatPage — the notification
    // *list* dedupes by id already, but the unseen-count bump does not, so
    // a stray frame from a superseded connection could inflate the badge.
    let cancelled = false;
    const close = connectNotificationSocket(token, (n) => {
      if (cancelled) return;
      setNotifications((prev) => (prev.some((existing) => existing.id === n.id) ? prev : [n, ...prev].slice(0, 50)));
      if (!openRef.current) setUnseen((count) => count + 1);
    });
    return () => {
      cancelled = true;
      close();
    };
  }, []);

  function toggleOpen() {
    setOpen((wasOpen) => {
      if (!wasOpen) setUnseen(0);
      return !wasOpen;
    });
  }

  async function markRead(n: Notification) {
    if (n.read_at || n.user_id === null) return; // broadcast notifications have no per-user read state
    try {
      const updated = await api.markNotificationRead(n.id);
      setNotifications((prev) => prev.map((existing) => (existing.id === updated.id ? updated : existing)));
    } catch {
      // best-effort — not worth surfacing an error for a read-receipt
    }
  }

  async function updatePref(key: keyof NotificationPreferences, value: boolean) {
    const updated = await api.updateNotificationPreferences({ [key]: value });
    setPrefs(updated);
  }

  return (
    <div className="notification-bell">
      <button type="button" onClick={toggleOpen} className="bell-button icon-btn">
        <BellIcon />
        {unseen > 0 && <span className="badge">{unseen > 9 ? "9+" : unseen}</span>}
      </button>
      {open && (
        <div className="notification-panel">
          <div className="panel-title" style={{ marginBottom: 6 }}>
            <h2>Notifications</h2>
          </div>
          <div className="notification-list">
            {notifications.length === 0 && <p className="muted">No notifications yet.</p>}
            {notifications.map((n) => (
              <button
                key={n.id}
                type="button"
                className={n.read_at ? "notification-row read" : "notification-row"}
                onClick={() => markRead(n)}
              >
                {describe(n)}
              </button>
            ))}
          </div>
          <div className="notification-prefs">
            {(["kickoff_alerts", "goal_alerts", "social_alerts"] as const).map((key) => (
              <label key={key} className="pref-toggle">
                <input
                  type="checkbox"
                  checked={prefs ? prefs[key] : true}
                  onChange={(e) => updatePref(key, e.target.checked)}
                />
                {key.replace("_", " ")}
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
