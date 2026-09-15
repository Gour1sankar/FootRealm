import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { api, resolveAvatarUrl } from "../../api/client";
import { useUserDirectory } from "../../api/userDirectory";
import { Avatar } from "../../components/Avatar";
import { useAuth } from "../auth/AuthContext";
import type { BlockEntry, FollowEntry, FriendRequest, UserSearchResult } from "../../types/api";

type ConnectionsTab = "following" | "followers" | "blocked";

function Identity({ name, avatarUrl }: { name: string; avatarUrl?: string | null }) {
  return (
    <span className="identity">
      <Avatar name={name} size="sm" src={resolveAvatarUrl(avatarUrl)} />
      <span className="identity-name">{name}</span>
    </span>
  );
}

export function SocialPage() {
  const { user, updateUser } = useAuth();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<UserSearchResult[]>([]);
  const [following, setFollowing] = useState<FollowEntry[]>([]);
  const [followers, setFollowers] = useState<FollowEntry[]>([]);
  const [incoming, setIncoming] = useState<FriendRequest[]>([]);
  const [blocked, setBlocked] = useState<BlockEntry[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [connectionsTab, setConnectionsTab] = useState<ConnectionsTab>("following");
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const followingIds = new Set(following.map((f) => f.user_id));

  async function refresh() {
    if (!user) return;
    const [followingList, followerList, incomingRequests, blockedList] = await Promise.all([
      api.following(user.id),
      api.followers(user.id),
      api.friendRequests("incoming"),
      api.blockedUsers(),
    ]);
    setFollowing(followingList);
    setFollowers(followerList);
    setIncoming(incomingRequests);
    setBlocked(blockedList);
  }

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) {
      setResults([]);
      return;
    }
    setResults(await api.searchUsers(query.trim()));
  }

  async function act(action: () => Promise<unknown>, message: string) {
    try {
      await action();
      setStatus(message);
      await refresh();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  async function handleAvatarChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setStatus(null);
    try {
      const updated = await api.uploadAvatar(file);
      updateUser(updated);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Failed to upload photo");
    } finally {
      setUploading(false);
    }
  }

  const followingDirectory = useUserDirectory(following.map((f) => f.user_id));
  const followerDirectory = useUserDirectory(followers.map((f) => f.user_id));
  const incomingDirectory = useUserDirectory(incoming.map((r) => r.requester_id));
  const blockedDirectory = useUserDirectory(blocked.map((b) => b.user_id));

  if (!user) return null;

  return (
    <div className="social-page">
      <section className="panel profile-header">
        <div className="profile-header-avatar">
          <Avatar name={user.display_name} ring="green" size="lg" src={resolveAvatarUrl(user.avatar_url)} />
          <button type="button" className="profile-avatar-edit" onClick={() => fileInputRef.current?.click()} disabled={uploading}>
            {uploading ? "Uploading…" : "Change photo"}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            style={{ display: "none" }}
            onChange={handleAvatarChange}
          />
        </div>
        <div className="profile-header-identity">
          <h2>{user.display_name}</h2>
          <p className="muted">@{user.username}</p>
        </div>
        <div className="profile-header-stats">
          <div className="profile-stat">
            <span className="stat-value">{following.length}</span>
            <span className="muted">Following</span>
          </div>
          <div className="profile-stat">
            <span className="stat-value">{followers.length}</span>
            <span className="muted">Followers</span>
          </div>
        </div>
      </section>

      {status && <p className="muted status-banner">{status}</p>}

      <div className="panel-grid">
        <section className="panel">
          <div className="panel-title">
            <h2>Find people</h2>
          </div>
          <form className="inline-form" onSubmit={handleSearch}>
            <input placeholder="Search by username…" value={query} onChange={(e) => setQuery(e.target.value)} />
            <button type="submit" className="primary">
              Search
            </button>
          </form>
          <ul className="row-list">
            {results
              .filter((r) => r.id !== user.id)
              .map((r) => (
                <li key={r.id}>
                  <Identity name={`${r.display_name} @${r.username}`} avatarUrl={r.avatar_url} />
                  <span className="row-actions">
                    {followingIds.has(r.id) ? (
                      <button type="button" onClick={() => act(() => api.unfollow(r.id), `Unfollowed ${r.username}`)}>
                        Unfollow
                      </button>
                    ) : (
                      <button type="button" className="primary" onClick={() => act(() => api.follow(r.id), `Followed ${r.username}`)}>
                        Follow
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => act(() => api.sendFriendRequest(r.id), `Friend request sent to ${r.username}`)}
                    >
                      Add friend
                    </button>
                    <button type="button" className="danger" onClick={() => act(() => api.blockUser(r.id), `Blocked ${r.username}`)}>
                      Block
                    </button>
                  </span>
                </li>
              ))}
          </ul>
        </section>

        <section className="panel">
          <div className="panel-title">
            <h2>Friend requests</h2>
          </div>
          {incoming.length === 0 && <p className="muted">No pending requests.</p>}
          <ul className="row-list">
            {incoming.map((r) => (
              <li key={r.id}>
                <Identity
                  name={incomingDirectory[r.requester_id]?.name ?? r.requester_id}
                  avatarUrl={incomingDirectory[r.requester_id]?.avatarUrl}
                />
                <button type="button" className="primary" onClick={() => act(() => api.acceptFriendRequest(r.id), "Friend request accepted")}>
                  Accept
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel connections-panel">
          <div className="panel-title">
            <h2>Connections</h2>
          </div>
          <div className="auth-tabs connections-tabs">
            <button type="button" className={connectionsTab === "following" ? "active" : ""} onClick={() => setConnectionsTab("following")}>
              Following &middot; {following.length}
            </button>
            <button type="button" className={connectionsTab === "followers" ? "active" : ""} onClick={() => setConnectionsTab("followers")}>
              Followers &middot; {followers.length}
            </button>
            <button type="button" className={connectionsTab === "blocked" ? "active" : ""} onClick={() => setConnectionsTab("blocked")}>
              Blocked &middot; {blocked.length}
            </button>
          </div>

          {connectionsTab === "following" && following.length === 0 && <p className="muted">Not following anyone yet.</p>}
          {connectionsTab === "followers" && followers.length === 0 && <p className="muted">No followers yet.</p>}
          {connectionsTab === "blocked" && blocked.length === 0 && <p className="muted">No blocked users.</p>}

          <ul className="row-list">
            {connectionsTab === "following" &&
              following.map((f) => (
                <li key={f.user_id}>
                  <Identity name={followingDirectory[f.user_id]?.name ?? f.user_id} avatarUrl={followingDirectory[f.user_id]?.avatarUrl} />
                </li>
              ))}
            {connectionsTab === "followers" &&
              followers.map((f) => (
                <li key={f.user_id}>
                  <Identity name={followerDirectory[f.user_id]?.name ?? f.user_id} avatarUrl={followerDirectory[f.user_id]?.avatarUrl} />
                </li>
              ))}
            {connectionsTab === "blocked" &&
              blocked.map((b) => (
                <li key={b.user_id}>
                  <Identity name={blockedDirectory[b.user_id]?.name ?? b.user_id} avatarUrl={blockedDirectory[b.user_id]?.avatarUrl} />
                  <button type="button" onClick={() => act(() => api.unblockUser(b.user_id), "Unblocked")}>
                    Unblock
                  </button>
                </li>
              ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
