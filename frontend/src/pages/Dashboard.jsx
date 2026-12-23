import { useEffect, useState } from "react";
import { api } from "../api.js";

// Dashboard: the first page after login. It looks different for each user.
//  - Sourcing Manager: what waits for approval and what can be sent.
//  - Hiring Manager: the own requests and where each one stands.
//  - Contract Manager: offers that wait for the award, the orders and their budget.
//  - Guest (other groups): overview numbers only. No suppliers, no rates.
// The workflow and the approval hierarchy are shown to everybody, with the steps of the current user marked.

const STATUSES = ["DRAFT", "APPROVED", "SENT", "REJECTED"];
const STATUS_TEXT = { DRAFT: "Waiting for approval", APPROVED: "Approved, to be sent", SENT: "Sent to suppliers", REJECTED: "Rejected" };

function count(list, status) {
  return list.filter((r) => r.status === status).length;
}

function Kpi({ label, value, hint, tone }) {
  return (
    <div className={`kpi ${tone || ""}`}>
      <span className="kpi-value">{value}</span>
      <span className="kpi-label">{label}</span>
      {hint && <span className="kpi-hint">{hint}</span>}
    </div>
  );
}

function RequestRow({ r, action, onOpen }) {
  return (
    <li className="dash-row">
      <div>
        <strong>{r.roleName}</strong> <span className="muted">{r.seniorityLevel} · {r.startDate} to {r.endDate} · {r.volumePersonDays} person-days</span>
        {r.status === "REJECTED" && r.rejectionReason && <div className="muted">Reason: {r.rejectionReason}</div>}
      </div>
      <div className="dash-row-end">
        <span className={`pill st-${r.status.toLowerCase()}`}>{r.status}</span>
        {action && <button type="button" className="primary" onClick={() => onOpen(r.requestId)}>{action}</button>}
      </div>
    </li>
  );
}

