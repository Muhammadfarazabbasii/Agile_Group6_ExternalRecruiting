import { useEffect, useState } from "react";
import { api, loadToken, setToken, setUser } from "./api.js";
import Catalogue from "./pages/Catalogue.jsx";
import Requests from "./pages/Requests.jsx";
import Suppliers from "./pages/Suppliers.jsx";
import LoginPage from "./LoginPage.jsx";

const USERS = {
  SOURCING_MANAGER: { name: "abbasi", role: "SOURCING_MANAGER", label: "Sourcing Manager (can edit)" },
  HIRING_MANAGER: { name: "abbasi", role: "HIRING_MANAGER", label: "Hiring Manager (can create requests)" },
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
    api
      .me()
      .then(setSession)
      .catch((e) => {
        if (e.status === 401) setSession({ mode: "login", name: "", role: null }); // not logged in: show the login page
        else setStartError(e.message === "Failed to fetch" ? "Cannot reach the backend." : e.message);
      });
  }, []);

  if (startError) return <div className="page"><div className="error" role="alert">{startError}</div></div>;
  if (!session) return <div className="page"><p className="muted">Loading...</p></div>;

  if (session.mode === "login" && !session.role) return <LoginPage onLoggedIn={(s) => setSession(s)} />;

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
        <div className="brand">
          <svg className="brand-logo" width="44" height="44" viewBox="0 0 40 40" aria-hidden="true">
            <circle cx="20" cy="20" r="20" fill="#14a3a8" />
            <path d="M10 21 20 12l10 9v9H23v-6h-6v6H10z" fill="#e8fbfb" />
          </svg>
          <div>
            <h1>GHAR · External Recruiting</h1>
            <p className="muted">Group 6 · Sprint 2</p>
          </div>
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

      {userKey === "VIEWER" && <div className="info">You are logged in as a guest. You can look at everything but not change anything.</div>}
      {!canEdit && userKey !== "VIEWER" && active.key !== "requests" && (
        <div className="info">You can look at the data, but only a Sourcing Manager can change it.</div>
      )}

      <Page userKey={userKey} canEdit={canEdit} />
    </div>
  );
}
