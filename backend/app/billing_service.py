"""US-12: database side of the billing checks (used by the billing router and the dashboard overview)."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .billing_rules import BudgetUse, InvoiceCheck, budget_use, check_invoice, travel_unit
from .models import OrderInvoice, OrderTimesheet, SupplierOffer, SupplierOrder


def approved_totals(db: Session, order_id: str, start: date | None = None, end: date | None = None) -> tuple[float, float]:
    """(approved days, approved travel days) of the order, only timesheets inside the period if one is given."""
    days = travel = 0.0
    for t in db.scalars(select(OrderTimesheet).where(OrderTimesheet.order_id == order_id, OrderTimesheet.status == "APPROVED")):
        if (start and t.period_start < start) or (end and t.period_end > end):
            continue
        days += t.days
        travel += t.travel_days
    return round(days, 2), round(travel, 2)


def order_budget_use(db: Session, order: SupplierOrder) -> BudgetUse:
    approved, _ = approved_totals(db, order.id)
    pending = sum(t.days for t in db.scalars(select(OrderTimesheet).where(
        OrderTimesheet.order_id == order.id, OrderTimesheet.status == "SUBMITTED")))
    invoiced = sum((i.amount - (i.travel_amount or 0)) for i in db.scalars(select(OrderInvoice).where(OrderInvoice.order_id == order.id)))
    return budget_use(budget=order.budget, daily_rate=order.daily_rate, approved_days=approved, pending_days=pending,
                      invoiced_amount=invoiced)


def invoice_check_for(db: Session, order: SupplierOrder, inv: OrderInvoice) -> InvoiceCheck:
    offer = db.get(SupplierOffer, order.offer_id)
    days, travel_days = approved_totals(db, order.id, inv.period_start, inv.period_end)
    return check_invoice(amount=inv.amount, travel_amount=inv.travel_amount, invoice_days=inv.days, currency=inv.currency,
                         order_currency=order.currency, approved_days=days, approved_travel_days=travel_days,
                         daily_rate=order.daily_rate, unit_travel=travel_unit(order.travel_surcharge, offer.travel_cap if offer else None))
