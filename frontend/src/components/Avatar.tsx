// DESIGN_SYSTEM.md §4 "Crest / avatar badge" — a plain circle, never a
// photo: surface fill, ring-colored stroke, condensed-caps initials.
// Reused for both team crests (gold ring, default) and user/DM avatars
// (green ring, per the top-nav spec: "gold-ring for search icon,
// green-ring for user avatar").
type Ring = "gold" | "green" | "blue";
type Size = "sm" | "md" | "lg";

function initialsFor(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 3).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

const RING_CLASS: Record<Ring, string> = {
  gold: "",
  green: "green-ring",
  blue: "blue-ring",
};

export function Avatar({
  name,
  ring = "green",
  size = "md",
  src,
}: {
  name: string;
  ring?: Ring;
  size?: Size;
  src?: string | null;
}) {
  const className = `crest size-${size} ${RING_CLASS[ring]}`.trim();
  if (src) {
    return <img className={className} src={src} alt={name} title={name} />;
  }
  return (
    <span className={className} title={name}>
      {initialsFor(name)}
    </span>
  );
}
