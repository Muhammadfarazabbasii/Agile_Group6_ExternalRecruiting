"""US-12: checks of invoices and the budget use of an order. Pure functions, no database.

Invoice check: expected amount = approved days x daily rate of the order, plus the travel surcharge for the approved travel days
(the surcharge of the order, never more than the cap of the pinned contract version). The invoice amount is compared with it.

Budget use: approved days x daily rate, compared with the order budget (rate x requested person-days). Warning from 80 %.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
WARNING_PERCENT = 80
TOLERANCE = Decimal("0.01")


def dec(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def money(value: Decimal) -> float:
    return float(value.quantize(CENT, rounding=ROUND_HALF_UP))


def travel_unit(surcharge: float | None, cap: float | None) -> Decimal:
    """Travel surcharge per working day that may be paid: the surcharge of the order, at most the cap."""
    unit = dec(surcharge)
    if cap is not None:
        unit = min(unit, dec(cap))
    return unit


@dataclass
class InvoiceCheck:
    status: str  # MATCH or DIFFERENCE
    expected_daily: float
    expected_travel: float
    expected_total: float
    difference: float  # invoice minus expected (plus = too much invoiced)
    codes: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)


def check_invoice(*, amount: float, travel_amount: float | None, invoice_days: float | None, currency: str, order_currency: str,
                  approved_days: float, approved_travel_days: float, daily_rate: float, unit_travel: Decimal) -> InvoiceCheck:
    daily = dec(approved_days) * dec(daily_rate)
    travel = dec(approved_travel_days) * unit_travel
    total = daily + travel
    diff = dec(amount) - total
    codes: list[str] = []
    messages: list[str] = []
    cur = order_currency
    if currency != order_currency:
        codes.append("CURRENCY_MISMATCH")
        messages.append(f"Invoice currency {currency} is not the order currency {order_currency}")
    if approved_days == 0 and dec(amount) > 0:
        codes.append("NO_APPROVED_TIMESHEETS")
        messages.append("No approved timesheet for the invoice period, but an amount is invoiced")
    if diff > TOLERANCE:
        codes.append("AMOUNT_ABOVE_EXPECTED")
        messages.append(f"Invoice {money(dec(amount))} {cur} is {money(diff)} {cur} above the expected {money(total)} {cur} "
                        f"({approved_days:g} approved days x {daily_rate:g} + travel {money(travel)})")
    elif diff < -TOLERANCE:
        codes.append("AMOUNT_BELOW_EXPECTED")
        messages.append(f"Invoice {money(dec(amount))} {cur} is {money(-diff)} {cur} below the expected {money(total)} {cur}")
    if travel_amount is not None and dec(travel_amount) > travel + TOLERANCE:
        codes.append("TRAVEL_ABOVE_ALLOWED")
        messages.append(f"Travel part {money(dec(travel_amount))} {cur} is above the allowed {money(travel)} {cur} "
                        f"(surcharge per day {money(unit_travel)}, at most the cap, for {approved_travel_days:g} travel days)")
    if invoice_days is not None and abs(dec(invoice_days) - dec(approved_days)) > TOLERANCE:
        codes.append("DAYS_MISMATCH")
        messages.append(f"Invoice has {invoice_days:g} days, approved are {approved_days:g} days")
    return InvoiceCheck(status="DIFFERENCE" if codes else "MATCH", expected_daily=money(daily), expected_travel=money(travel),
                        expected_total=money(total), difference=money(diff), codes=codes, messages=messages)


@dataclass
class BudgetUse:
    budget: float
    approved_days: float
    approved_amount: float
    use_percent: float
    invoiced_amount: float  # invoiced without the travel part (if known), comparable with the budget
    invoiced_percent: float
    pending_days: float
    remaining: float
    warning: str | None  # None, WARNING_80 or EXCEEDED


def budget_use(*, budget: float, daily_rate: float, approved_days: float, pending_days: float, invoiced_amount: float) -> BudgetUse:
    approved_amount = dec(approved_days) * dec(daily_rate)
    b = dec(budget)
    use = (approved_amount / b * 100) if b > 0 else Decimal(0)
    inv = (dec(invoiced_amount) / b * 100) if b > 0 else Decimal(0)
    worst = max(use, inv)
    warning = "EXCEEDED" if worst > 100 else "WARNING_80" if worst >= WARNING_PERCENT else None
    return BudgetUse(budget=money(b), approved_days=float(approved_days), approved_amount=money(approved_amount),
                     use_percent=float(use.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)), invoiced_amount=money(dec(invoiced_amount)),
                     invoiced_percent=float(inv.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)), pending_days=float(pending_days),
                     remaining=money(b - approved_amount), warning=warning)
