/**
 * Wayfare's mark, wordmark, generated trip posters and the dark-scene texture. All drawn in code: no image files.
 */

/** What the mark sits on. On dark and brand surfaces it turns accent, so it never sinks into the background. */
export type Surface = "light" | "dark" | "brand";

/** A paper plane in a disc, with a dotted trail. */
export function Mark({ size = 32, tone = "light", className = "" }: { size?: number; tone?: Surface; className?: string }) {
  const [disc, plane, trail] = tone === "light" ? ["brand", "paper", "accent"] : ["accent", "brand-30", "brand"];
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className={`shrink-0 ${className}`}>
      <circle cx="16" cy="16" r="16" fill={`var(--color-${disc})`} />
      <path d="M8.5 17.2c3.2 1.4 6.3 1.6 9.4.6" stroke={`var(--color-${trail})`} strokeWidth="1.8" strokeLinecap="round" fill="none" strokeDasharray="0.1 3.2" />
      <path d="M24.5 8.5 7.8 15.2l6.1 2.1 2.2 6.1 8.4-14.9Z" fill={`var(--color-${plane})`} />
      <path d="m13.9 17.3 4.6-4.4" stroke={`var(--color-${disc})`} strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark({ tone = "light", className = "" }: { tone?: Surface; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <Mark size={30} tone={tone} />
      <span
        className={`text-[22px] font-semibold tracking-[-0.03em] ${tone === "light" ? "text-ink" : tone === "dark" ? "text-paper" : "text-accent"}`}
        style={{ fontVariationSettings: '"wdth" 92' }}
      >
        Wayfare
      </span>
    </span>
  );
}

type Palette = { bg: string; shape: string; text: string };
const PALETTES: Palette[] = [
  { bg: "var(--color-brand)", shape: "var(--color-brand-20)", text: "var(--color-accent)" },
  { bg: "var(--color-accent)", shape: "var(--color-accent-50)", text: "var(--color-brand)" },
  { bg: "#0a0a0a", shape: "var(--color-brand)", text: "var(--color-accent)" },
  { bg: "#1f9e9a", shape: "#ffe09e", text: "#0a0a0a" },
  { bg: "#f2c6a7", shape: "#f26178", text: "#0a0a0a" },
  { bg: "#dae343", shape: "#6f8a13", text: "#0a0a0a" },
  { bg: "#ff9015", shape: "#ffd16e", text: "#0a0a0a" },
  { bg: "#2b5597", shape: "var(--color-accent)", text: "#ffffff" },
];

function hash(input: string) {
  let h = 2166136261;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** A generated typographic poster for a trip: same seed, same poster, every time. `label` is the big word. */
export function Poster({ seed, label, className = "" }: { seed: string; label: string; className?: string }) {
  const h = hash(seed);
  const p = PALETTES[h % PALETTES.length];
  const layout = (h >>> 8) % 5;
  return (
    <svg viewBox="0 0 200 100" role="img" aria-label={`Poster for ${label}`} preserveAspectRatio="xMidYMid slice" className={`block ${className}`}>
      <rect width="200" height="100" fill={p.bg} />
      {layout === 0 && <circle cx="160" cy="22" r="40" fill={p.shape} />}
      {layout === 1 && <polygon points="0,70 200,20 200,52 0,100" fill={p.shape} />}
      {layout === 2 && <rect x="0" y="0" width="200" height="40" fill={p.shape} />}
      {layout === 3 && [40, 100, 160].map((x) => <circle key={x} cx={x} cy="24" r="14" fill={p.shape} />)}
      {layout === 4 && <path d="M200 0 L200 100 L60 100 Q200 70 200 0 Z" fill={p.shape} />}
      <text
        x="12"
        y="88"
        fill={p.text}
        style={{ font: "600 30px var(--font-bricolage), system-ui, sans-serif", letterSpacing: "-0.03em" }}
      >
        {label}
      </text>
    </svg>
  );
}

/** Decorative backdrop for dark scenes (aurora, grid, grain, vignette). The parent needs `relative`. */
export function Texture({ variant = "full" }: { variant?: "full" | "quiet" | "grain" }) {
  return (
    <div aria-hidden className="tex">
      {variant === "full" && (
        <>
          <div className="tex-aurora absolute inset-0" />
          <div className="tex-grid" />
        </>
      )}
      <div className="tex-grain" />
      {variant !== "grain" && <div className="tex-vignette" />}
    </div>
  );
}
