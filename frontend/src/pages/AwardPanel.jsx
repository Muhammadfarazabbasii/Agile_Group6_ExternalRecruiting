import { useEffect, useState } from "react";
import { api } from "../api.js";

// US-10: award and order. The Contract Manager sees what will happen (award the selected offer, reject all others, create the
// order with the budget) and confirms. After the award the order is shown as the confirmation. Everybody else sees the
// order (or what is missing) but cannot award.

const money = (n, c) => (n === null || n === undefined ? "-" : `${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${c || ""}`.trim());
const label = (o) => o.expert?.displayName || o.expert?.pseudonymId || o.expertId;

export function OrderCard({ order: o, fresh }) {
  return (
    <div className="order-card" aria-label="Order">
      <div className="dash-head">
        <h4>{fresh ? "Order created" : "Order"} {o.orderNumber}</h4>
        <span className="pill cmp-ok">{o.status}</span>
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
  if (fresh) return <section className="award"><h3>Award and order</h3><div className="banner banner-ok" role="status">Awarded. The other offers are rejected and the suppliers get the decision.</div><OrderCard order={fresh} fresh /></section>;
  if (p.order) return <section className="award"><h3>Award and order</h3><OrderCard order={p.order} /></section>;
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
