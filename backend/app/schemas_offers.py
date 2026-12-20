"""Data shapes for offers (US-08). Input follows the Offer of Group 7 (camelCase, money as {amount, currency}),
flat numbers with a `currency` field are accepted too. The answer is camelCase."""
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


Availability = Literal["available", "proposed", "assigned"]


class ExpertIn(BaseModel):
    """US-09: the expert profile inside the offer (sent by Group 7). Everything is optional, unknown fields are ignored."""

    model_config = CAMEL

    pseudonym_id: str | None = Field(default=None, max_length=100, description="Stable ID without a name, for example ext-7f3a9c")
    display_name: str | None = Field(default=None, max_length=200, description="Name for display. Only if Group 7 may share it")
    role_id: str | None = Field(default=None, max_length=64)
    seniority: Literal["JUNIOR", "SENIOR", "EXPERT"] | None = None
    skills: list[str] = Field(default_factory=list, max_length=30)
    availability: Availability | None = None
    available_from: date | None = None

    @field_validator("skills")
    @classmethod
    def skills_clean(cls, v: list[str]) -> list[str]:
        return [x.strip()[:50] for x in v if isinstance(x, str) and x.strip()]


class OfferIn(BaseModel):
    model_config = CAMEL

    id: str = Field(min_length=1, max_length=100, description="Offer ID of Group 7, for example off-311. Sending it again changes nothing.")
    request_id: str = Field(min_length=1, max_length=64, description="Our requestId (the `id` we sent in the sourcing request)")
    supplier_id: str = Field(min_length=1, max_length=64)
    expert_id: str = Field(min_length=1, max_length=100)
    daily_rate: float = Field(gt=0, lt=1_000_000)
    currency: str = Field(min_length=3, max_length=3)
    travel_surcharge: float | None = Field(default=None, ge=0, lt=1_000_000)
    submitted_at: datetime | None = None
    status: str | None = Field(default=None, description="If sent, it must be `submitted`. A draft is not an offer yet.")
    expert: ExpertIn | None = Field(default=None, description="US-09: the expert profile, shown in the comparison")

    @model_validator(mode="before")
    @classmethod
    def money_objects(cls, data: Any) -> Any:
        """Group 7 sends dailyRate and travelSurcharge as {amount, currency}."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for key in ("dailyRate", "daily_rate", "travelSurcharge", "travel_surcharge"):
            value = data.get(key)
            if isinstance(value, dict):
                data[key] = value.get("amount")
                cur = value.get("currency")
                if cur is not None:
                    if data.get("currency") not in (None, cur):
                        raise ValueError("dailyRate and travelSurcharge must have the same currency")
                    data["currency"] = cur
        return data

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("id", "request_id", "supplier_id", "expert_id")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v.strip()


class ExpertOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    pseudonym_id: str | None
    display_name: str | None
    role_id: str | None
    seniority: str | None
    skills: list[str]
    availability: str | None
    available_from: date | None


class SelectionOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    selected_by: str
    selected_at: datetime
    reason: str


class SelectIn(BaseModel):
    model_config = CAMEL

    reason: str | None = Field(default=None, max_length=2000, description="Mandatory, at least 10 characters")


class OfferOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)

    offer_id: str
    external_offer_id: str
    request_id: str
    supplier_id: str
    supplier_name: str
    expert_id: str
    daily_rate: float
    currency: str
    travel_surcharge: float | None
    submitted_at: datetime | None
    received_at: datetime
    received_by: str
    compliance: str
    reason: str
    reason_codes: list[str]
    awardable: bool
    contract_version_number: int
    max_daily_rate: float | None
    travel_surcharge_cap: float | None
    # US-09
    role_name: str
    seniority_level: str
    status: str  # SUBMITTED, SELECTED, AWARDED or REJECTED (US-10)
    decided_at: datetime | None = None
    decision_reason: str | None = None
    selectable: bool  # COMPLIANT and no offer of this request is selected yet
    expert: ExpertOut | None
    distance_to_max_rate: float | None  # maximum daily rate minus the offered rate (0 = exactly at the limit)
    distance_to_max_rate_percent: float | None
    distance_to_travel_cap: float | None  # surcharge cap minus the offered surcharge (no surcharge = 0)
    selection: SelectionOut | None
