"""US-12: timesheets and invoices of Group 7 for an order. The Contract Manager approves or rejects the timesheets and sees
whether an invoice matches the approved days, the rate of the order and the travel surcharge cap.

POST /api/timesheets                 Group 7 (key OFFER_INTAKE) or the Sourcing Manager: a timesheet comes in
POST /api/timesheets/{id}/approve    Contract Manager (a person): approve, event TimesheetApproved (Group 7, Group 5)
POST /api/timesheets/{id}/reject     Contract Manager: reject, comment mandatory, event TimesheetRejected (Group 7)
POST /api/invoices                   Group 7 or the Sourcing Manager: an invoice comes in, it is checked, event InvoiceChecked (Group 5)
GET  /api/timesheets, /api/invoices  staff and read-only keys
GET  /api/orders/{orderId}/billing   staff: order, budget use with warning, timesheets, invoices with the check
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import User, require_awarder, require_offer_intake, require_staff
from ..billing_rules import WARNING_PERCENT, money, dec
from ..billing_service import approved_totals, invoice_check_for, order_budget_use
from ..database import get_db
from ..events import publish
from ..models import ExternalRequest, OrderInvoice, OrderTimesheet, SupplierOrder
from ..schemas_billing import (BillingOut, BudgetOut, DecisionIn, InvoiceCheckOut, InvoiceIn, InvoiceOut, TimesheetIn,
                               TimesheetOut)
from .offers import error
from .orders import order_out

router = APIRouter(prefix="/api", tags=["Timesheets and invoices (US-12)"])


def find_order(db: Session, order_id: str | None, request_id: str | None) -> SupplierOrder:
    query = select(SupplierOrder).where(SupplierOrder.id == order_id) if order_id else select(SupplierOrder).where(SupplierOrder.request_id == request_id)
    order = db.scalar(query)
    if order is None:
        raise error(404, "ORDER_NOT_FOUND", "No order found for this orderId or requestId")
    return order


def timesheet_out(t: OrderTimesheet, order: SupplierOrder) -> TimesheetOut:
    return TimesheetOut(
        timesheet_id=t.id, external_timesheet_id=t.external_id, order_id=t.order_id, supplier_id=t.supplier_id, expert_id=t.expert_id,
        period_start=t.period_start, period_end=t.period_end, days=t.days, travel_days=t.travel_days,
        amount=money(dec(t.days) * dec(order.daily_rate)), currency=order.currency, note=t.note, status=t.status,
        decision_comment=t.decision_comment, decided_by=t.decided_by, decided_at=t.decided_at, received_at=t.received_at)


def invoice_out(i: OrderInvoice, order: SupplierOrder, db: Session) -> InvoiceOut:
    c = invoice_check_for(db, order, i)
    days, travel_days = approved_totals(db, order.id, i.period_start, i.period_end)
    return InvoiceOut(
        invoice_id=i.id, external_invoice_id=i.external_id, order_id=i.order_id, supplier_id=i.supplier_id,
        invoice_number=i.invoice_number, invoice_date=i.invoice_date, period_start=i.period_start, period_end=i.period_end,
        amount=i.amount, travel_amount=i.travel_amount, currency=i.currency, days=i.days, received_at=i.received_at,
        check=InvoiceCheckOut(status=c.status, approved_days=days, approved_travel_days=travel_days, expected_daily=c.expected_daily,
                              expected_travel=c.expected_travel, expected_total=c.expected_total, difference=c.difference,
                              codes=c.codes, messages=c.messages))


def budget_out(db: Session, order: SupplierOrder) -> BudgetOut:
    u = order_budget_use(db, order)
    text = None
    if u.warning == "EXCEEDED":
        text = f"The budget is exceeded ({max(u.use_percent, u.invoiced_percent):g} % used)"
    elif u.warning == "WARNING_80":
        text = f"{max(u.use_percent, u.invoiced_percent):g} % of the budget is used. Warning from {WARNING_PERCENT} %"
    return BudgetOut(budget=u.budget, currency=order.currency, approved_days=u.approved_days, approved_amount=u.approved_amount,
                     use_percent=u.use_percent, invoiced_amount=u.invoiced_amount, invoiced_percent=u.invoiced_percent,
                     pending_days=u.pending_days, remaining=u.remaining, warning=u.warning, warning_text=text)


# ---------- timesheets ----------

@router.post("/timesheets", response_model=TimesheetOut, response_model_by_alias=True, status_code=201,
             responses={200: {"description": "This timesheet ID was received before: nothing changes"}})
def receive_timesheet(data: TimesheetIn, response: Response, user: User = Depends(require_offer_intake), db: Session = Depends(get_db)):
    order = find_order(db, data.order_id, data.request_id)
    existing = db.scalar(select(OrderTimesheet).where(OrderTimesheet.external_id == data.id))
    if existing is not None:
        if existing.order_id != order.id:
            raise error(409, "DUPLICATE_TIMESHEET_ID", "This timesheet ID belongs to another order")
        response.status_code = 200  # safe retry
        return timesheet_out(existing, order)
    if data.status is not None and data.status.lower() != "submitted":
        raise error(422, "TIMESHEET_NOT_SUBMITTED", "Only a submitted timesheet is taken")
    if data.supplier_id and data.supplier_id != order.supplier_id:
        raise error(422, "SUPPLIER_MISMATCH", "This order belongs to another supplier")
    if data.expert_id and data.expert_id != order.expert_id:
        raise error(422, "EXPERT_MISMATCH", "This order is for another expert")
    if data.period_start > data.period_end:
        raise error(422, "INVALID_PERIOD", "periodStart must not be after periodEnd")
    if data.period_start < order.start_date or data.period_end > order.end_date:
        raise error(422, "PERIOD_OUTSIDE_ORDER", f"The period must be inside the order ({order.start_date} to {order.end_date})")
    if data.days > (data.period_end - data.period_start).days + 1:
        raise error(422, "TOO_MANY_DAYS", "More days than the period has")
    request = db.get(ExternalRequest, order.request_id)
    travel_days = data.travel_days if data.travel_days is not None else (data.days if request.onsite else 0)
    if travel_days > data.days:
        raise error(422, "TRAVEL_DAYS_TOO_HIGH", "travelDays cannot be higher than days")
    for other in db.scalars(select(OrderTimesheet).where(OrderTimesheet.order_id == order.id, OrderTimesheet.status != "REJECTED")):
        if data.period_start <= other.period_end and other.period_start <= data.period_end:
            raise error(409, "PERIOD_OVERLAP", f"The period overlaps the timesheet {other.external_id} ({other.period_start} to {other.period_end})")
    t = OrderTimesheet(external_id=data.id, order_id=order.id, supplier_id=order.supplier_id, expert_id=order.expert_id,
                       period_start=data.period_start, period_end=data.period_end, days=data.days, travel_days=travel_days,
                       note=data.note, received_by=user.name)
    db.add(t)
    db.flush()
    log(db, user, "timesheet", t.id, "CREATE", f"Timesheet {t.external_id} for order {order.order_number}: {t.days:g} days, {t.period_start} to {t.period_end}")
    db.commit()
    db.refresh(t)
    return timesheet_out(t, order)


@router.get("/timesheets", response_model=list[TimesheetOut], response_model_by_alias=True)
def list_timesheets(order_id: str | None = Query(default=None, alias="orderId"),
                    status: str | None = Query(default=None, pattern="^(SUBMITTED|APPROVED|REJECTED)$"),
                    user: User = Depends(require_staff), db: Session = Depends(get_db)):
    query = select(OrderTimesheet).order_by(OrderTimesheet.period_start, OrderTimesheet.received_at)
    if order_id:
        query = query.where(OrderTimesheet.order_id == order_id)
    if status:
        query = query.where(OrderTimesheet.status == status)
    return [timesheet_out(t, db.get(SupplierOrder, t.order_id)) for t in db.scalars(query)]


def _timesheet(db: Session, timesheet_id: str) -> tuple[OrderTimesheet, SupplierOrder]:
    t = db.get(OrderTimesheet, timesheet_id)
    if t is None:
        raise error(404, "TIMESHEET_NOT_FOUND", "Timesheet not found")
    return t, db.get(SupplierOrder, t.order_id)


def _timesheet_event_data(t: OrderTimesheet, order: SupplierOrder) -> dict:
    return {"timesheetId": t.id, "externalTimesheetId": t.external_id, "orderId": order.id, "orderNumber": order.order_number,
            "supplierId": t.supplier_id, "expertId": t.expert_id, "periodStart": t.period_start.isoformat(),
            "periodEnd": t.period_end.isoformat(), "days": t.days, "travelDays": t.travel_days}


@router.post("/timesheets/{timesheet_id}/approve", response_model=TimesheetOut, response_model_by_alias=True,
             responses={409: {"description": "ALREADY_DECIDED (it was rejected)"}})
def approve_timesheet(timesheet_id: str, body: DecisionIn | None = None, user: User = Depends(require_awarder), db: Session = Depends(get_db)):
    """Approve a timesheet (comment optional). TimesheetApproved goes to Group 7 and Group 5. Approving twice changes nothing."""
    t, order = _timesheet(db, timesheet_id)
    if t.status == "APPROVED":
        return timesheet_out(t, order)
    if t.status != "SUBMITTED":
        raise error(409, "ALREADY_DECIDED", "This timesheet was rejected. Group 7 sends a corrected timesheet")
    before = order_budget_use(db, order).warning
    t.status, t.decided_by, t.decided_at = "APPROVED", user.name, datetime.now(timezone.utc)
    t.decision_comment = ((body.comment or "").strip() if body else "") or None
    db.flush()
    amount = money(dec(t.days) * dec(order.daily_rate))
    publish(db, "TimesheetApproved", order.request_id, ["group7", "group5"], {
        **_timesheet_event_data(t, order), "approvedAmount": amount, "currency": order.currency,
        "comment": t.decision_comment, "approvedAt": t.decided_at.isoformat()})
    use = order_budget_use(db, order)
    if use.warning and use.warning != before:  # a new level is reached (80 % or exceeded): one event for Group 5
        publish(db, "OrderBudgetWarning", order.request_id, ["group5"], {
            "orderId": order.id, "orderNumber": order.order_number, "level": use.warning, "budget": use.budget,
            "approvedAmount": use.approved_amount, "usePercent": use.use_percent, "currency": order.currency,
            "supplierId": order.supplier_id, "roleId": order.role_id, "departmentId": order.department_id})
    log(db, user, "timesheet", t.id, "APPROVE", f"Approved {t.days:g} days ({amount} {order.currency})" + (f". {t.decision_comment}" if t.decision_comment else ""))
    db.commit()
    db.refresh(t)
    return timesheet_out(t, order)


@router.post("/timesheets/{timesheet_id}/reject", response_model=TimesheetOut, response_model_by_alias=True,
             responses={422: {"description": "COMMENT_REQUIRED"}, 409: {"description": "ALREADY_DECIDED (it was approved)"}})
def reject_timesheet(timesheet_id: str, body: DecisionIn, user: User = Depends(require_awarder), db: Session = Depends(get_db)):
    """Reject a timesheet. The comment is mandatory (at least 10 characters). TimesheetRejected goes to Group 7."""
    t, order = _timesheet(db, timesheet_id)
    if t.status == "REJECTED":
        return timesheet_out(t, order)
    if t.status != "SUBMITTED":
        raise error(409, "ALREADY_DECIDED", "This timesheet is already approved")
    comment = (body.comment or "").strip()
    if len(comment) < 10:
        raise error(422, "COMMENT_REQUIRED", "A rejection needs a comment (at least 10 characters)")
    t.status, t.decided_by, t.decided_at, t.decision_comment = "REJECTED", user.name, datetime.now(timezone.utc), comment
    db.flush()
    publish(db, "TimesheetRejected", order.request_id, ["group7"], {
        **_timesheet_event_data(t, order), "comment": comment, "rejectedAt": t.decided_at.isoformat()})
    log(db, user, "timesheet", t.id, "REJECT", comment)
    db.commit()
    db.refresh(t)
    return timesheet_out(t, order)


# ---------- invoices ----------

@router.post("/invoices", response_model=InvoiceOut, response_model_by_alias=True, status_code=201,
             responses={200: {"description": "This invoice ID was received before: nothing changes"}})
def receive_invoice(data: InvoiceIn, response: Response, user: User = Depends(require_offer_intake), db: Session = Depends(get_db)):
    order = find_order(db, data.order_id, data.request_id)
    existing = db.scalar(select(OrderInvoice).where(OrderInvoice.external_id == data.id))
    if existing is not None:
        if existing.order_id != order.id:
            raise error(409, "DUPLICATE_INVOICE_ID", "This invoice ID belongs to another order")
        response.status_code = 200
        return invoice_out(existing, order, db)
    if data.supplier_id and data.supplier_id != order.supplier_id:
        raise error(422, "SUPPLIER_MISMATCH", "This order belongs to another supplier")
    inv = OrderInvoice(external_id=data.id, order_id=order.id, supplier_id=order.supplier_id, invoice_number=data.invoice_number,
                       invoice_date=data.invoice_date, period_start=data.period_start, period_end=data.period_end,
                       amount=data.amount, travel_amount=data.travel_amount, currency=data.currency, days=data.days,
                       received_by=user.name)
    db.add(inv)
    db.flush()
    out = invoice_out(inv, order, db)
    inv.check_reported = out.check.status
    log(db, user, "invoice", inv.id, "CREATE", f"Invoice {inv.invoice_number} for order {order.order_number}: {inv.amount} {inv.currency}, check {out.check.status}"
        + ("".join(f". {m}" for m in out.check.messages)))
    publish(db, "InvoiceChecked", order.request_id, ["group5"], {
        "invoiceId": inv.id, "externalInvoiceId": inv.external_id, "orderId": order.id, "orderNumber": order.order_number,
        "supplierId": order.supplier_id, "roleId": order.role_id, "departmentId": order.department_id, "currency": inv.currency,
        "invoicedAmount": inv.amount, "expectedAmount": out.check.expected_total, "difference": out.check.difference,
        "approvedDays": out.check.approved_days, "status": out.check.status, "reasonCodes": out.check.codes})
    db.commit()
    db.refresh(inv)
    return invoice_out(inv, order, db)


@router.get("/invoices", response_model=list[InvoiceOut], response_model_by_alias=True)
def list_invoices(order_id: str | None = Query(default=None, alias="orderId"), user: User = Depends(require_staff), db: Session = Depends(get_db)):
    query = select(OrderInvoice).order_by(OrderInvoice.invoice_date, OrderInvoice.received_at)
    if order_id:
        query = query.where(OrderInvoice.order_id == order_id)
    return [invoice_out(i, db.get(SupplierOrder, i.order_id), db) for i in db.scalars(query)]


@router.get("/orders/{order_id}/billing", response_model=BillingOut, response_model_by_alias=True)
def order_billing(order_id: str, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Everything for the screen: the order, the budget use (warning from 80 %), the timesheets and the invoices with their check."""
    order = db.get(SupplierOrder, order_id)
    if order is None:
        raise error(404, "ORDER_NOT_FOUND", "Order not found")
    timesheets = db.scalars(select(OrderTimesheet).where(OrderTimesheet.order_id == order.id).order_by(OrderTimesheet.period_start))
    invoices = db.scalars(select(OrderInvoice).where(OrderInvoice.order_id == order.id).order_by(OrderInvoice.invoice_date))
    return BillingOut(order=order_out(order, user), budget=budget_out(db, order),
                      timesheets=[timesheet_out(t, order) for t in timesheets],
                      invoices=[invoice_out(i, order, db) for i in invoices])
