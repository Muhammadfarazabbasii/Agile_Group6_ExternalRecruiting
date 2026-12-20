import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import RequestDetail from "./RequestDetail.jsx";

// US-06 page: the Hiring Manager creates a request for an external expert.
// Role category, role and level come from the catalogue. After role and level are chosen, the maximum daily rate
// of the active contract versions is shown. The request is saved as DRAFT. Approving and sending is US-07 (RequestDetail).

const EMPTY = {
  categoryId: "",
  roleId: "",
  level: "",
  startDate: "",
  endDate: "",
  volume: "",
  deadline: "",
  team: "",
  skills: [],
  onsite: false,
};

const FIELD_LABELS = {
  categoryId: "Role category",
  roleId: "Role",
  level: "Seniority level",
  startDate: "Start date",
  endDate: "End date",
  volume: "Volume (person-days)",
  deadline: "Response deadline",
  skills: "Required skills",
};

// Checks the form before it is sent. The backend checks the same rules again.
function validate(f, roleSkills) {
  const found = {};
  if (!f.roleId) found.roleId = "Choose a role.";
  if (!f.level) found.level = "Choose a seniority level.";
  if (f.roleId && roleSkills.length > 0 && f.skills.length === 0) found.skills = "Choose at least one skill.";
  if (!f.startDate) found.startDate = "Enter the start date.";
  if (!f.endDate) found.endDate = "Enter the end date.";
  if (!f.deadline) found.deadline = "Enter the response deadline.";
  if (f.volume.trim() === "") found.volume = "Enter the volume in person-days.";
  else if (!(Number(f.volume) > 0)) found.volume = "The volume must be above zero.";
  else if (Number(f.volume) > 100000) found.volume = "The volume cannot be more than 100000.";
  if (f.startDate && f.endDate && f.endDate <= f.startDate) found.endDate = "The end date must be after the start date.";
  if (f.startDate && f.deadline && f.deadline >= f.startDate) found.deadline = "The response deadline must be before the start date.";
  return found;
}

