// Resolves bare user_ids (as returned by social/club/chat/notification
// services, which store ids only — CLAUDE.md §2 database ownership) into
// display names/avatars via auth-service's GET /auth/users/{id}. Module-level
// cache since this data changes rarely and the same ids show up repeatedly
// across pages (a club's members, a chat room's senders, a follower list).
import { useEffect, useState } from "react";
import { api } from "./client";

interface DirectoryEntry {
  name: string;
  avatarUrl: string | null;
}

const cache = new Map<string, DirectoryEntry>();
const inFlight = new Map<string, Promise<DirectoryEntry>>();

async function resolveOne(userId: string): Promise<DirectoryEntry> {
  if (cache.has(userId)) return cache.get(userId)!;
  if (inFlight.has(userId)) return inFlight.get(userId)!;

  const promise = api
    .getUser(userId)
    .then((u) => {
      const entry = { name: u.display_name, avatarUrl: u.avatar_url };
      cache.set(userId, entry);
      return entry;
    })
    .catch(() => {
      const entry = { name: `${userId.slice(0, 8)}…`, avatarUrl: null };
      cache.set(userId, entry);
      return entry;
    })
    .finally(() => inFlight.delete(userId));

  inFlight.set(userId, promise);
  return promise;
}

/** Resolves a list of user ids to {name, avatarUrl}, keyed by id. */
export function useUserDirectory(userIds: (string | null | undefined)[]): Record<string, DirectoryEntry> {
  const key = userIds.filter(Boolean).join(",");
  const [entries, setEntries] = useState<Record<string, DirectoryEntry>>({});

  useEffect(() => {
    const ids = [...new Set(userIds.filter((id): id is string => Boolean(id)))];
    if (ids.length === 0) return;

    let cancelled = false;
    Promise.all(ids.map((id) => resolveOne(id).then((entry) => [id, entry] as const))).then((pairs) => {
      if (cancelled) return;
      setEntries((prev) => ({ ...prev, ...Object.fromEntries(pairs) }));
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return entries;
}

/** Resolves a list of user ids to display names only, keyed by id — a thin
 * wrapper over useUserDirectory for callers that don't need avatars. */
export function useDisplayNames(userIds: (string | null | undefined)[]): Record<string, string> {
  const directory = useUserDirectory(userIds);
  const names: Record<string, string> = {};
  for (const [id, entry] of Object.entries(directory)) {
    names[id] = entry.name;
  }
  return names;
}
