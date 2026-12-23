"""US-12: data shapes for timesheets, invoices and the billing view of an order (camelCase)."""
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from .schemas_orders import OrderOut

CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


def _money_objects(data: Any, keys: tuple[str, ...]) -> Any:
    """Group 7 style: amount as {amount, currency}. The currency must be the same everywhere."""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    for key in keys:
        value = data.get(key)
        if isinstance(value, dict):
            data[key] = value.get("amount")
            cur = value.get("currency")
            if cur is not None:
                if data.get("currency") not in (None, cur):
                    raise ValueError("all amounts must have the same currency")
                data["currency"] = cur
    return data


class TimesheetIn(BaseModel):
    model_config = CAMEL

    id: str = Field(min_length=1, max_length=100, description="Timesheet ID of Group 7. Sending it again changes nothing.")
    order_id: str | None = Field(default=None, max_length=64, description="Our orderId (from the OfferAwarded event). Or requestId")
    request_id: str | None = Field(default=None, max_length=64)
    supplier_id: str | None = Field(default=None, max_length=64)
    expert_id: str | None = Field(default=None, max_length=100)
    period_start: date
    period_end: date
    days: float = Field(gt=0, le=366, description="Worked days in the period")
    travel_days: float | None = Field(default=None, ge=0, le=366, description="Days with a travel surcharge. Default: all days if the request is onsite, else 0")
    note: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, description="If sent it must be `submitted`")

    @model_validator(mode="after")
    def order_reference(self):
        if not (self.order_id or self.request_id):
            raise ValueError("orderId (or requestId) is required")
        return self


class InvoiceIn(BaseModel):
    model_config = CAMEL

    id: str = Field(min_length=1, max_length=100, description="Invoice ID of Group 7. Sending it again changes nothing.")
    order_id: str | None = Field(default=None, max_length=64)
    request_id: str | None = Field(default=None, max_length=64)
    supplier_id: str | None = Field(default=None, max_length=64)
    invoice_number: str = Field(min_length=1, max_length=100)
    invoice_date: date
    period_start: date | None = None
    period_end: date | None = None
    amount: float = Field(gt=0, lt=100_000_000, description="Total net amount")
    currency: str = Field(min_length=3, max_length=3)
    travel_amount: float | None = Field(default=None, ge=0, lt=100_000_000, description="Part of the amount for travel, if known")
    days: float | None = Field(default=None, ge=0, le=100000, description="Invoiced days, if known")

    @model_validator(mode="before")
    @classmethod
    def money_objects(cls, data: Any) -> Any:
        return _money_objects(data, ("amount", "travelAmount", "travel_amount"))

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def valid(self):
        if not (self.order_id or self.request_id):
            raise ValueError("orderId (or requestId) is required")
        if bool(self.period_start) != bool(self.period_end) or (self.period_start and self.period_start > self.period_end):
            raise ValueError("periodStart and periodEnd must both be set, start not after end")
        if self.travel_amount is not None and self.travel_amount > self.amount:
            raise ValueError("travelAmount cannot be higher than amount")
        return self


class DecisionIn(BaseModel):
    model_config = CAMEL

    comment: str | None = Field(default=None, max_length=2000, description="Mandatory for a rejection (at least 10 characters)")


class TimesheetOut(BaseModel):
    model_config = CAMEL

    timesheet_id: str
    external_timesheet_id: str
    order_id: str
    supplier_id: str
    expert_id: str
    period_start: date
    period_end: date
    days: float
    travel_days: float
    amount: float  # days x daily rate of the order
    currency: str
    note: str | None
    status: str  # SUBMITTED, APPROVED, REJECTED
    decision_comment: str | None
    decided_by: str | None
    decided_at: datetime | None
    received_at: datetime


class InvoiceCheckOut(BaseModel):
    model_config = CAMEL

    status: str  # MATCH or DIFFERENCE
    approved_days: float
    approved_travel_days: float
    expected_daily: float
    expected_travel: float
    expected_total: float
    difference: float
    codes: list[str]
    messages: list[str]


class InvoiceOut(BaseModel):
    model_config = CAMEL

    invoice_id: str
    external_invoice_id: str
    order_id: str
    supplier_id: str
    invoice_number: str
    invoice_date: date
    period_start: date | None
    period_end: date | None
    amount: float
    travel_amount: float | None
    currency: str
    days: float | None
    received_at: datetime
    check: InvoiceCheckOut


class BudgetOut(BaseModel):
    model_config = CAMEL

    budget: float
    currency: str
    approved_days: float
    approved_amount: float
    use_percent: float
    invoiced_amount: float
    invoiced_percent: float
    pending_days: float
    remaining: float
    warning: str | None  # None, WARNING_80 (80 % or more used) or EXCEEDED (more than 100 %)
    warning_text: str | None


class BillingOut(BaseModel):
    model_config = CAMEL

    order: OrderOut
    budget: BudgetOut
    timesheets: list[TimesheetOut]
    invoices: list[InvoiceOut]
