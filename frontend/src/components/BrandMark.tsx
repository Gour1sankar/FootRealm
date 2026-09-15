// DESIGN_SYSTEM.md §4 "Brand mark" — a circular gold ring containing a
// pentagon-and-spokes ball glyph. The circular boundary stroke is required
// or it reads as a star rather than a ball.
export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <div className="brand-mark" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" width={size * 0.62} height={size * 0.62}>
        <circle cx="50" cy="50" r="44" fill="none" stroke="#FFFFFF" strokeWidth="3" />
        <polygon points="50,37 62.36,45.98 57.64,60.52 42.36,60.52 37.64,45.98" fill="#FFFFFF" />
        <line x1="50" y1="37" x2="50" y2="7" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
        <line x1="62.36" y1="45.98" x2="90" y2="37" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
        <line x1="57.64" y1="60.52" x2="75" y2="84" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
        <line x1="42.36" y1="60.52" x2="25" y2="84" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
        <line x1="37.64" y1="45.98" x2="10" y2="37" stroke="#FFFFFF" strokeWidth="4" strokeLinecap="round" />
      </svg>
    </div>
  );
}

export function Wordmark({ withMark = true }: { withMark?: boolean }) {
  return (
    <div className="brand">
      {withMark && <BrandMark />}
      <span className="cond brand-wordmark">FootRealm</span>
    </div>
  );
}
