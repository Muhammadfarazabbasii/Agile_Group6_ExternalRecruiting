import { COMPANY, PRODUCT } from "./config.js";

// The Arcanova logo, drawn in code (no picture file): an arch (Latin "arcus") with a star (nova) inside.
// The colors are those of the app. `text` shows the company name and the product name next to the mark.
export function LogoMark({ size = 44 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" role="img" aria-label={COMPANY} className="logo-mark">
      <defs>
        <linearGradient id="logo-g" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#0d9aa9" />
          <stop offset="1" stopColor="#5de0b8" />
        </linearGradient>
      </defs>
      <path d="M8 42 C11 25 18 13 24 6 C30 13 37 25 40 42" fill="none" stroke="url(#logo-g)" strokeWidth="4.6" strokeLinecap="round" strokeLinejoin="round" />
      <polygon points="24,18 26.3,25.7 34,28 26.3,30.3 24,38 21.7,30.3 14,28 21.7,25.7" fill="#e8fbfb" />
      <circle cx="37" cy="11" r="1.8" fill="#5de0b8" />
    </svg>
  );
}

export default function Logo({ size = 44, text = true }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      {text && (
        <span className="logo-text">
          <span className="logo-name">{COMPANY.toUpperCase()}</span>
          <span className="logo-sub">{PRODUCT.toUpperCase()}</span>
        </span>
      )}
    </span>
  );
}
