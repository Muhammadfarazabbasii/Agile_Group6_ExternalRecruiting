import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

// US-12: timesheets and invoices of Group 7 per order. The Contract Manager approves or rejects timesheets (a rejection needs a
// comment) and sees where an invoice differs from approved days x order rate (+ travel within the cap). Budget use per order,
// warning from 80 %. The Sourcing Manager can record a timesheet or invoice by hand while Group 7 is not connected.

const money = (n, c) => (n === null || n === undefined ? "-" : `${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${c || ""}`.trim());
const day = (d) => (d ? new Date(d).toLocaleDateString() : "-");

function BudgetBar({ b }) {
  const used = Math.min(b.usePercent, 100);
  return (
    <div className="budget" aria-label="Budget use">
      {b.warning && <div className={b.warning === "EXCEEDED" ? "error" : "info"} role="alert">{b.warningText}</div>}
      <div className="bar" role="img" aria-label={`${b.usePercent} percent of the budget approved`}>
        <div className={`bar-fill ${b.warning ? "warn" : ""}`} style={{ width: `${used}%` }} />
        <div className="bar-mark" style={{ left: "80%" }} title="80 %" />
      </div>
      <p className="small">
        Approved {b.approvedDays} days = {money(b.approvedAmount, b.currency)} of {money(b.budget, b.currency)} (<strong>{b.usePercent} %</strong>).
        Invoiced without travel: {money(b.invoicedAmount, b.currency)} ({b.invoicedPercent} %). Waiting for approval: {b.pendingDays} days.
        Remaining: {money(b.remaining, b.currency)}.
      </p>
    </div>
  );
}

function TimesheetRow({ t, canDecide, onDone, setError }) {
  const [rejecting, setRejecting] = useState(false);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  async function run(fn) {
    setBusy(true);
    setError("");
    try {
      await fn();
      setRejecting(false);
      setComment("");
      onDone();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }
  return (
    <tr>
      <td>{t.externalTimesheetId}</td>
      <td>{day(t.periodStart)} - {day(t.periodEnd)}</td>
      <td>{t.days}</td>
      <td>{t.travelDays}</td>
      <td>{money(t.amount, t.currency)}</td>
      <td>
        <span className={`pill ${t.status.toLowerCase()}`}>{t.status === "SUBMITTED" ? "Waiting" : t.status === "APPROVED" ? "Approved" : "Rejected"}</span>
        {t.decisionComment && <div className="small muted">{t.decisionComment}</div>}
        {t.decidedBy && <div className="small muted">{t.decidedBy}</div>}
      </td>
      <td>
        {canDecide && t.status === "SUBMITTED" && !rejecting && (
          <div className="row-actions">
            <button type="button" disabled={busy} onClick={() => run(() => api.approveTimesheet(t.timesheetId))}>Approve</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setRejecting(true)}>Reject</button>
          </div>
        )}
        {canDecide && rejecting && (
          <div>
            <label className="small">Comment (at least 10 characters)
              <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} aria-label="Rejection comment" />
            </label>
            <div className="row-actions">
              <button type="button" disabled={busy || comment.trim().length < 10} onClick={() => run(() => api.rejectTimesheet(t.timesheetId, comment.trim()))}>Confirm rejection</button>
              <button type="button" className="secondary" onClick={() => setRejecting(false)}>Cancel</button>
            </div>
          </div>
        )}
      </td>
    </tr>
  );
}

function RecordForms({ order, onDone }) {
  const [ts, setTs] = useState({ id: "", periodStart: "", periodEnd: "", days: "", travelDays: "" });
  const [inv, setInv] = useState({ id: "", invoiceNumber: "", invoiceDate: "", amount: "", travelAmount: "", days: "" });
  const [error, setError] = useState("");
  const num = (v) => (v === "" ? undefined : Number(v));
  async function saveTs(e) {
    e.preventDefault();
    setError("");
    try {
      await api.recordTimesheet({ id: ts.id, orderId: order.orderId, periodStart: ts.periodStart, periodEnd: ts.periodEnd, days: Number(ts.days), travelDays: num(ts.travelDays) });
      setTs({ id: "", periodStart: "", periodEnd: "", days: "", travelDays: "" });
      onDone();
    } catch (err) { setError(err.message); }
  }
  async function saveInv(e) {
    e.preventDefault();
    setError("");
    try {
      await api.recordInvoice({ id: inv.id, orderId: order.orderId, invoiceNumber: inv.invoiceNumber, invoiceDate: inv.invoiceDate, amount: Number(inv.amount), currency: order.currency, travelAmount: num(inv.travelAmount), days: num(inv.days) });
      setInv({ id: "", invoiceNumber: "", invoiceDate: "", amount: "", travelAmount: "", days: "" });
      onDone();
    } catch (err) { setError(err.message); }
  }
  const t = (k) => (e) => setTs({ ...ts, [k]: e.target.value });
  const i = (k) => (e) => setInv({ ...inv, [k]: e.target.value });
  return (
    <details className="record">
      <summary>Record a timesheet or invoice by hand</summary>
      <p className="muted small">Only needed while Group 7 does not send them by itself.</p>
      {error && <div className="error" role="alert">{error}</div>}
      <form onSubmit={saveTs} className="grid-form" aria-label="Record timesheet">
        <h4>Timesheet</h4>
        <label>ID of Group 7<input required value={ts.id} onChange={t("id")} /></label>
        <label>Period start<input required type="date" value={ts.periodStart} onChange={t("periodStart")} /></label>
        <label>Period end<input required type="date" value={ts.periodEnd} onChange={t("periodEnd")} /></label>
        <label>Days<input required type="number" step="0.5" min="0" value={ts.days} onChange={t("days")} /></label>
        <label>Travel days<input type="number" step="0.5" min="0" value={ts.travelDays} onChange={t("travelDays")} /></label>
        <button type="submit">Save timesheet</button>
      </form>
      <form onSubmit={saveInv} className="grid-form" aria-label="Record invoice">
        <h4>Invoice</h4>
        <label>ID of Group 7<input required value={inv.id} onChange={i("id")} /></label>
        <label>Invoice number<input required value={inv.invoiceNumber} onChange={i("invoiceNumber")} /></label>
        <label>Invoice date<input required type="date" value={inv.invoiceDate} onChange={i("invoiceDate")} /></label>
        <label>Total net amount ({order.currency})<input required type="number" step="0.01" min="0" value={inv.amount} onChange={i("amount")} /></label>
        <label>Travel part<input type="number" step="0.01" min="0" value={inv.travelAmount} onChange={i("travelAmount")} /></label>
        <label>Days<input type="number" step="0.5" min="0" value={inv.days} onChange={i("days")} /></label>
        <button type="submit">Save invoice</button>
      </form>
    </details>
  );
}

