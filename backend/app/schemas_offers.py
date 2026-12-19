"""Data shapes for offers (US-08). Input follows the Offer of Group 7 (camelCase, money as {amount, currency}),
flat numbers with a `currency` field are accepted too. The answer is camelCase."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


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
