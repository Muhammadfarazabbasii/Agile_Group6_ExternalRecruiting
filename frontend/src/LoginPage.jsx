import { useState } from "react";
import { api, setToken } from "./api.js";
import Logo from "./Logo.jsx";
import { COMPANY, CONTACT_EMAIL, HEADLINE, SOCIAL_LINKS, TAGLINE } from "./config.js";

// Full-screen login of the cloud version (AUTH_MODE=login). Nothing is shown before the person has logged in.

const EXPERTISE = [
  { title: "Sourcing", text: "Find suitable external experts at suppliers that have a valid framework contract.",
    icon: <path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm9 15-4-4" /> },
  { title: "Hiring", text: "Describe role, level, skills and period once. The request is ready for approval in minutes.",
    icon: <><circle cx="9" cy="8" r="3" /><path d="M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M17 6v6M14 9h6" /></> },
  { title: "Contracting", text: "Maximum daily rates and contract versions are checked before a request reaches a supplier.",
    icon: <><path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5M9 13h7M9 17h5" /></> },
  { title: "Approval", text: "Every request is approved by a Sourcing Manager. You always see where a request stands.",
    icon: <><circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" /></> },
];

const SOCIAL = [
  { key: "linkedin", label: "LinkedIn", icon: (
    <><rect x="3" y="3" width="18" height="18" rx="3" /><path d="M8 10v7M8 7v.01M12 17v-4a2 2 0 0 1 4 0v4M12 10v7" /></>) },
  { key: "instagram", label: "Instagram", icon: (
    <><rect x="3" y="3" width="18" height="18" rx="5" /><circle cx="12" cy="12" r="4" /><path d="M17.5 6.5v.01" /></>) },
  { key: "facebook", label: "Facebook", icon: (
    <><rect x="3" y="3" width="18" height="18" rx="3" /><path d="M15 8h-1.5A1.5 1.5 0 0 0 12 9.5V21M9.5 13H15" /></>) },
];

const Svg = ({ children, size = 22 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);

export default function LoginPage({ onLoggedIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter user name and password.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api.login(username.trim(), password);
      setToken(result.token);
      onLoggedIn({ mode: result.mode, name: result.name, role: result.role });
    } catch (e) {
      setError(e.message === "Failed to fetch" ? "Cannot reach the backend." : e.message);
    }
    setBusy(false);
  }

  const go = (id) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });

  return (
    <div className="lp">
      <nav className="lp-nav" aria-label="Main">
        <a className="lp-brand" href="#top" onClick={(e) => { e.preventDefault(); go("top"); }}>
          <Logo size={46} />
        </a>
        <div className="lp-links">
          <a href="#top" onClick={(e) => { e.preventDefault(); go("top"); }}>Home</a>
          <a href="#services" onClick={(e) => { e.preventDefault(); go("services"); }}>Services</a>
          <a href="#about" onClick={(e) => { e.preventDefault(); go("about"); }}>About Us</a>
          <a href="#contact" onClick={(e) => { e.preventDefault(); go("contact"); }}>Contact Us</a>
          <button type="button" className="lp-nav-login" onClick={() => document.getElementById("lp-user")?.focus()}>Login</button>
        </div>
      </nav>

      <section className="lp-first" id="top">
        <div className="lp-hero">
          <h1>{HEADLINE}</h1>
          <p>{TAGLINE}</p>
        </div>

        <form className="lp-card" onSubmit={submit} aria-label="Log in">
          <h2>Welcome Back</h2>
          <p className="lp-sub">Login to your account to continue</p>

          <label htmlFor="lp-user">Username</label>
          <div className="lp-field">
            <Svg><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></Svg>
            <input id="lp-user" type="text" autoComplete="username" placeholder="Enter your user name" value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>

          <label htmlFor="lp-pass">Password</label>
          <div className="lp-field">
            <Svg><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Svg>
            <input id="lp-pass" type={show ? "text" : "password"} autoComplete="current-password" placeholder="Enter your password" value={password} onChange={(e) => setPassword(e.target.value)} />
            <button type="button" className="lp-eye" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
              <Svg><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" />{!show && <path d="M4 4l16 16" />}</Svg>
            </button>
          </div>

          {error && <div className="lp-error" role="alert">{error}</div>}

          <div className="lp-social" aria-label="Follow us">
            {SOCIAL.map((s) => {
              const href = SOCIAL_LINKS[s.key];
              return href ? (
                <a key={s.key} href={href} target="_blank" rel="noopener noreferrer" aria-label={s.label} title={s.label}><Svg size={24}>{s.icon}</Svg></a>
              ) : (
                <span key={s.key} role="img" aria-label={`${s.label} (link follows)`} title={`${s.label} (link follows)`}><Svg size={24}>{s.icon}</Svg></span>
              );
            })}
          </div>

          <button type="submit" className="lp-button" disabled={busy}>{busy ? "Please wait..." : "Login"}</button>
        </form>
      </section>

      <section className="lp-section" id="services">
        <h2>Our Expertise</h2>
        <div className="lp-cards">
          {EXPERTISE.map((e) => (
            <article key={e.title} className="lp-tile">
              <Svg size={30}>{e.icon}</Svg>
              <h3>{e.title}</h3>
              <p>{e.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="lp-section lp-text" id="about">
        <h2>About Us</h2>
        <p>
          {COMPANY} External Recruiting helps companies to find external experts quickly and in a controlled way. Requests of hiring
          managers and of other departments come together in one place, a Sourcing Manager approves them and sends them only to suppliers
          with a valid framework contract and an agreed maximum daily rate.
        </p>
      </section>

      <section className="lp-section lp-text" id="contact">
        <h2>Contact Us</h2>
        <p>
          {CONTACT_EMAIL ? <>Write to <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.</> : "Please contact the Group 6 team for access and questions."}
        </p>
      </section>

      <footer className="lp-foot">© 2026 {COMPANY}. All rights reserved.</footer>
    </div>
  );
}
