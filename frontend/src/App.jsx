import { useEffect, useState } from "react";
import { api, loadToken, setToken, setUser } from "./api.js";
import Catalogue from "./pages/Catalogue.jsx";
import Requests from "./pages/Requests.jsx";
import Suppliers from "./pages/Suppliers.jsx";

const USERS = {
  SOURCING_MANAGER: { name: "Abbasi", role: "SOURCING_MANAGER", label: "Sourcing Manager (can edit)" },
  HIRING_MANAGER: { name: "Ben", role: "HIRING_MANAGER", label: "Hiring Manager (can create requests)" },
};

// One tab per feature. A new story adds a page file and one line here.
const TABS = [
  { key: "catalogue", label: "Role catalogue", story: "US-01", Page: Catalogue },
  { key: "suppliers", label: "Suppliers and contracts", story: "US-02", Page: Suppliers },
  { key: "requests", label: "Requests", story: "US-06", Page: Requests },
];

function tabFromHash() {
  const key = window.location.hash.replace("#", "");
  return TABS.some((t) => t.key === key) ? key : TABS[0].key;
}

const ROLE_LABELS = {
  SOURCING_MANAGER: "Sourcing Manager (can edit)",
  HIRING_MANAGER: "Hiring Manager (can create requests)",
  CONTRACT_MANAGER: "Contract Manager",
  VIEWER: "Guest (view only)",
};

export default function App() {
  // session: what the server says about us. mode "dev" = role switch for local work, "login" = user name and password.
  const [session, setSession] = useState(null);
  const [startError, setStartError] = useState("");
  const [devKey, setDevKey] = useState("SOURCING_MANAGER");
  const [tab, setTab] = useState(tabFromHash);

  useEffect(() => {
    loadToken();
    api.me().then(setSession).catch((e) => setStartError(e.message === "Failed to fetch" ? "Cannot reach the backend." : e.message));
  }, []);

  if (startError) return <div className="page"><div className="error" role="alert">{startError}</div></div>;
  if (!session) return <div className="page"><p className="muted">Loading...</p></div>;

  const devMode = session.mode === "dev";
  const userKey = devMode ? devKey : session.role;
  // Set before the pages load their data, so the first request already carries the right user (dev mode).
  setUser(USERS[devKey]);

  const canEdit = userKey === "SOURCING_MANAGER";
  const active = TABS.find((t) => t.key === tab) || TABS[0];
  const Page = active.Page;

  function openTab(key) {
    window.location.hash = key;
    setTab(key);
  }

  return (
    <div className="page">
      <header>
        <div>
          <h1>External Recruiting</h1>
          <p className="muted">Group 6 · Sprint 2</p>
        </div>
        {devMode ? (
          <label className="user-switch">
            Logged in as
            <select value={devKey} onChange={(e) => setDevKey(e.target.value)}>
              {Object.entries(USERS).map(([key, u]) => (
                <option key={key} value={key}>
                  {u.label}
                </option>
              ))}
            </select>
          </label>
        ) : session.role === "VIEWER" ? (
          <LoginForm onLoggedIn={(s) => setSession(s)} />
        ) : (
          <div className="session">
            <span>
              <strong>{session.name}</strong>
              <br />
              <small className="muted">{ROLE_LABELS[session.role]}</small>
            </span>
            <button type="button" onClick={() => { setToken(null); window.location.reload(); }}>Log out</button>
          </div>
        )}
      </header>

      <nav className="tabs" aria-label="Sections">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            className={t.key === active.key ? "tab current" : "tab"}
            aria-current={t.key === active.key ? "page" : undefined}
            onClick={() => openTab(t.key)}
          >
            {t.label} <small>{t.story}</small>
          </button>
        ))}
      </nav>

      {userKey === "VIEWER" && (
        <div className="info">You are looking at the data as a guest. Only Group 6 can log in and change it.</div>
      )}
      {!canEdit && userKey !== "VIEWER" && active.key !== "requests" && (
        <div className="info">You can look at the data, but only a Sourcing Manager can change it.</div>
      )}

      <Page userKey={userKey} canEdit={canEdit} />
    </div>
  );
}

// Login of the cloud version. Other groups do not log in: they see everything read-only as guests.
function LoginForm({ onLoggedIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter user name and password.");
      return;
    }
    setBusy(true);
    try {
      const result = await api.login(username.trim(), password);
      setToken(result.token);
      onLoggedIn({ mode: result.mode, name: result.name, role: result.role });
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  return (
    <form className="login-form" onSubmit={submit} aria-label="Log in">
      <label>
        User name
        <input type="text" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
      </label>
      <label>
        Password
        <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      <button type="submit" className="primary" disabled={busy}>{busy ? "..." : "Log in"}</button>
      {error && <div className="error" role="alert">{error}</div>}
    </form>
  );
}
