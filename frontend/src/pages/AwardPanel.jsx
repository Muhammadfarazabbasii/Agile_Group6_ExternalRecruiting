import { useEffect, useState } from "react";
import { api } from "../api.js";

// US-10: award and order. The Contract Manager sees what will happen (award the selected offer, reject all others, create the
// order with the budget) and confirms. After the award the order is shown as the confirmation. Everybody else sees the
// order (or what is missing) but cannot award.

const money = (n, c) => (n === null || n === undefined ? "-" : `${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${c || ""}`.trim());
const label = (o) => o.expert?.displayName || o.expert?.pseudonymId || o.expertId;

const GROUPS = { group2: "Onboarding", group3: "Capacity", group4: "Learning", group5: "Group 5" };
const EVENT_TEXT = { SELECTED: "Expert selected", CHANGED: "Order extended", CANCELLED: "Order cancelled" };

// US-11: the hand-over of the expert to Onboarding (Group 2), Capacity (Group 3), Learning (Group 4) and Group 5.
// The Contract Manager can extend or cancel the order. Each change is sent once as an event.
function HandoverPanel({ order: o, canAward, onChanged }) {
  const [events, setEvents] = useState(null);
  const [mode, setMode] = useState(""); // "", "extend" or "cancel"
  const [f, setF] = useState({ newEndDate: "", additionalPersonDays: "", reason: "", lastDay: "", sure: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.handover(o.orderId).then(setEvents).catch((e) => setError(e.message));
  }, [o.orderId, o.status, o.endDate]);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function run(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "extend") {
        await api.extendOrder(o.orderId, { newEndDate: f.newEndDate, additionalPersonDays: f.additionalPersonDays ? Number(f.additionalPersonDays) : null, reason: f.reason.trim() || null });
      } else {
        await api.cancelOrder(o.orderId, { reason: f.reason.trim(), lastDay: f.lastDay || null });
      }
      setMode("");
      setF({ newEndDate: "", additionalPersonDays: "", reason: "", lastDay: "", sure: false });
      if (onChanged) onChanged();
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  return (
    <div className="handover" aria-label="Hand-over of the expert">
      <h4>Hand-over to Onboarding, Capacity and Learning</h4>
      <p className="muted small">Each event has the expert ID, role, level, start date, end date and team. No rate and no other personal data. Every event is sent once.</p>
      {events && events.length === 0 && <p className="muted">No event yet.</p>}
      {events && events.length > 0 && (
        <ul className="plain">
          {events.map((h) => (
            <li key={h.eventId}>
              <strong>{EVENT_TEXT[h.kind]}</strong> <span className="muted small">{h.eventType} · {new Date(h.createdAt).toLocaleString()} · {h.changedBy}</span>
              {h.kind === "CHANGED" && <div className="small">New end date {h.newEndDate} (before {h.previousEndDate}){h.additionalPersonDays ? `, +${h.additionalPersonDays} person-days` : ""}</div>}
              {h.kind === "CANCELLED" && <div className="small">{h.lastDay ? `Ended early, last day ${h.lastDay}. ` : "Cancelled. "}Reason: {h.reason}</div>}
              <div className="small muted">
                {Object.entries(h.delivery).map(([g, d]) => `${GROUPS[g] || g}: ${d.startsWith("failed") ? "not delivered (can be sent again)" : d === "delivered" ? "delivered" : "stored, the group reads it"}`).join(" · ")}
              </div>
            </li>
          ))}
        </ul>
      )}
      {error && <div className="error" role="alert">{error}</div>}
      {canAward && o.status === "ORDERED" && mode === "" && (
        <div className="row-actions">
          <button type="button" onClick={() => setMode("extend")}>Extend order</button>
          <button type="button" onClick={() => setMode("cancel")}>Cancel or end early</button>
        </div>
      )}
      {canAward && o.status === "ORDERED" && mode === "extend" && (
        <form onSubmit={run} aria-label="Extend order">
          <label htmlFor="ext-end">New end date (after {o.endDate})</label>
          <input id="ext-end" type="date" required min={o.endDate} value={f.newEndDate} onChange={set("newEndDate")} />
          <label htmlFor="ext-days">Additional person-days (optional, the budget is calculated again)</label>
          <input id="ext-days" type="number" min="0" step="0.5" value={f.additionalPersonDays} onChange={set("additionalPersonDays")} />
          <label htmlFor="ext-reason">Reason (optional)</label>
          <input id="ext-reason" type="text" maxLength={2000} value={f.reason} onChange={set("reason")} />
          <div className="row-actions">
            <button type="submit" className="primary" disabled={busy || !f.newEndDate || f.newEndDate <= o.endDate}>{busy ? "Saving..." : "Extend and notify"}</button>
            <button type="button" onClick={() => setMode("")} disabled={busy}>Back</button>
          </div>
        </form>
      )}
      {canAward && o.status === "ORDERED" && mode === "cancel" && (
        <form onSubmit={run} aria-label="Cancel order">
          <label htmlFor="can-reason">Reason (required, at least 10 characters)</label>
          <input id="can-reason" type="text" maxLength={2000} value={f.reason} onChange={set("reason")} />
          <label htmlFor="can-last">Last working day (only if the expert ends early. Empty = the whole order is cancelled)</label>
          <input id="can-last" type="date" min={o.startDate} max={o.endDate} value={f.lastDay} onChange={set("lastDay")} />
          <label className="checkbox"><input type="checkbox" checked={f.sure} onChange={set("sure")} /> I confirm. The groups are told and this cannot be undone.</label>
          <div className="row-actions">
            <button type="submit" className="primary" disabled={busy || !f.sure || f.reason.trim().length < 10}>{busy ? "Saving..." : "Cancel order and notify"}</button>
            <button type="button" onClick={() => setMode("")} disabled={busy}>Back</button>
          </div>
        </form>
      )}
    </div>
  );
}

