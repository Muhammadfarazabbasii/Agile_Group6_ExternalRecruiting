"""US-10: answers of the award and order endpoints (camelCase)."""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .schemas_offers import OfferOut

CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class AwardIn(BaseModel):
    model_config = CAMEL

    note: str | None = Field(default=None, max_length=2000, description="Optional note, stored on the order")


class OrderExpert(BaseModel):
    model_config = CAMEL

    expert_id: str
    pseudonym_id: str | None
    display_name: str | None


class OrderOut(BaseModel):
    model_config = CAMEL

    order_id: str
    order_number: str
    status: str  # ORDERED
    request_id: str
    offer_id: str
    external_offer_id: str
    supplier_id: str
    supplier_name: str
    expert: OrderExpert
    role_id: str
    role_name: str
    seniority_level: str
    daily_rate: float
    currency: str
    travel_surcharge: float | None
    start_date: date
    end_date: date
    volume_person_days: float
    budget: float
    budget_basis: str
    contract_reference: str | None
    contract_version_number: int
    department_id: str | None
    note: str | None
    created_by: str
    created_at: datetime


class DecisionOut(BaseModel):
    model_config = CAMEL

    offer_id: str
    external_offer_id: str
    supplier_name: str
    decision: str  # AWARDED or REJECTED


class AwardOut(BaseModel):
    model_config = CAMEL

    order: OrderOut
    decisions: list[DecisionOut]


class AwardPreview(BaseModel):
    model_config = CAMEL

    request_id: str
    role_name: str
    seniority_level: str
    start_date: date
    end_date: date
    volume_person_days: float
    can_award: bool
    blocked_code: str | None  # NO_SELECTED_OFFER, ALREADY_AWARDED, REQUEST_NOT_SENT
    blocked_message: str | None
    selected_offer: OfferOut | None
    other_offers: list[OfferOut]
    budget: float | None
    currency: str | None
    budget_basis: str
    order: OrderOut | None


class OverviewItem(BaseModel):
    model_config = CAMEL

    request_id: str
    role_name: str
    seniority_level: str
    supplier_name: str | None = None
    expert_label: str | None = None
    daily_rate: float | None = None
    currency: str | None = None
    budget: float | None = None
    offers: int = 0
    selected_at: datetime | None = None


class Overview(BaseModel):
    model_config = CAMEL

    awaiting_award: list[OverviewItem]
    awaiting_selection: list[OverviewItem]
    orders: list[OrderOut]
    order_count: int
    total_budget: dict[str, float]  # per currency
    timesheets_pending: int = 0  # US-12: submitted timesheets that wait for the Contract Manager
    invoice_differences: int = 0  # US-12: invoices that differ from the approved days and rates
    budget_warnings: int = 0  # US-12: orders with 80 % or more of the budget used


class ExtendIn(BaseModel):
    model_config = CAMEL

    new_end_date: date
    additional_person_days: float | None = Field(default=None, gt=0, le=100000, description="Optional: person-days of the extension. The budget is calculated again")
    reason: str | None = Field(default=None, max_length=2000)


class CancelIn(BaseModel):
    model_config = CAMEL

    reason: str | None = Field(default=None, max_length=2000, description="Mandatory, at least 10 characters")
    last_day: date | None = Field(default=None, description="Early termination: the last working day. Without it the whole order is cancelled")


class HandoverOut(BaseModel):
    model_config = CAMEL

    kind: str  # SELECTED, CHANGED, CANCELLED
    event_type: str
    sequence: int
    event_id: str
    idempotency_key: str
    created_at: datetime
    changed_by: str
    reason: str | None
    previous_end_date: date | None
    new_end_date: date | None
    additional_person_days: float | None
    last_day: date | None
    delivery: dict[str, str]
