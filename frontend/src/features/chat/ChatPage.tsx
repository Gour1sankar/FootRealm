import { FormEvent, useEffect, useRef, useState } from "react";
import { api, resolveAvatarUrl } from "../../api/client";
import { connectChatSocket, ChatSocketHandle } from "../../api/ws";
import { useUserDirectory } from "../../api/userDirectory";
import { getAccessToken } from "../../api/client";
import { Avatar } from "../../components/Avatar";
import { relativeTime } from "../../utils/time";
import { useAuth } from "../auth/AuthContext";
import type { ChatMessage, PresenceEntry, Room, RoomType, UserSearchResult } from "../../types/api";

interface Props {
  targetRoomId: string | null;
  onTargetConsumed: () => void;
}

interface RoomDisplay {
  name: string;
  avatarUrl: string | null;
  ring: "green" | "gold";
}

type ChatTab = "dm" | "club" | "match";

const TAB_LABELS: Record<ChatTab, string> = { dm: "DMs", club: "Clubs", match: "Matches" };

function tabForRoomType(type: RoomType): ChatTab {
  if (type === "club") return "club";
  if (type === "match") return "match";
  return "dm";
}

// A DM room's ref_id is "userA:userB", sorted — see routers/chat.py's
// create_room. Picking whichever id isn't the current user's is enough to
// resolve who's actually on the other end, with no backend change needed.
function otherDmUserId(room: Room, currentUserId: string): string | null {
  if (room.type !== "dm" || !room.ref_id) return null;
  const [a, b] = room.ref_id.split(":");
  if (a === currentUserId) return b ?? null;
  if (b === currentUserId) return a ?? null;
  return null;
}

function roomDisplay(
  room: Room,
  currentUserId: string | undefined,
  dmDirectory: Record<string, { name: string; avatarUrl: string | null }>,
): RoomDisplay {
  if (room.type === "dm") {
    const otherId = currentUserId ? otherDmUserId(room, currentUserId) : null;
    const entry = otherId ? dmDirectory[otherId] : undefined;
    return { name: entry?.name ?? room.name ?? "Direct message", avatarUrl: entry?.avatarUrl ?? null, ring: "green" };
  }
  if (room.type === "club") {
    return { name: room.name ?? `Club ${room.ref_id}`, avatarUrl: null, ring: "gold" };
  }
  return { name: room.name ?? `Match ${room.ref_id}`, avatarUrl: null, ring: "gold" };
}

function presenceLabel(entry: PresenceEntry | undefined): string | null {
  if (!entry) return null;
  if (entry.online) return "Online";
  if (entry.last_seen) return `Last seen ${relativeTime(entry.last_seen)}`;
  return null;
}

// DESIGN_SYSTEM.md §4: "A DM presence dot is a small --green circle with a
// --surface ring border." Composed here rather than added to the shared
// Avatar component since presence is chat-specific, not a generic trait.
function PresenceAvatar({
  name,
  ring,
  size,
  src,
  online,
}: {
  name: string;
  ring: "green" | "gold";
  size?: "sm" | "md" | "lg";
  src?: string | null;
  online?: boolean;
}) {
  return (
    <span className="avatar-presence">
      <Avatar name={name} ring={ring} size={size} src={src} />
      {online && <span className="presence-dot" />}
    </span>
  );
}

function RoomRow({
  room,
  active,
  onClick,
  display,
  online,
}: {
  room: Room;
  active: boolean;
  onClick: () => void;
  display: RoomDisplay;
  online?: boolean;
}) {
  return (
    <button type="button" className={active ? "room-row active" : "room-row"} onClick={onClick}>
      <div className="room-row-top">
        <PresenceAvatar name={display.name} ring={display.ring} size="sm" src={resolveAvatarUrl(display.avatarUrl)} online={online} />
        <span className={room.unread_count > 0 ? "room-row-name unread" : "room-row-name"}>{display.name}</span>
        {room.unread_count > 0 && <span className="room-unread-badge">{room.unread_count}</span>}
        {room.last_message_at && <span className="room-row-time">{relativeTime(room.last_message_at)}</span>}
      </div>
      <div className="room-row-preview">{room.last_message_preview ?? "No messages yet"}</div>
    </button>
  );
}

