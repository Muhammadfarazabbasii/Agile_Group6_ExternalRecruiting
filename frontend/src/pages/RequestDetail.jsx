import { useEffect, useState } from "react";
import { api } from "../api.js";
import OffersPanel from "./OffersPanel.jsx";

// US-07: one request with its status flow. The Sourcing Manager approves or rejects a DRAFT request, then chooses the
// suppliers of an APPROVED request and sends it. Only suppliers with an ACTIVE contract version that has a rate for the
// role and level can be chosen. A SENT request shows the contract versions that were stored when it was sent.

const STEPS = ["DRAFT", "APPROVED", "SENT"];

export default function RequestDetail({ request: r, canApprove, canSelect, canAward, onChanged, onClose }) {
  const [reasonOpen, setReasonOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [suppliers, setSuppliers] = useState(null);
  const [chosen, setChosen] = useState([]);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  // A new request: start with a clean panel.
  useEffect(() => {
    setError("");
    setDone("");
    setReasonOpen(false);
    setReason("");
  }, [r.requestId]);

  // The supplier list is only needed while the request is APPROVED.
  useEffect(() => {
    setSuppliers(null);
    setChosen([]);
    if (r.status !== "APPROVED") return;
    api.requestSuppliers(r.requestId).then(setSuppliers).catch((e) => setError(e.message));
  }, [r.requestId, r.status]);

  async function run(action, success) {
    setBusy(true);
    setError("");
    try {
      await action();
      setDone(success);
      await onChanged();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  const toggle = (id) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  const selectable = (suppliers || []).filter((s) => s.selectable);
  const rejected = r.status === "REJECTED";

  return (
    <section className="card detail" aria-label="Request details">
      <div className="detail-head">
        <h2>
          {r.roleName} <span className="muted">{r.categoryName} · {r.seniorityLevel}</span>
        </h2>
        <button type="button" onClick={onClose}>Close</button>
      </div>

      <ol className="flow" aria-label="Status flow">
        {STEPS.map((step, i) => {
          const reached = !rejected && STEPS.indexOf(r.status) >= i;
          return (
            <li key={step} className={reached ? "reached" : ""} aria-current={r.status === step ? "step" : undefined}>
              <span className="dot">{i + 1}</span> {step}
            </li>
          );
        })}
        {rejected && <li className="rejected"><span className="dot">!</span> REJECTED</li>}
      </ol>

      <dl className="facts">
        <dt>Period</dt><dd>{r.startDate} to {r.endDate}, {r.volumePersonDays} person-days</dd>
        <dt>Offers due</dt><dd>{r.responseDeadline}</dd>
        <dt>Skills</dt><dd>{r.requiredSkills.length ? r.requiredSkills.join(", ") : "none"}</dd>
        <dt>Created by</dt><dd>{r.createdBy} ({r.source === "MANUAL" ? "Hiring Manager" : r.source === "GROUP1_VACANCY" ? "Group 1" : "Group 3"})</dd>
        {r.approvedBy && (<><dt>Approved</dt><dd>{r.approvedBy}, {new Date(r.approvedAt).toLocaleString()}</dd></>)}
        {r.sentAt && (<><dt>Sent</dt><dd>{r.sentBy}, {new Date(r.sentAt).toLocaleString()}</dd></>)}
        {rejected && (<><dt>Rejected because</dt><dd>{r.rejectionReason}</dd></>)}
      </dl>

      {error && <div className="error" role="alert">{error}</div>}
      {done && <div className="banner banner-ok" role="status">{done}</div>}

      {r.status === "DRAFT" && (
        canApprove ? (
          <>
            <p className="muted">Approve the request, then choose the suppliers that get it. A rejected request needs a reason.</p>
            {reasonOpen ? (
              <div className="add-form">
                <input type="text" maxLength={500} placeholder="Reason for rejecting" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
                <button type="button" className="danger" disabled={busy || !reason.trim()} onClick={() => run(() => api.rejectRequest(r.requestId, reason.trim()), "Request rejected.")}>
                  Confirm reject
                </button>
                <button type="button" onClick={() => setReasonOpen(false)}>Cancel</button>
              </div>
            ) : (
              <div className="form-actions">
                <button type="button" className="primary" disabled={busy} onClick={() => run(() => api.approveRequest(r.requestId), "Request approved. Choose the suppliers below.")}>
                  Approve
                </button>
                <button type="button" className="danger" disabled={busy} onClick={() => setReasonOpen(true)}>Reject</button>
              </div>
            )}
          </>
        ) : (
          <div className="info">Only a Sourcing Manager can approve or reject a request.</div>
        )
      )}

      {(r.status === "APPROVED") && (
        <>
          <h3>Suppliers</h3>
          {!canApprove && <div className="info">Only a Sourcing Manager can send the request to suppliers.</div>}
          {!suppliers ? (
            <p className="muted">Loading suppliers...</p>
          ) : (
            <>
              <p className="muted">
                Only suppliers with an active framework contract, an ACTIVE contract version and a maximum daily rate for this role and level
                can be chosen. The contract version is stored on the request when it is sent.
              </p>
              <div className="scroll">
                <table className="pick">
                  <thead>
                    <tr><th></th><th>Supplier</th><th>Contract</th><th className="rate-cell">Maximum daily rate</th><th>Check</th></tr>
                  </thead>
                  <tbody>
                    {suppliers.map((s) => (
                      <tr key={s.supplierId} className={s.selectable ? "" : "not-suitable"}>
                        <td>
                          <input type="checkbox" disabled={!s.selectable || !canApprove} checked={chosen.includes(s.supplierId)} onChange={() => toggle(s.supplierId)} aria-label={`Choose ${s.supplierName}`} />
                        </td>
                        <td>{s.supplierName}</td>
                        <td>{s.selectable ? <>{s.contractReference} <span className="muted">version {s.contractVersionNumber}</span></> : "-"}</td>
                        <td className="rate-cell">{s.selectable ? `${s.maxDailyRate} ${s.currency}` : "-"}</td>
                        <td>{s.selectable ? <span className="yes">Suitable</span> : <span className="no">{s.reason}</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {suppliers.length === 0 && <div className="empty">No suppliers registered yet. Take them over from Group 7 in "Suppliers & Contracts".</div>}
              {suppliers.length > 0 && selectable.length === 0 && (
                <div className="info">No supplier is suitable for this role and level. Check the contract version and its rates in "Suppliers & Contracts".</div>
              )}
              {canApprove && selectable.length > 0 && (
                <div className="form-actions mt">
                  <button type="button" className="primary" disabled={busy || chosen.length === 0}
                    onClick={() => run(() => api.sendRequest(r.requestId, chosen), `Request sent to ${chosen.length} supplier(s) and Group 7 was informed.`)}>
                    {busy ? "Sending..." : `Send to ${chosen.length} supplier${chosen.length === 1 ? "" : "s"}`}
                  </button>
                  <button type="button" onClick={() => setChosen(selectable.map((s) => s.supplierId))}>Choose all suitable</button>
                </div>
              )}
            </>
          )}
        </>
      )}

      {r.status === "SENT" && (
        <>
          <h3>Sent to</h3>
          <p className="muted">This request is sent and cannot be changed any more. The contract version is the one that was active when it was sent.</p>
          {r.dispatches.length === 0 && <div className="info">The suppliers and rates of a sent request are not shown to guests.</div>}
          {r.dispatches.length > 0 && <div className="scroll">
            <table>
              <thead>
                <tr><th>Supplier</th><th>Contract</th><th>Version</th><th className="rate-cell">Maximum daily rate</th><th>Sent</th></tr>
              </thead>
              <tbody>
                {r.dispatches.map((d) => (
                  <tr key={d.supplierId}>
                    <td>{d.supplierName}</td>
                    <td>{d.contractReference}</td>
                    <td>{d.contractVersionNumber}</td>
                    <td className="rate-cell">{d.maxDailyRate} {d.currency}</td>
                    <td>{new Date(d.sentAt).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>}
          {r.dispatches.length > 0 && <OffersPanel request={r} canRecord={canApprove} canSelect={canSelect} canAward={canAward} />}
        </>
      )}
    </section>
  );
}
