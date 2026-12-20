import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

// US-09: the offers of one request side by side. The Hiring Manager filters and sorts them, compares expert profile, role and
// level, daily rate, travel surcharge, availability and the distance to the limits, and selects one. Only a COMPLIANT offer can
// be selected, and a reason is mandatory. The selected offer gets the status SELECTED.

const fmt = (n) => (n === null || n === undefined ? "-" : Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const day = (d) => (d ? new Date(d + "T00:00:00").toLocaleDateString() : "-");
const MIN_REASON = 10;
const CHOSEN = ["SELECTED", "AWARDED"];
const colClass = (o) => (CHOSEN.includes(o.status) ? "col-selected" : o.status === "REJECTED" || !o.awardable ? "offer-bad" : "");

export default function CompareOffers({ request: r, canSelect, onChanged }) {
  const [filters, setFilters] = useState({ sortBy: "dailyRate", order: "asc", availability: "", maxRate: "", availableBy: "", showAll: false });
  const [offers, setOffers] = useState(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [choosing, setChoosing] = useState(null); // offerId whose reason form is open
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const params = { sortBy: filters.sortBy, order: filters.order, availability: filters.availability, maxRate: filters.maxRate, availableBy: filters.availableBy };
      if (!filters.showAll) params.compliance = "COMPLIANT";
      setOffers(await api.offers(r.requestId, params));
    } catch (e) {
      setError(e.message);
    }
  }, [r.requestId, filters]);

  useEffect(() => {
    load();
  }, [load]);

  const set = (key) => (e) => setFilters({ ...filters, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const selectedOffer = (offers || []).find((o) => CHOSEN.includes(o.status));
  const reasonOk = reason.trim().length >= MIN_REASON;

  async function confirm(o) {
    setBusy(true);
    setError("");
    try {
      await api.selectOffer(o.offerId, reason.trim());
      setDone(`Selected: ${o.expert?.displayName || o.expert?.pseudonymId || o.expertId} (${o.supplierName}).`);
      setChoosing(null);
      setReason("");
      await load();
      if (onChanged) onChanged();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  const rows = [
    ["Supplier", (o) => o.supplierName],
    ["Expert", (o) => (
      <>
        <strong>{o.expert?.displayName || o.expert?.pseudonymId || o.expertId}</strong>
        <div className="muted small">{o.expert?.displayName && o.expert?.pseudonymId ? `${o.expert.pseudonymId} · ` : ""}{o.expertId}</div>
      </>
    )],
    ["Role and level", (o) => `${o.roleName}, ${o.seniorityLevel}`],
    ["Skills", (o) => (o.expert?.skills?.length ? o.expert.skills.join(", ") : <span className="muted">not sent</span>)],
    ["Availability", (o) => (o.expert?.availability ? <span className={`pill avail-${o.expert.availability}`}>{o.expert.availability}</span> : <span className="muted">not sent</span>)],
    ["Available from", (o) => day(o.expert?.availableFrom)],
    ["Daily rate", (o) => <strong>{fmt(o.dailyRate)} {o.currency}</strong>],
    ["Distance to maximum rate", (o) => (o.distanceToMaxRate === null ? <span className="muted">no maximum</span> : `${fmt(o.distanceToMaxRate)} ${o.currency} below ${fmt(o.maxDailyRate)} (${o.distanceToMaxRatePercent}%)`)],
    ["Travel surcharge", (o) => (o.travelSurcharge === null ? "-" : `${fmt(o.travelSurcharge)} ${o.currency}`)],
    ["Distance to travel cap", (o) => (o.distanceToTravelCap === null ? <span className="muted">no cap</span> : `${fmt(o.distanceToTravelCap)} ${o.currency} below ${fmt(o.travelSurchargeCap)}`)],
    ["Price check", (o) => <span className={`pill ${o.awardable ? "cmp-ok" : "cmp-bad"}`}>{o.compliance}</span>],
  ];

  return (
    <section className="compare" aria-label="Compare offers">
      <h3>Compare offers</h3>
      <p className="muted">
        Only COMPLIANT offers can be selected. You must give a reason. {r.dispatches.length > 0 ? "The distance shows how far an offer is below the limits of the contract version stored on this request." : ""}
      </p>

      <div className="contract-form" role="group" aria-label="Filter and sort">
        <label>Sort by
          <select value={filters.sortBy} onChange={set("sortBy")}>
            <option value="dailyRate">Daily rate</option>
            <option value="availableFrom">Available from</option>
            <option value="distanceToMaxRate">Distance to maximum rate</option>
            <option value="receivedAt">Received</option>
          </select>
        </label>
        <label>Order
          <select value={filters.order} onChange={set("order")}>
            <option value="asc">Ascending</option>
            <option value="desc">Descending</option>
          </select>
        </label>
        <label>Availability
          <select value={filters.availability} onChange={set("availability")}>
            <option value="">All</option>
            <option value="available">available</option>
            <option value="proposed">proposed</option>
            <option value="assigned">assigned</option>
          </select>
        </label>
        <label>Available by
          <input type="date" value={filters.availableBy} onChange={set("availableBy")} />
        </label>
        <label>Daily rate up to
          <input type="number" min="0" step="1" value={filters.maxRate} onChange={set("maxRate")} />
        </label>
        <label className="checkbox">
          <input type="checkbox" checked={filters.showAll} onChange={set("showAll")} /> Also show NON_COMPLIANT
        </label>
      </div>

      {error && <div className="error" role="alert">{error}</div>}
      {done && <div className="banner banner-ok" role="status">{done}</div>}
      {selectedOffer && <div className="banner banner-info" role="status">{selectedOffer.status === "AWARDED" ? "This request is awarded and ordered. The other offers are rejected." : "An offer is selected for this request. No other offer can be selected. The Contract Manager can now award it."}</div>}
      {offers === null && !error && <p className="muted">Loading offers...</p>}
      {offers && offers.length === 0 && <div className="empty">No offers match. Change the filters or wait for offers from Group 7.</div>}

      {offers && offers.length > 0 && (
        <div className="scroll">
          <table className="compare-table">
            <caption className="sr-only">Offers side by side</caption>
            <thead>
              <tr>
                <th scope="col">&nbsp;</th>
                {offers.map((o) => (
                  <th scope="col" key={o.offerId} className={colClass(o)}>
                    {o.externalOfferId}{CHOSEN.includes(o.status) && <span className="pill cmp-ok sel-pill">{o.status}</span>}{o.status === "REJECTED" && <span className="pill cmp-bad sel-pill">REJECTED</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, render]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {offers.map((o) => <td key={o.offerId} className={colClass(o)}>{render(o)}</td>)}
                </tr>
              ))}
              <tr>
                <th scope="row">Selection</th>
                {offers.map((o) => (
                  <td key={o.offerId} className={colClass(o)}>
                    {CHOSEN.includes(o.status) && (
                      <div className="small">Selected by {o.selection.selectedBy} on {new Date(o.selection.selectedAt).toLocaleString()}.<br />Reason: {o.selection.reason}</div>
                    )}
                    {o.status === "REJECTED" && <div className="small no">Rejected: {o.decisionReason}</div>}
                    {o.status === "SUBMITTED" && !o.awardable && <div className="small no">Cannot be selected: {o.reason}</div>}
                    {o.status === "SUBMITTED" && o.awardable && !canSelect && <span className="muted small">Only a Hiring Manager can select.</span>}
                    {o.status === "SUBMITTED" && o.awardable && canSelect && !o.selectable && <span className="muted small">Another offer is already selected.</span>}
                    {o.selectable && canSelect && choosing !== o.offerId && (
                      <button type="button" className="primary" onClick={() => { setChoosing(o.offerId); setReason(""); setDone(""); }}>Select this expert</button>
                    )}
                    {o.selectable && canSelect && choosing === o.offerId && (
                      <form onSubmit={(e) => { e.preventDefault(); if (reasonOk) confirm(o); }} aria-label={`Select ${o.externalOfferId}`}>
                        <label className="small" htmlFor={`reason-${o.offerId}`}>Reason (required, at least {MIN_REASON} characters)</label>
                        <textarea id={`reason-${o.offerId}`} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
                        <div className="row-actions">
                          <button type="submit" className="primary" disabled={busy || !reasonOk}>{busy ? "Saving..." : "Confirm selection"}</button>
                          <button type="button" onClick={() => setChoosing(null)} disabled={busy}>Cancel</button>
                        </div>
                      </form>
                    )}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