export function ChatPage({ targetRoomId, onTargetConsumed }: Props) {
  const { user } = useAuth();
  const [rooms, setRooms] = useState<Room[]>([]);
  const [activeTab, setActiveTab] = useState<ChatTab>("dm");
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [dmQuery, setDmQuery] = useState("");
  const [dmResults, setDmResults] = useState<UserSearchResult[]>([]);
  const [presence, setPresence] = useState<Record<string, PresenceEntry>>({});
  const socketRef = useRef<ChatSocketHandle | null>(null);
  const threadEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  async function loadRooms() {
    const list = await api.listRooms();
    setRooms(list);
    return list;
  }

  useEffect(() => {
    loadRooms();
  }, []);

  useEffect(() => {
    if (!targetRoomId) return;
    loadRooms().then((list) => {
      const target = list.find((r) => r.id === targetRoomId);
      if (target) {
        setSelectedRoomId(target.id);
        setActiveTab(tabForRoomType(target.type));
      }
      onTargetConsumed();
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targetRoomId]);

  // Mark the room read the moment it's opened, and zero its badge locally
  // right away rather than waiting on a refetch of the whole list.
  useEffect(() => {
    if (!selectedRoomId) return;
    api.markRoomRead(selectedRoomId).catch(() => undefined);
    setRooms((prev) => prev.map((r) => (r.id === selectedRoomId ? { ...r, unread_count: 0 } : r)));
  }, [selectedRoomId]);

  useEffect(() => {
    socketRef.current?.close();
    socketRef.current = null;
    setMessages([]);

    if (!selectedRoomId) return;
    const token = getAccessToken();
    if (!token) return;

    // React 18 StrictMode double-invokes this effect in dev (mount ->
    // cleanup -> mount again). Closing a WebSocket that's still mid-handshake
    // doesn't guarantee the server tears it down before the *second*
    // invocation's socket also connects, so there's a brief window where a
    // stray frame from the superseded first connection can still arrive.
    // `cancelled` scopes message handling to this effect instance only, so
    // a stray post-cleanup frame from the old socket is dropped instead of
    // appearing as a duplicate message.
    let cancelled = false;
    const handle = connectChatSocket(selectedRoomId, token, (msg) => {
      if (cancelled) return;
      setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
    });
    socketRef.current = handle;

    return () => {
      cancelled = true;
      handle.close();
    };
  }, [selectedRoomId]);

  function handleSend(e: FormEvent) {
    e.preventDefault();
    if (!draft.trim() || !socketRef.current) return;
    socketRef.current.send(draft.trim());
    setDraft("");
  }

  async function handleDmSearch(e: FormEvent) {
    e.preventDefault();
    if (!dmQuery.trim()) return;
    setDmResults((await api.searchUsers(dmQuery.trim())).filter((u) => u.id !== user?.id));
  }

  async function startDm(otherUserId: string) {
    const room = await api.createDmRoom(otherUserId);
    await loadRooms();
    setSelectedRoomId(room.id);
    setActiveTab("dm");
    setDmResults([]);
    setDmQuery("");
  }

  const dmRooms = rooms.filter((r) => r.type === "dm");
  const clubRooms = rooms.filter((r) => r.type === "club");
  const matchRooms = rooms.filter((r) => r.type === "match");
  const tabRooms: Record<ChatTab, Room[]> = { dm: dmRooms, club: clubRooms, match: matchRooms };

  const dmOtherIds = user
    ? [...new Set(dmRooms.map((r) => otherDmUserId(r, user.id)).filter((id): id is string => Boolean(id)))]
    : [];
  const dmDirectory = useUserDirectory(dmOtherIds);
  const dmOtherIdsKey = dmOtherIds.join(",");

  // Polled, not push-streamed — presence is a nice-to-have overlay on the
  // room list, not core chat functionality, so a simple 30s refresh is
  // enough (mirrors the last-message-preview feature's same boundary).
  useEffect(() => {
    if (dmOtherIds.length === 0) {
      setPresence({});
      return;
    }
    let cancelled = false;
    async function poll() {
      try {
        const result = await api.presence(dmOtherIds);
        if (!cancelled) setPresence(result);
      } catch {
        // best-effort — a stale/missing presence dot isn't worth surfacing an error for
      }
    }
    poll();
    const interval = setInterval(poll, 30000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dmOtherIdsKey]);

  const senderIds = messages.map((m) => m.user_id).filter((id): id is string => Boolean(id));
  const senderDirectory = useUserDirectory(senderIds);
  const selectedRoom = rooms.find((r) => r.id === selectedRoomId) ?? null;
  const selectedDisplay = selectedRoom ? roomDisplay(selectedRoom, user?.id, dmDirectory) : null;
  const selectedOtherUserId = selectedRoom && user ? otherDmUserId(selectedRoom, user.id) : null;
  const selectedPresence = selectedOtherUserId ? presence[selectedOtherUserId] : undefined;

  return (
    <div className="two-col">
      <aside className="panel">
        <div className="panel-title">
          <h2>Chats</h2>
        </div>
        <form className="inline-form" onSubmit={handleDmSearch}>
          <input placeholder="Start a DM — search username…" value={dmQuery} onChange={(e) => setDmQuery(e.target.value)} />
          <button type="submit">Search</button>
        </form>
        {dmResults.length > 0 && (
          <ul className="row-list">
            {dmResults.map((u) => (
              <li key={u.id}>
                <span className="identity">
                  <Avatar name={u.display_name} size="sm" src={resolveAvatarUrl(u.avatar_url)} />
                  <span className="identity-name">{u.display_name}</span>
                </span>
                <button type="button" className="primary" onClick={() => startDm(u.id)}>
                  Message
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className="auth-tabs chat-tabs">
          {(["dm", "club", "match"] as ChatTab[]).map((tab) => (
            <button type="button" key={tab} className={activeTab === tab ? "active" : ""} onClick={() => setActiveTab(tab)}>
              {TAB_LABELS[tab]}
              {tabRooms[tab].length > 0 && ` (${tabRooms[tab].length})`}
            </button>
          ))}
        </div>

        {tabRooms[activeTab].length === 0 ? (
          <p className="muted">
            {activeTab === "dm" && "No direct messages yet — search a username above to start one."}
            {activeTab === "club" && "No club chats yet — open one from the Clubs tab."}
            {activeTab === "match" && "No live match chats right now."}
          </p>
        ) : (
          <ul className="room-list">
            {tabRooms[activeTab].map((room) => (
              <li key={room.id}>
                <RoomRow
                  room={room}
                  active={room.id === selectedRoomId}
                  onClick={() => setSelectedRoomId(room.id)}
                  display={roomDisplay(room, user?.id, dmDirectory)}
                  online={room.type === "dm" && user ? presence[otherDmUserId(room, user.id) ?? ""]?.online : undefined}
                />
              </li>
            ))}
          </ul>
        )}
      </aside>

      <section className="panel chat-room">
        {!selectedRoom && <p className="muted">Select a chat.</p>}
        {selectedRoom && selectedDisplay && (
          <>
            <div className="chat-room-header">
              <PresenceAvatar
                name={selectedDisplay.name}
                ring={selectedDisplay.ring}
                src={resolveAvatarUrl(selectedDisplay.avatarUrl)}
                online={selectedPresence?.online}
              />
              <div>
                <h2>{selectedDisplay.name}</h2>
                {presenceLabel(selectedPresence) && (
                  <p className={selectedPresence?.online ? "chat-presence online" : "chat-presence"}>
                    {presenceLabel(selectedPresence)}
                  </p>
                )}
              </div>
            </div>
            <div className="chat-messages">
              {messages.map((m) => {
                if (m.is_system) {
                  return (
                    <div key={m.id} className="system-pill-wrap">
                      <span className="system-pill">{m.content}</span>
                    </div>
                  );
                }
                const mine = m.user_id === user?.id;
                const sender = m.user_id ? senderDirectory[m.user_id] : undefined;
                const authorName = mine ? "You" : sender?.name ?? m.user_id ?? "?";
                return (
                  <div key={m.id} className={mine ? "bubble-row mine" : "bubble-row theirs"}>
                    {!mine && <Avatar name={authorName} size="sm" src={resolveAvatarUrl(sender?.avatarUrl)} />}
                    <div>
                      {!mine && <div className="bubble-author">{authorName}</div>}
                      <div className="bubble">
                        <span className="chat-content">{m.content}</span>
                      </div>
                    </div>
                  </div>
                );
              })}
              <div ref={threadEndRef} />
            </div>
            <form className="chat-input-bar" onSubmit={handleSend}>
              <input placeholder="Type a message…" value={draft} onChange={(e) => setDraft(e.target.value)} />
              <button type="submit" className="send-btn" aria-label="Send">
                &uarr;
              </button>
            </form>
          </>
        )}
      </section>
    </div>
  );
}