export default function Dashboard({ userKey, userName, onNavigate }) {
  const [requests, setRequests] = useState(null);
  const [suppliers, setSuppliers] = useState(null);
  const [roleCount, setRoleCount] = useState(null);
  const [overview, setOverview] = useState(null); // Contract Manager: awaiting award, orders, budget
  const [error, setError] = useState("");

  const isCM = userKey === "CONTRACT_MANAGER";
  const isSM = userKey === "SOURCING_MANAGER";
  const isHM = userKey === "HIRING_MANAGER";
  const isGuest = userKey === "VIEWER";

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [reqs, cat, sup] = await Promise.all([
          api.requests(),
          api.catalogue(),
          isGuest ? Promise.resolve(null) : api.suppliers(),
        ]);
        if (!alive) return;
        setRequests(reqs);
        setRoleCount(cat.categories.reduce((n, c) => n + c.roles.length, 0));
        setSuppliers(sup);
        if (userKey === "CONTRACT_MANAGER") setOverview(await api.ordersOverview());
      } catch (e) {
        if (alive) setError(e.message);
      }
    };
    load();
    return () => { alive = false; };
  }, [userKey, isGuest]);

  if (error) return <div className="error" role="alert">{error}</div>;
  if (!requests) return <p className="muted">Loading...</p>;

  const mine = requests.filter((r) => r.createdBy === userName);
  const open = (id) => onNavigate("requests", id);
  const ready = suppliers ? suppliers.filter((s) => s.selectable).length : null;

  // The steps of the workflow. `who` says who does the step, `mine` marks the steps of the current user.
  const steps = [
    { n: 1, title: "Create request", who: "Hiring Manager", note: `${requests.length} created`, mine: isHM },
    { n: 2, title: "Approve or reject", who: "Sourcing Manager", note: `${count(requests, "DRAFT")} waiting`, mine: isSM },
    { n: 3, title: "Choose suppliers and send", who: "Sourcing Manager", note: `${count(requests, "APPROVED")} ready`, mine: isSM },
    { n: 4, title: "Suppliers send offers", who: "Suppliers (Group 7)", note: `${count(requests, "SENT")} sent`, mine: false },
    { n: 5, title: "Compare offers and select", who: "Hiring Manager", note: overview ? `${overview.awaitingSelection.length} waiting` : "offers are compared", mine: isHM },
    { n: 6, title: "Award, reject and order", who: "Contract Manager", note: overview ? `${overview.awaitingAward.length} waiting, ${overview.orderCount} ordered` : "the supplier gets the decision", mine: isCM },
  ];

  return (
    <div className="dash">
      <section className="card dash-welcome">
        <h2>Welcome, {userName || "guest"}</h2>
        <p className="muted">
          {isSM && "You approve requests and send them to suppliers. You also keep the role catalogue, the suppliers, their contracts and the maximum daily rates."}
          {isHM && "You create requests for external experts and follow them until they are sent to suppliers."}
          {isCM && "You award the offer that the Hiring Manager selected, reject the other offers and create the order. The suppliers get your decision."}
          {isGuest && "You can look at the role catalogue and at the status of requests. Suppliers, contracts and rates are not shown to guests."}
        </p>
      </section>

      <div className="kpis">
        {isSM && (<>
          <Kpi label="Waiting for your approval" value={count(requests, "DRAFT")} tone={count(requests, "DRAFT") ? "attention" : ""} />
          <Kpi label="Approved, ready to send" value={count(requests, "APPROVED")} tone={count(requests, "APPROVED") ? "attention" : ""} />
          <Kpi label="Sent to suppliers" value={count(requests, "SENT")} />
          <Kpi label="Rejected" value={count(requests, "REJECTED")} />
          <Kpi label="Suppliers that can get requests" value={ready ?? "-"} hint={suppliers ? `of ${suppliers.length} suppliers` : ""} />
        </>)}
        {isHM && (<>
          <Kpi label="Your requests" value={mine.length} hint={`${requests.length} in total`} />
          <Kpi label="Waiting for approval" value={count(mine, "DRAFT")} />
          <Kpi label="Approved" value={count(mine, "APPROVED")} />
          <Kpi label="Sent to suppliers" value={count(mine, "SENT")} />
          <Kpi label="Rejected" value={count(mine, "REJECTED")} tone={count(mine, "REJECTED") ? "attention" : ""} />
        </>)}
        {isCM && overview && (<>
          <Kpi label="Waiting for your award" value={overview.awaitingAward.length} tone={overview.awaitingAward.length ? "attention" : ""} />
          <Kpi label="Waiting for the Hiring Manager" value={overview.awaitingSelection.length} hint="offers received, none selected" />
          <Kpi label="Timesheets to check" value={overview.timesheetsPending} tone={overview.timesheetsPending ? "attention" : ""} />
          <Kpi label="Invoice differences" value={overview.invoiceDifferences} tone={overview.invoiceDifferences ? "attention" : ""} />
          <Kpi label="Budget warnings (80 %)" value={overview.budgetWarnings} tone={overview.budgetWarnings ? "attention" : ""} />
          <Kpi label="Orders" value={overview.orderCount} />
          {Object.entries(overview.totalBudget).map(([cur, v]) => <Kpi key={cur} label={`Order budget (${cur})`} value={v.toLocaleString(undefined, { maximumFractionDigits: 2 })} />)}
          <Kpi label="Sent to suppliers" value={count(requests, "SENT")} />
        </>)}
        {isGuest && (<>
          <Kpi label="Requests" value={requests.length} />
          {STATUSES.map((s) => <Kpi key={s} label={STATUS_TEXT[s]} value={count(requests, s)} />)}
          <Kpi label="Roles in the catalogue" value={roleCount ?? "-"} />
        </>)}
      </div>

      {isSM && (
        <section className="card">
          <h2>Needs your action</h2>
          {(() => {
            const todo = [...requests.filter((r) => r.status === "DRAFT"), ...requests.filter((r) => r.status === "APPROVED")];
            if (todo.length === 0) return <div className="empty">Nothing to do. All requests are handled.</div>;
            return <ul className="dash-list">{todo.map((r) => <RequestRow key={r.requestId} r={r} action={r.status === "DRAFT" ? "Review" : "Send"} onOpen={open} />)}</ul>;
          })()}
        </section>
      )}

      {isCM && overview && (<>
        <section className="card">
          <h2>Needs your action</h2>
          {overview.awaitingAward.length === 0 ? <div className="empty">Nothing to award. When a Hiring Manager selects an offer, it appears here.</div> : (
            <ul className="dash-list">
              {overview.awaitingAward.map((i) => (
                <li key={i.requestId} className="dash-row">
                  <div>
                    <strong>{i.roleName}</strong> <span className="muted">{i.seniorityLevel} · {i.expertLabel} · {i.supplierName}</span>
                    <div className="muted">{i.dailyRate} {i.currency} per day · budget {i.budget?.toLocaleString(undefined, { maximumFractionDigits: 2 })} {i.currency} · {i.offers} offers</div>
                  </div>
                  <div className="dash-row-end"><button type="button" className="primary" onClick={() => open(i.requestId)}>Review and award</button></div>
                </li>
              ))}
            </ul>
          )}
        </section>
        {overview.awaitingSelection.length > 0 && (
          <section className="card">
            <h2>Offers waiting for the Hiring Manager</h2>
            <ul className="dash-list">
              {overview.awaitingSelection.map((i) => (
                <li key={i.requestId} className="dash-row">
                  <div><strong>{i.roleName}</strong> <span className="muted">{i.seniorityLevel} · {i.offers} offers received, none selected yet</span></div>
                  <div className="dash-row-end"><button type="button" onClick={() => open(i.requestId)}>Open</button></div>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section className="card">
          <h2>Orders</h2>
          {overview.orders.length === 0 ? <div className="empty">No orders yet.</div> : (
            <div className="scroll">
              <table>
                <thead><tr><th>Order</th><th>Role</th><th>Supplier</th><th>Expert</th><th>Daily rate</th><th>Period</th><th>Budget</th><th>Contract</th><th>Status</th><th></th></tr></thead>
                <tbody>
                  {overview.orders.map((o) => (
                    <tr key={o.orderId}>
                      <td>{o.orderNumber}</td>
                      <td>{o.roleName}<div className="muted small">{o.seniorityLevel}</div></td>
                      <td>{o.supplierName}</td>
                      <td>{o.expert.displayName || o.expert.pseudonymId || o.expert.expertId}</td>
                      <td>{o.dailyRate.toFixed(2)} {o.currency}</td>
                      <td>{o.startDate} to {o.endDate}<div className="muted small">{o.volumePersonDays} person-days</div></td>
                      <td><strong>{o.budget.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {o.currency}</strong></td>
                      <td>{o.contractReference}, v{o.contractVersionNumber}</td>
                      <td><span className="pill cmp-ok">{o.status}</span></td>
                      <td><button type="button" onClick={() => open(o.requestId)}>Open</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </>)}

      {isHM && (
        <section className="card">
          <div className="dash-head">
            <h2>Your requests</h2>
            <button type="button" className="primary" onClick={() => onNavigate("requests")}>New request</button>
          </div>
          {mine.length === 0 ? (
            <div className="empty">You have not created a request yet.</div>
          ) : (
            <ul className="dash-list">{mine.slice(0, 8).map((r) => <RequestRow key={r.requestId} r={r} action="Open" onOpen={open} />)}</ul>
          )}
        </section>
      )}

      {isGuest && (
        <section className="card">
          <h2>Latest requests</h2>
          {requests.length === 0 ? (
            <div className="empty">No requests yet.</div>
          ) : (
            <ul className="dash-list">{requests.slice(0, 6).map((r) => <RequestRow key={r.requestId} r={r} />)}</ul>
          )}
        </section>
      )}

      <section className="card">
        <h2>Workflow of a request</h2>
        <ol className="steps">
          {steps.map((s) => (
            <li key={s.n} className={`${s.mine ? "mine" : ""} ${s.later ? "later" : ""}`}>
              <span className="step-n">{s.n}</span>
              <strong>{s.title}</strong>
              <span className="muted">{s.who}</span>
              <span className="step-note">{s.note}</span>
              {s.mine && <span className="you">Your step</span>}
            </li>
          ))}
        </ol>
      </section>

      <section className="card">
        <h2>Approval hierarchy</h2>
        <p className="muted">No request reaches a supplier without the approval of a Sourcing Manager.</p>
        <div className="hier">
          <div className={`hier-box ${isSM ? "mine" : ""}`}>
            <span className="hier-level">Approves</span>
            <strong>Sourcing Manager</strong>
            <ul>
              <li>Approves or rejects a request</li>
              <li>Chooses suppliers and sends the request</li>
              <li>Keeps catalogue, suppliers, contracts and rates</li>
            </ul>
            {isSM && <span className="you">You</span>}
          </div>
          <div className="hier-arrow" aria-hidden="true"><span>asks for approval</span><b>&#8593;</b></div>
          <div className="hier-row">
            <div className={`hier-box ${isHM ? "mine" : ""}`}>
              <span className="hier-level">Requests</span>
              <strong>Hiring Manager</strong>
              <ul>
                <li>Creates requests for external experts</li>
                <li>Changes a request until it is approved</li>
                <li>Follows the status</li>
              </ul>
              {isHM && <span className="you">You</span>}
            </div>
            <div className={`hier-box ${isCM ? "mine" : ""}`}>
              <span className="hier-level">Decides</span>
              <strong>Contract Manager</strong>
              <ul>
                <li>Awards the selected offer</li>
                <li>Rejects the other offers</li>
                <li>Creates the order with the budget</li>
              </ul>
              {isCM && <span className="you">You</span>}
            </div>
            <div className="hier-box">
              <span className="hier-level">Requests (interface)</span>
              <strong>Other groups</strong>
              <ul>
                <li>Group 1 (vacancies) and Group 3 (capacity gaps) create requests through the interface</li>
              </ul>
            </div>
            <div className={`hier-box ${isGuest ? "mine" : ""}`}>
              <span className="hier-level">Look only</span>
              <strong>Guest</strong>
              <ul>
                <li>Sees the role catalogue and the request status</li>
                <li>Cannot change anything</li>
                <li>No suppliers, contracts or rates</li>
              </ul>
              {isGuest && <span className="you">You</span>}
            </div>
          </div>
          <div className="hier-arrow" aria-hidden="true"><span>approved requests are sent to</span><b>&#8595;</b></div>
          <div className="hier-box supplier"><strong>Suppliers (Group 7)</strong><span className="muted">Only suppliers with a valid contract and a maximum daily rate for the role and level</span></div>
        </div>
      </section>
    </div>
  );
}
