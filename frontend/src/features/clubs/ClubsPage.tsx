import { FormEvent, useEffect, useState } from "react";
import { api, resolveAvatarUrl } from "../../api/client";
import { useUserDirectory } from "../../api/userDirectory";
import { Avatar } from "../../components/Avatar";
import { BrandMark } from "../../components/BrandMark";
import { relativeTime } from "../../utils/time";
import type { Club, ClubPost } from "../../types/api";

interface Props {
  onOpenClubChat: (clubId: string, clubName: string) => void;
}

export function ClubsPage({ onOpenClubChat }: Props) {
  const [clubs, setClubs] = useState<Club[]>([]);
  const [selected, setSelected] = useState<Club | null>(null);
  const [posts, setPosts] = useState<ClubPost[]>([]);
  const [newPost, setNewPost] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function loadClubs() {
    setClubs(await api.listClubs());
  }

  useEffect(() => {
    loadClubs();
  }, []);

  async function selectClub(club: Club) {
    setSelected(club);
    setPosts(await api.clubPosts(club.id));
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const club = await api.createClub({ name, description: description || undefined });
      setName("");
      setDescription("");
      await loadClubs();
      await selectClub(club);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create club");
    }
  }

  async function handleJoin() {
    if (!selected) return;
    try {
      await api.joinClub(selected.id);
      await loadClubs();
      const refreshed = await api.getClub(selected.id);
      setSelected(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to join club");
    }
  }

  async function handlePost(e: FormEvent) {
    e.preventDefault();
    if (!selected || !newPost.trim()) return;
    try {
      await api.createClubPost(selected.id, newPost.trim());
      setNewPost("");
      setPosts(await api.clubPosts(selected.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to post — are you a member?");
    }
  }

  const posterDirectory = useUserDirectory(posts.map((p) => p.user_id));

  return (
    <div className="two-col">
      <aside className="panel">
        <div className="panel-title">
          <h2>Clubs</h2>
        </div>
        <form className="stacked-form" onSubmit={handleCreate}>
          <input placeholder="Club name" value={name} onChange={(e) => setName(e.target.value)} required />
          <input
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <button type="submit" className="primary">
            Create club
          </button>
        </form>
        {clubs.length === 0 && <p className="muted">No clubs yet.</p>}
        <ul className="club-list">
          {clubs.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className={selected?.id === c.id ? "club-row active" : "club-row"}
                onClick={() => selectClub(c)}
              >
                <div className="club-row-top">
                  <Avatar name={c.name} ring="gold" size="sm" />
                  <span className="club-row-name">{c.name}</span>
                  <span className="muted club-row-count">
                    {c.member_count} member{c.member_count === 1 ? "" : "s"}
                  </span>
                </div>
                {(c.description || c.team_affiliation) && (
                  <div className="club-row-meta">
                    {c.description && <span className="club-row-desc">{c.description}</span>}
                    {c.team_affiliation && <span className="club-badge">{c.team_affiliation}</span>}
                  </div>
                )}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="panel">
        {error && <p className="error">{error}</p>}
        {!selected && (
          <div className="empty-state">
            <BrandMark size={48} />
            <p>No club selected</p>
            <p className="muted">Pick one from the list, or create your own to get a matchday chat going.</p>
          </div>
        )}
        {selected && (
          <>
            <div className="club-header">
              <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                <Avatar name={selected.name} ring="gold" size="lg" />
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <h2 style={{ margin: 0 }}>{selected.name}</h2>
                    {selected.team_affiliation && <span className="club-badge">{selected.team_affiliation}</span>}
                  </div>
                  {selected.description && <p className="muted">{selected.description}</p>}
                </div>
              </div>
              <div className="row-actions">
                <button type="button" onClick={handleJoin}>
                  Join
                </button>
                <button type="button" className="primary" onClick={() => onOpenClubChat(selected.id, selected.name)}>
                  Open club chat
                </button>
              </div>
            </div>

            <form className="inline-form" onSubmit={handlePost}>
              <input
                placeholder="Share something with the club…"
                value={newPost}
                onChange={(e) => setNewPost(e.target.value)}
              />
              <button type="submit" className="primary">
                Post
              </button>
            </form>

            <ul className="posts">
              {posts.length === 0 && <p className="muted">No posts yet.</p>}
              {posts.map((p) => (
                <li key={p.id} className="post">
                  <span className="post-author">
                    <Avatar
                      name={posterDirectory[p.user_id]?.name ?? p.user_id}
                      size="sm"
                      src={resolveAvatarUrl(posterDirectory[p.user_id]?.avatarUrl)}
                    />
                    {posterDirectory[p.user_id]?.name ?? p.user_id}
                    <span className="post-time">&middot; {relativeTime(p.created_at)}</span>
                  </span>
                  <p>{p.content}</p>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
