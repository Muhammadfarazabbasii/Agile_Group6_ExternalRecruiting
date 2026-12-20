import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import CompareOffers from "./CompareOffers.jsx";
import AwardPanel from "./AwardPanel.jsx";

// US-08: the offers of a SENT request. Every incoming offer (from Group 7) is checked automatically against the maximum
// daily rate and the travel surcharge cap of the contract version that was stored when the request was sent. An offer over
// a limit is NON_COMPLIANT: the reason is shown and the offer cannot be awarded. The Sourcing Manager can also record an
// offer by hand (until Group 7 sends them), it goes through the same check.

const fmt = (n) => (n === null || n === undefined ? "-" : Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

export default function OffersPanel({ request: r, canRecord, canSelect, canAward }) {
  const [round, setRound] = useState(0); // changes after an award, so the panels below load again
  const [offers, setOffers] = useState(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ supplierId: r.dispatches[0]?.supplierId || "", expertId: "", dailyRate: "", travelSurcharge: "" });

  const load = useCallback(async () => {
    try {
      setOffers(await api.offers(r.requestId));
    } catch (e) {
      setError(e.message);
    }
  }, [r.requestId]);

  useEffect(() => {
    setOffers(null);
    setError("");
    setDone("");
    setForm({ supplierId: r.dispatches[0]?.supplierId || "", expertId: "", dailyRate: "", travelSurcharge: "" });
    load();
  }, [r.requestId, load]);

  const dispatch = r.dispatches.find((d) => d.supplierId === form.supplierId);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const valid = form.supplierId && form.expertId.trim() && Number(form.dailyRate) > 0 && (form.travelSurcharge === "" || Number(form.travelSurcharge) >= 0);

  async function record(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setDone("");
    try {
      const body = {
        id: `manual-${Date.now().toString(36)}`,
        requestId: r.requestId,
        supplierId: form.supplierId,
        expertId: form.expertId.trim(),
        dailyRate: Number(form.dailyRate),
        currency: dispatch.currency,
        status: "submitted",
        submittedAt: new Date().toISOString(),
      };
      if (form.travelSurcharge !== "") body.travelSurcharge = Number(form.travelSurcharge);
      const o = await api.recordOffer(body);
      setDone(o.compliance === "COMPLIANT" ? "Offer recorded: COMPLIANT." : `Offer recorded: NON_COMPLIANT. ${o.reason}`);
      setForm({ ...form, expertId: "", dailyRate: "", travelSurcharge: "" });
      await load();
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }

  const bad = (offers || []).filter((o) => o.compliance !== "COMPLIANT").length;

  return (
    <>
      <h3>Offers</h3>
      <p className="muted">
        Each offer is checked against the maximum daily rate and the travel surcharge cap of the contract version stored on this request.
        An offer over a limit is NON_COMPLIANT and cannot be awarded.
      </p>
      {error && <div className="error" role="alert">{error}</div>}
      {done && <div className={`banner ${done.includes("NON_COMPLIANT") ? "banner-info" : "banner-ok"}`} role="status">{done}</div>}
      {offers === null && !error && <p className="muted">Loading offers...</p>}
      {offers && offers.length === 0 && <div className="empty">No offers yet. Offers from Group 7 appear here with the result of the price check.</div>}
      {offers && offers.length > 0 && (
        <>
          <p className="muted" aria-live="polite">
            {offers.length} offer{offers.length === 1 ? "" : "s"}: {offers.length - bad} compliant, {bad} not compliant.
          </p>
          <div className="scroll">
            <table className="offers">
              <thead>
                <tr>
                  <th>Supplier</th><th>Offer</th><th className="rate-cell">Daily rate</th><th className="rate-cell">Maximum</th>
                  <th className="rate-cell">Travel</th><th className="rate-cell">Cap</th><th>Check</th><th>Status</th><th>Reason</th><th>Received</th>
                </tr>
              </thead>
              <tbody>
                {offers.map((o) => (
                  <tr key={o.offerId} className={o.awardable ? "" : "offer-bad"}>
                    <td>{o.supplierName}</td>
                    <td>{o.externalOfferId}<div className="muted small">{o.expertId}</div></td>
                    <td className="rate-cell">{fmt(o.dailyRate)} {o.currency}</td>
                    <td className="rate-cell">{o.maxDailyRate === null ? "none" : `${fmt(o.maxDailyRate)} ${o.currency}`}</td>
                    <td className="rate-cell">{o.travelSurcharge === null ? "-" : fmt(o.travelSurcharge)}</td>
                    <td className="rate-cell">{o.travelSurchargeCap === null ? "none" : fmt(o.travelSurchargeCap)}</td>
                    <td>
                      <span className={`pill ${o.awardable ? "cmp-ok" : "cmp-bad"}`}>{o.compliance}</span>
                      {!o.awardable && <div className="small no">Cannot be awarded</div>}
                    </td>
                    <td>{o.status === "SUBMITTED" ? "Submitted" : <span className={`pill ${o.status === "REJECTED" ? "cmp-bad" : "cmp-ok"}`}>{o.status}</span>}</td>
                    <td className="reason">{o.reason || <span className="muted">Within the limits of version {o.contractVersionNumber}</span>}</td>
                    <td>{new Date(o.receivedAt).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {offers && offers.length > 0 && <CompareOffers key={`c${round}`} request={r} canSelect={canSelect} onChanged={() => { load(); setRound((n) => n + 1); }} />}
      {offers && offers.length > 0 && <AwardPanel key={`a${round}`} request={r} canAward={canAward} onChanged={() => { load(); setRound((n) => n + 1); }} />}

      {canRecord && r.dispatches.length > 0 && (
        <form className="contract-form mt" onSubmit={record} aria-label="Record an offer">
          <div className="form-title">Record an offer by hand <span className="muted">(for tests, until Group 7 sends offers)</span></div>
          <label>Supplier
            <select value={form.supplierId} onChange={set("supplierId")}>
              {r.dispatches.map((d) => <option key={d.supplierId} value={d.supplierId}>{d.supplierName}</option>)}
            </select>
          </label>
          <label>Expert ID
            <input type="text" maxLength={100} placeholder="exp-017" value={form.expertId} onChange={set("expertId")} />
          </label>
          <label>Daily rate ({dispatch?.currency})
            <input type="number" min="0" step="0.01" value={form.dailyRate} onChange={set("dailyRate")} />
          </label>
          <label>Travel surcharge (optional)
            <input type="number" min="0" step="0.01" value={form.travelSurcharge} onChange={set("travelSurcharge")} />
          </label>
          <button type="submit" className="primary" disabled={busy || !valid}>{busy ? "Checking..." : "Record and check"}</button>
        </form>
      )}
    </>
  );
}