function OrderBilling({ order, canDecide, canRecord, onChange }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api.billing(order.orderId).then((d) => { setData(d); setError(""); }).catch((e) => setError(e.message)), [order.orderId]);
  useEffect(() => { load(); }, [load]);
  const done = () => { load(); if (onChange) onChange(); };
  if (!data) return <section className="card">{error ? <div className="error" role="alert">{error}</div> : <p className="muted">Loading...</p>}</section>;
  return (
    <section className="card" aria-label={`Order ${order.orderNumber}`}>
      <h3>{order.orderNumber} · {order.roleName} ({order.seniorityLevel}) · {order.supplierName}</h3>
      <p className="muted small">Rate {money(order.dailyRate, order.currency)} per day{order.travelSurcharge ? `, travel surcharge ${money(order.travelSurcharge, order.currency)} per day (within the cap of the offer)` : ""}. {day(order.startDate)} - {day(order.endDate)}.</p>
      <BudgetBar b={data.budget} />
      {error && <div className="error" role="alert">{error}</div>}
      <h4>Timesheets</h4>
      {data.timesheets.length === 0 ? <div className="empty">No timesheet yet.</div> : (
        <table>
          <thead><tr><th>ID</th><th>Period</th><th>Days</th><th>Travel days</th><th>Amount</th><th>Status</th><th></th></tr></thead>
          <tbody>{data.timesheets.map((t) => <TimesheetRow key={t.timesheetId} t={t} canDecide={canDecide} onDone={done} setError={setError} />)}</tbody>
        </table>
      )}
      <h4>Invoices</h4>
      {data.invoices.length === 0 ? <div className="empty">No invoice yet.</div> : (
        <table>
          <thead><tr><th>Invoice</th><th>Date</th><th>Invoiced</th><th>Expected</th><th>Difference</th><th>Check</th></tr></thead>
          <tbody>
            {data.invoices.map((v) => (
              <tr key={v.invoiceId} className={v.check.status === "DIFFERENCE" ? "diff" : ""}>
                <td>{v.invoiceNumber}</td>
                <td>{day(v.invoiceDate)}</td>
                <td>{money(v.amount, v.currency)}</td>
                <td>{money(v.check.expectedTotal, order.currency)}<div className="small muted">{v.check.approvedDays} days x {order.dailyRate} + travel {money(v.check.expectedTravel, "")}</div></td>
                <td>{v.check.difference ? money(v.check.difference, v.currency) : "-"}</td>
                <td>
                  <span className={`pill ${v.check.status === "MATCH" ? "approved" : "rejected"}`}>{v.check.status === "MATCH" ? "Matches" : "Difference"}</span>
                  {v.check.messages.map((m) => <div key={m} className="small">{m}</div>)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {canRecord && <RecordForms order={order} onDone={done} />}
    </section>
  );
}

export default function Billing({ userKey }) {
  const [orders, setOrders] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api.ordersOverview().then((o) => setOrders(o.orders)).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (error) return <div className="error" role="alert">{error}</div>;
  if (!orders) return <p className="muted">Loading...</p>;
  return (
    <div>
      <h2>Timesheets and invoices</h2>
      <p className="muted">Timesheets and invoices come from Group 7. Only the Contract Manager approves or rejects. An invoice is compared with the approved days x the rate of the order, plus the travel surcharge within the cap.</p>
      {orders.length === 0 && <div className="empty">No order yet. Timesheets and invoices belong to an order.</div>}
      {orders.map((o) => <OrderBilling key={o.orderId} order={o} canDecide={userKey === "CONTRACT_MANAGER"} canRecord={userKey === "SOURCING_MANAGER"} />)}
    </div>
  );
}
