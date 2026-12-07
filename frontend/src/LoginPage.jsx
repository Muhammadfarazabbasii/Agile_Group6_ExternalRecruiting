import { useState } from "react";
import { api, setToken } from "./api.js";

// Full-screen login of the cloud version (AUTH_MODE=login). Nothing is shown before the person has logged in.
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

  return (
    <div className="lp">
      <div className="lp-brand">
        <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
          <circle cx="20" cy="20" r="20" fill="#14a3a8" />
          <path d="M10 21 20 12l10 9v9H23v-6h-6v6H10z" fill="#e8fbfb" />
        </svg>
        <span>GHAR</span>
      </div>

      <div className="lp-hero">
        <h1>Expert Sourcing &amp; Workforce Solutions</h1>
        <p>Empowering the Next Generation</p>
      </div>

      <form className="lp-card" onSubmit={submit} aria-label="Log in">
        <h2>Welcome Back</h2>
        <p className="lp-sub">Login to your account to continue</p>

        <label htmlFor="lp-user">Username</label>
        <div className="lp-field">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
            <rect x="3" y="5" width="18" height="14" rx="2" />
            <path d="m3 7 9 6 9-6" />
          </svg>
          <input id="lp-user" type="text" autoComplete="username" placeholder="Enter your user name" value={username} onChange={(e) => setUsername(e.target.value)} />
        </div>

        <label htmlFor="lp-pass">Password</label>
        <div className="lp-field">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
            <rect x="5" y="11" width="14" height="9" rx="2" />
            <path d="M8 11V8a4 4 0 0 1 8 0v3" />
          </svg>
          <input id="lp-pass" type={show ? "text" : "password"} autoComplete="current-password" placeholder="Enter your password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <button type="button" className="lp-eye" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
              <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
              <circle cx="12" cy="12" r="3" />
              {!show && <path d="M4 4l16 16" />}
            </svg>
          </button>
        </div>

        {error && <div className="lp-error" role="alert">{error}</div>}
        <button type="submit" className="lp-button" disabled={busy}>{busy ? "Please wait..." : "Login"}</button>
      </form>

      <footer className="lp-foot">© 2026 GHAR. All rights reserved.</footer>
    </div>
  );
}