export default function Requests({ userKey, focusRequestId }) {
  const canApprove = userKey === "SOURCING_MANAGER";
  const canCreate = userKey === "HIRING_MANAGER";
  const [catalogue, setCatalogue] = useState(null);
  const [requests, setRequests] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [problems, setProblems] = useState({});
  const [error, setError] = useState("");
  const [created, setCreated] = useState(null);
  const [busy, setBusy] = useState(false);
  const [overview, setOverview] = useState(null);
  const [overviewError, setOverviewError] = useState("");
  const latest = useRef(0);
  const [openId, setOpenId] = useState(focusRequestId || null);

  // The Dashboard can open a request directly.
  useEffect(() => {
    if (focusRequestId) setOpenId(focusRequestId);
  }, [focusRequestId]);

  const load = useCallback(async () => {
    try {
      const [cat, list] = await Promise.all([api.catalogue(), api.requests()]);
      setCatalogue(cat);
      setRequests(list);
      setError("");
    } catch (e) {
      setError(e.message === "Failed to fetch" ? "Cannot reach the backend. Is it running on port 8000?" : e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [userKey, load]);

  // The maximum daily rate appears as soon as role and level are chosen. An older answer is dropped.
  useEffect(() => {
    const id = ++latest.current;
    setOverview(null);
    setOverviewError("");
    if (!form.roleId || !form.level) return;
    api
      .rateOverview(form.roleId, form.level)
      .then((data) => {
        if (id === latest.current) setOverview(data);
      })
      .catch((e) => {
        if (id === latest.current) setOverviewError(e.message);
      });
  }, [form.roleId, form.level]);

  const categories = catalogue ? catalogue.categories : [];
  const levels = catalogue ? catalogue.seniority_levels : [];
  const category = categories.find((c) => c.id === form.categoryId);
  const roles = category ? category.roles : [];
  const selectedRole = roles.find((r) => r.id === form.roleId);
  const roleSkills = selectedRole && selectedRole.skills ? selectedRole.skills : [];

  function chooseRole(id) {
    // The skills belong to the role, so the choice starts again when the role changes.
    setForm((f) => ({ ...f, roleId: id, skills: [] }));
    setProblems((p) => ({ ...p, roleId: undefined, skills: undefined }));
  }

  function toggleSkill(name) {
    setForm((f) => ({ ...f, skills: f.skills.includes(name) ? f.skills.filter((x) => x !== name) : [...f.skills, name] }));
    setProblems((p) => ({ ...p, skills: undefined }));
  }

  function set(field, value) {
    setForm((f) => ({ ...f, [field]: value }));
    setProblems((p) => ({ ...p, [field]: undefined }));
  }

  function chooseCategory(id) {
    setForm((f) => ({ ...f, categoryId: id, roleId: "" }));
    setProblems((p) => ({ ...p, categoryId: undefined, roleId: undefined }));
  }

  async function submit(event) {
    event.preventDefault();
    setCreated(null);
    const found = validate(form, roleSkills);
    if (Object.keys(found).length > 0) {
      setProblems(found);
      return;
    }
    setProblems({});
    setBusy(true);
    try {
      const saved = await api.createRequest({
        source: "MANUAL",
        roleId: form.roleId,
        seniorityLevel: form.level,
        startDate: form.startDate,
        endDate: form.endDate,
        volumePersonDays: Number(form.volume),
        responseDeadline: form.deadline,
        team: form.team.trim() || null,
        requiredSkills: form.skills,
        onsite: form.onsite,
      });
      setCreated(saved);
      setForm(EMPTY);
      setError("");
      await load();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  const problemList = Object.entries(problems).filter(([, text]) => text);
  const invalid = (field) => (problems[field] ? true : undefined);

  return (
    <>
      {error && <div className="error" role="alert">{error}</div>}

      <section className="card">
        <h2>New external expert request</h2>
        {!canCreate ? (
          <div className="info">Only a Hiring Manager can create requests. You can look at the requests below.</div>
        ) : (
          <form onSubmit={submit} noValidate aria-label="New request">
            <p className="muted">
              Choose the role and level, then the period, the volume and the day by which suppliers must answer. The request is
              saved as DRAFT.
            </p>
            {problemList.length > 0 && (
              <div className="error" role="alert">
                <strong>Please fix these before saving:</strong>
                <ul className="problem-list">
                  {problemList.map(([field, text]) => (
                    <li key={field}>{FIELD_LABELS[field] ? `${FIELD_LABELS[field]}: ` : ""}{text}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="contract-form">
              <label>
                Role category
                <select value={form.categoryId} onChange={(e) => chooseCategory(e.target.value)} disabled={!catalogue}>
                  <option value="">Choose a category</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </label>
              <label>
                Role
                <select
                  value={form.roleId}
                  onChange={(e) => chooseRole(e.target.value)}
                  disabled={!category}
                  aria-invalid={invalid("roleId")}
                >
                  <option value="">{category ? "Choose a role" : "Choose a category first"}</option>
                  {roles.map((r) => (
                    <option key={r.id} value={r.id}>{r.name}</option>
                  ))}
                </select>
              </label>
              <label>
                Seniority level
                <select value={form.level} onChange={(e) => set("level", e.target.value)} aria-invalid={invalid("level")}>
                  <option value="">Choose a level</option>
                  {levels.map((l) => (
                    <option key={l.code} value={l.code}>{l.label}</option>
                  ))}
                </select>
              </label>
            </div>

            <RateBox form={form} roles={roles} levels={levels} overview={overview} error={overviewError} />

            <div className="contract-form mt">
              <label>
                Start date
                <input type="date" value={form.startDate} onChange={(e) => set("startDate", e.target.value)} aria-invalid={invalid("startDate")} />
              </label>
              <label>
                End date
                <input type="date" value={form.endDate} onChange={(e) => set("endDate", e.target.value)} aria-invalid={invalid("endDate")} />
              </label>
              <label>
                Volume (person-days)
                <input
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="1"
                  value={form.volume}
                  onChange={(e) => set("volume", e.target.value)}
                  aria-invalid={invalid("volume")}
                />
              </label>
              <label>
                Response deadline
                <input type="date" value={form.deadline} onChange={(e) => set("deadline", e.target.value)} aria-invalid={invalid("deadline")} />
              </label>
            </div>
            <p className="muted">The end date must be after the start date. The response deadline must be before the start date.</p>

            <div className="contract-form">
              <label>
                Team (optional)
                <input type="text" maxLength={100} value={form.team} onChange={(e) => set("team", e.target.value)} />
              </label>
              <div className="skills-field">
                <span id="skills-label">Required skills{roleSkills.length > 0 ? " (choose at least one)" : ""}</span>
                <SkillPicker skills={roleSkills} chosen={form.skills} onToggle={toggleSkill} invalid={invalid("skills")} hasRole={!!form.roleId} />
              </div>
              <label className="checkbox">
                <input type="checkbox" checked={form.onsite} onChange={(e) => set("onsite", e.target.checked)} />
                Work on site
              </label>
            </div>

            <div className="form-actions mt">
              <button type="submit" className="primary" disabled={busy || !catalogue}>
                {busy ? "Saving..." : "Save request as draft"}
              </button>
            </div>
          </form>
        )}
        {created && (
          <div className="banner banner-ok" role="status">
            Request saved as <strong>{created.status}</strong>: {created.roleName} ({created.seniorityLevel}), {created.startDate} to{" "}
            {created.endDate}, {created.volumePersonDays} person-days, offers due {created.responseDeadline}.
          </div>
        )}
      </section>

      {openId && requests.some((r) => r.requestId === openId) && (
        <RequestDetail
          request={requests.find((r) => r.requestId === openId)}
          canApprove={canApprove}
          canSelect={canCreate}
          canAward={userKey === "CONTRACT_MANAGER"}
          onChanged={load}
          onClose={() => setOpenId(null)}
        />
      )}

      <section className="card">
        <h2>Requests</h2>
        {canApprove && requests.some((r) => r.status === "DRAFT" || r.status === "APPROVED") && (
          <div className="banner banner-info">
            {requests.filter((r) => r.status === "DRAFT").length} request(s) wait for your approval,{" "}
            {requests.filter((r) => r.status === "APPROVED").length} approved request(s) can be sent to suppliers. Click Review or Send.
          </div>
        )}
        {requests.length === 0 ? (
          <div className="empty">
            <strong>No requests yet.</strong>
            <p className="muted">Requests from the Hiring Manager, Group 1 (vacancies) and Group 3 (capacity gaps) appear here.</p>
          </div>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Created</th>
                  <th>Role</th>
                  <th>Level</th>
                  <th>Period</th>
                  <th>Person-days</th>
                  <th>Offers due</th>
                  <th>Source</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {requests.map((r) => (
                  <tr key={r.requestId}>
                    <td>{new Date(r.createdAt).toLocaleDateString()}</td>
                    <td>
                      {r.roleName} <span className="muted">{r.categoryName}</span>
                    </td>
                    <td>{r.seniorityLevel}</td>
                    <td>{r.startDate} to {r.endDate}</td>
                    <td>{r.volumePersonDays}</td>
                    <td>{r.responseDeadline}</td>
                    <td>
                      {r.source === "MANUAL" ? "Hiring Manager" : r.source === "GROUP1_VACANCY" ? "Group 1" : "Group 3"}
                      {r.sourceReference && <span className="muted"> {r.sourceReference}</span>}
                    </td>
                    <td><span className={`pill st-${r.status.toLowerCase()}`}>{r.status}</span></td>
                    <td className="actions">
                      <button type="button" className={canApprove && (r.status === "DRAFT" || r.status === "APPROVED") ? "primary" : ""} onClick={() => { setOpenId(r.requestId); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
                        {canApprove && r.status === "DRAFT" ? "Review" : canApprove && r.status === "APPROVED" ? "Send" : "Open"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

// Drop-down with a check box for every skill of the chosen role. The list comes from the catalogue (5 skills per role).
function SkillPicker({ skills, chosen, onToggle, invalid, hasRole }) {
  if (!hasRole) return <div className="skills-box disabled">Choose a role first</div>;
  if (skills.length === 0) return <div className="skills-box disabled">This role has no skill list yet</div>;
  return (
    <details className="skills-box" aria-labelledby="skills-label" aria-invalid={invalid}>
      <summary>{chosen.length === 0 ? "Choose skills" : `${chosen.join(", ")} (${chosen.length})`}</summary>
      <div className="skills-list">
        {skills.map((name) => (
          <label key={name} className="checkbox">
            <input type="checkbox" checked={chosen.includes(name)} onChange={() => onToggle(name)} />
            {name}
          </label>
        ))}
      </div>
    </details>
  );
}

// Shows the maximum daily rate after role and level are chosen. A request is not linked to one supplier yet,
// so the rate of every supplier that can receive requests is listed, from the cheapest to the most expensive.
function RateBox({ form, roles, levels, overview, error }) {
  if (!form.roleId || !form.level) {
    return <p className="muted rate-box">Choose a role and a level to see the maximum daily rate.</p>;
  }
  const roleName = (roles.find((r) => r.id === form.roleId) || {}).name || "this role";
  const levelLabel = (levels.find((l) => l.code === form.level) || {}).label || form.level;
  if (error) return <div className="error rate-box" role="alert">The maximum daily rate could not be loaded: {error}</div>;
  if (!overview) return <p className="muted rate-box">Loading the maximum daily rate...</p>;
  return (
    <div className="rate-box" role="status" aria-label="Maximum daily rate">
      <h4>Maximum daily rate: {roleName}, {levelLabel}</h4>
      {overview.rates.length === 0 ? (
        <p>
          <strong>No supplier has a maximum daily rate for this role and level.</strong>
          <span className="muted"> Suppliers can only receive the request if their active contract version has a rate for it.</span>
        </p>
      ) : (
        <>
          <p>
            <strong>
              {overview.lowest === overview.highest
                ? `${overview.highest} ${overview.currency}`
                : `${overview.lowest} to ${overview.highest} ${overview.currency}`}
            </strong>{" "}
            <span className="muted">
              per day, from the active contract version of {overview.rates.length} supplier{overview.rates.length === 1 ? "" : "s"}.
            </span>
          </p>
          <table>
            <thead>
              <tr><th>Supplier</th><th>Contract</th><th className="rate-cell">Maximum daily rate</th></tr>
            </thead>
            <tbody>
              {overview.rates.map((r) => (
                <tr key={r.supplier_id}>
                  <td>{r.supplier_name}</td>
                  <td>{r.contract_reference} <span className="muted">version {r.version_number}</span></td>
                  <td className="rate-cell">{r.max_daily_rate} {r.currency}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {overview.not_allowed.length > 0 && (
        <p className="muted">
          Not allowed for: {overview.not_allowed.map((n) => `${n.supplier_name} (${n.reason.toLowerCase()})`).join(", ")}.
        </p>
      )}
    </div>
  );
}
