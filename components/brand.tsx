import { useId } from "react";

/**
 * The MediMantra mark from the design: a rose speech bubble carrying a
 * voice waveform, with a leaf "live" dot. The waveform animates only where
 * motion is allowed (globals.css).
 */
export function LogoMark({ size = 40, animated = false }: { size?: number; animated?: boolean }) {
  const id = useId().replace(/:/g, "");
  const wave = animated ? "mm-wave" : undefined;
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={`mmg-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#F29BBB" />
          <stop offset="1" stopColor="#9C3560" />
        </linearGradient>
      </defs>
      <path
        d="M14 4h20a10 10 0 0 1 10 10v14a10 10 0 0 1-10 10H18l-9 7v-8.5A10 10 0 0 1 4 28V14A10 10 0 0 1 14 4z"
        fill={`url(#mmg-${id})`}
      />
      <g stroke="#FFFFFF" strokeWidth="3.2" strokeLinecap="round">
        <path className={wave} style={{ animationDelay: "0s" }} d="M13 18v6" />
        <path className={wave} style={{ animationDelay: ".15s" }} d="M18.5 13v16" />
        <path className={wave} style={{ animationDelay: ".3s" }} d="M24 16.5v9" />
        <path className={wave} style={{ animationDelay: ".45s" }} d="M29.5 13v16" />
        <path className={wave} style={{ animationDelay: ".6s" }} d="M35 18v6" />
      </g>
      <circle cx="40" cy="8" r="5.5" fill="#2E9A60" stroke="#FFFFFF" strokeWidth="2.5" />
    </svg>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`font-display font-semibold tracking-tight ${className}`}>
      Medi<span className="text-accent">Mantra</span>
    </span>
  );
}

/** Two slow, blurred colour fields behind every screen. Hidden with reduced motion. */
export function AmbientOrbs() {
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="mm-orb absolute -top-40 -right-32 size-[560px] rounded-full bg-[#F9D3E1] opacity-80 blur-[90px] dark:opacity-20" />
      <div
        className="mm-orb absolute -bottom-52 -left-40 size-[520px] rounded-full bg-[#D3F1E0] opacity-75 blur-[90px] dark:opacity-15"
        style={{ animationDelay: "-6s" }}
      />
    </div>
  );
}