export function OrderCard({ order: o, fresh, canAward, onChanged }) {
  return (
    <div className="order-card" aria-label="Order">
      <div className="dash-head">
        <h4>{fresh ? "Order created" : "Order"} {o.orderNumber}</h4>
        <span className={`pill ${o.status === "CANCELLED" ? "cmp-bad" : "cmp-ok"}`}>{o.status}</span>
      </div>
      <dl className="order-grid">
        <dt>Supplier</dt><dd>{o.supplierName}</dd>
        <dt>Expert</dt><dd>{o.expert.displayName || o.expert.pseudonymId || o.expert.expertId} <span className="muted small">({o.expert.expertId})</span></dd>
        <dt>Role and level</dt><dd>{o.roleName}, {o.seniorityLevel}</dd>
        <dt>Daily rate</dt><dd>{money(o.dailyRate, o.currency)}</dd>
        <dt>Period</dt><dd>{o.startDate} to {o.endDate}, {o.volumePersonDays} person-days</dd>
        <dt>Budget</dt><dd><strong>{money(o.budget, o.currency)}</strong> <span className="muted small">({o.budgetBasis})</span></dd>
        {o.travelSurcharge !== null && <><dt>Travel surcharge</dt><dd>{money(o.travelSurcharge, o.currency)}</dd></>}
        <dt>Contract</dt><dd>{o.contractReference || "-"}, version {o.contractVersionNumber} (the version of the request)</dd>
        <dt>Ordered by</dt><dd>{o.createdBy}, {new Date(o.createdAt).toLocaleString()}</dd>
        {o.note && <><dt>Note</dt><dd>{o.note}</dd></>}
      </dl>
      <HandoverPanel order={o} canAward={canAward} onChanged={onChanged} />
    </div>
  );
}

export default function AwardPanel({ request: r, canAward, onChanged }) {
  const [p, setP] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState(null);

  useEffect(() => {
    api.awardPreview(r.requestId).then(setP).catch((e) => setError(e.message));
  }, [r.requestId]);

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const res = await api.award(r.requestId, note.trim());
      setFresh(res.order);
      if (onChanged) onChanged();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  if (!p) return error ? <div className="error" role="alert">{error}</div> : null;
  if (fresh) return <section className="award"><h3>Award and order</h3><div className="banner banner-ok" role="status">Awarded. The other offers are rejected and the suppliers get the decision.</div><OrderCard order={fresh} fresh canAward={canAward} onChanged={onChanged} /></section>;
  if (p.order) return <section className="award"><h3>Award and order</h3><OrderCard order={p.order} canAward={canAward} onChanged={onChanged} /></section>;
  if (p.blockedCode === "NO_SELECTED_OFFER") return <section className="award"><h3>Award and order</h3><p className="muted">Waiting for the Hiring Manager: no offer is selected yet.</p></section>;
  if (!p.canAward) return null;

  return (
    <section className="award" aria-label="Award and order">
      <h3>Award and order</h3>
      {!canAward && <p className="muted">The selected offer waits for the decision of a Contract Manager.</p>}
      <div className="award-summary">
        <div>
          <h4>Will be awarded</h4>
          <p><strong>{label(p.selectedOffer)}</strong> of {p.selectedOffer.supplierName} ({p.selectedOffer.externalOfferId})</p>
          <p>{p.roleName}, {p.seniorityLevel}, {money(p.selectedOffer.dailyRate, p.currency)} per day</p>
          <p>{p.startDate} to {p.endDate}, {p.volumePersonDays} person-days</p>
          <p><strong>Order budget {money(p.budget, p.currency)}</strong><br /><span className="muted small">{p.budgetBasis}</span></p>
          <p className="muted small">Contract version {p.selectedOffer.contractVersionNumber}. Selection reason: {p.selectedOffer.selection?.reason}</p>
        </div>
        <div>
          <h4>Will be rejected ({p.otherOffers.length})</h4>
          {p.otherOffers.length === 0 ? <p className="muted">No other offers.</p> : (
            <ul className="plain">{p.otherOffers.map((o) => <li key={o.offerId}>{o.externalOfferId}, {o.supplierName}, {label(o)}, {money(o.dailyRate, o.currency)} <span className={`pill ${o.awardable ? "cmp-ok" : "cmp-bad"}`}>{o.compliance}</span></li>)}</ul>
          )}
          <p className="muted small">Group 7 gets one OfferAwarded and one OfferRejected event per offer. Group 5 gets OfferAwarded.</p>
        </div>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {canAward && (
        <form onSubmit={(e) => { e.preventDefault(); if (sure) confirm(); }} aria-label="Award and create order">
          <label htmlFor="award-note">Note for the order (optional)</label>
          <textarea id="award-note" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
          <label className="checkbox"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} /> I confirm: award this offer, reject the other offers and create the order. This cannot be undone.</label>
          <button type="submit" className="primary" disabled={!sure || busy}>{busy ? "Saving..." : "Award and create order"}</button>
        </form>
      )}
    </section>
  );
}
