import { useEffect, useState } from "react";
import { api, loadToken, setToken, setUser } from "./api.js";
import Catalogue from "./pages/Catalogue.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Billing from "./pages/Billing.jsx";
import Requests from "./pages/Requests.jsx";
import Suppliers from "./pages/Suppliers.jsx";
import LoginPage from "./LoginPage.jsx";
import { LogoMark } from "./Logo.jsx";
import { COMPANY, PRODUCT } from "./config.js";

const USERS = {
  SOURCING_MANAGER: { name: "abbasi", role: "SOURCING_MANAGER", label: "Sourcing Manager (can edit)" },
  HIRING_MANAGER: { name: "abbasi", role: "HIRING_MANAGER", label: "Hiring Manager (can create requests)" },
  CONTRACT_MANAGER: { name: "abbasi", role: "CONTRACT_MANAGER", label: "Contract Manager (awards and orders)" },
};

// One tab per area of work. A new feature adds a page file and one line here.
// `guest: false` hides the tab from guests (the other groups): suppliers, contracts and rates are only for Group 6.
const TABS = [
  { key: "dashboard", label: "Dashboard", Page: Dashboard },
  { key: "catalogue", label: "Role Catalogue", Page: Catalogue },
  { key: "suppliers", label: "Suppliers & Contracts", Page: Suppliers, guest: false },
  { key: "requests", label: "Expert Requests", Page: Requests },
  { key: "billing", label: "Timesheets & Invoices", Page: Billing, guest: false },
];

function tabFromHash() {
  const key = window.location.hash.replace("#", "");
  return TABS.some((t) => t.key === key) ? key : TABS[0].key;
}

const ROLE_LABELS = {
  SOURCING_MANAGER: "Sourcing Manager (can edit)",
  HIRING_MANAGER: "Hiring Manager (can create requests)",
  CONTRACT_MANAGER: "Contract Manager (awards and orders)",
  VIEWER: "Guest (view only)",
};

export default function App() {
  // session: what the server says about us. mode "dev" = role switch for local work, "login" = user name and password.
  const [session, setSession] = useState(null);
  const [startError, setStartError] = useState("");
  const [devKey, setDevKey] = useState("SOURCING_MANAGER");
  const [tab, setTab] = useState(tabFromHash);
  const [focusRequest, setFocusRequest] = useState(null); // a request that the Dashboard wants to open on the requests page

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
  const tabs = TABS.filter((t) => !(userKey === "VIEWER" && t.guest === false));
  const active = tabs.find((t) => t.key === tab) || tabs[0];
  const Page = active.Page;

  function openTab(key, requestId = null) {
    window.location.hash = key;
    setFocusRequest(requestId);
    setTab(key);
  }

  return (
    <div className="page">
      <header>
        <div className="brand">
          <LogoMark size={48} />
          <div>
            <h1>{COMPANY} · {PRODUCT}</h1>
            <p className="muted">Group 6</p>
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
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            className={t.key === active.key ? "tab current" : "tab"}
            aria-current={t.key === active.key ? "page" : undefined}
            onClick={() => openTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {userKey === "VIEWER" && active.key !== "dashboard" && <div className="info">You are logged in as a guest. You can look but not change anything.</div>}
      {!canEdit && userKey !== "VIEWER" && active.key !== "requests" && active.key !== "dashboard" && (
        <div className="info">You can look at the data, but only a Sourcing Manager can change it.</div>
      )}

      <Page userKey={userKey} canEdit={canEdit} userName={devMode ? USERS[devKey].name : session.name} onNavigate={openTab} focusRequestId={focusRequest} />
    </div>
  );
}
