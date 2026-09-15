import { useState } from "react";
import { resolveAvatarUrl } from "../../api/client";
import { Avatar } from "../../components/Avatar";
import { useAuth } from "./AuthContext";

interface Props {
  onViewProfile: () => void;
}

// Same interaction pattern as NotificationBell.tsx: click a top-nav icon,
// toggle a floating panel anchored top-right. Previously the avatar button
// itself was wired directly to logout() — a single misclick ended the
// session with no menu and no confirmation.
export function UserMenu({ onViewProfile }: Props) {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);

  if (!user) return null;

  function close() {
    setOpen(false);
  }

  return (
    <div className="user-menu">
      <button type="button" className="user-menu-trigger" onClick={() => setOpen((o) => !o)}>
        <Avatar name={user.display_name} ring="green" size="sm" src={resolveAvatarUrl(user.avatar_url)} />
        <span className="user-name">{user.display_name}</span>
      </button>
      {open && (
        <div className="user-menu-panel">
          <div className="user-menu-header">
            <Avatar name={user.display_name} ring="green" size="md" src={resolveAvatarUrl(user.avatar_url)} />
            <div>
              <div className="user-menu-name">{user.display_name}</div>
              <div className="muted">@{user.username}</div>
            </div>
          </div>
          <button
            type="button"
            className="user-menu-item"
            onClick={() => {
              onViewProfile();
              close();
            }}
          >
            View profile
          </button>
          <button
            type="button"
            className="user-menu-item danger"
            onClick={() => {
              logout();
              close();
            }}
          >
            Log out
          </button>
        </div>
      )}
    </div>
  );
}
