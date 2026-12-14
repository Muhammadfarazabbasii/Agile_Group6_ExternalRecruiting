"""Data shapes for external expert requests (US-06).

The field names are camelCase (requestId, roleId, startDate ...), as in the interface draft that we gave to Groups 1, 3
and 7. Our own Sprint 1 endpoints use snake_case. Snake_case names are accepted on input too, the answer is camelCase.
"""
from datetime import date, datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

Seniority = Literal["JUNIOR", "SENIOR", "EXPERT"]
RequestSource = Literal["MANUAL", "GROUP1_VACANCY", "GROUP3_CAPACITY_GAP"]
RequestStatus = Literal["DRAFT", "APPROVED", "REJECTED", "SENT", "ORDERED", "CANCELLED"]

CAMEL = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class RequestCreate(BaseModel):
    """What the Hiring Manager screen, Group 1 (vacancy) and Group 3 (capacity gap) send."""

    model_config = CAMEL

    source: RequestSource = "MANUAL"
    source_reference: str | None = Field(
        default=None, max_length=100,
        description="vacancyId (Group 1) or capacity-gap ID (Group 3). Mandatory unless the source is MANUAL.",
    )
    role_id: str = Field(min_length=1, max_length=64, description="Role ID from GET /api/catalogue")
    seniority_level: Seniority
    start_date: date
    end_date: date
    volume_person_days: float = Field(gt=0, le=100000, description="Total working days needed (person-days)")
    response_deadline: date = Field(description="Last day for suppliers to send offers. Must be before startDate.")
    fte: float | None = Field(default=None, gt=0, le=1, description="Optional. Share of a full-time position, e.g. 0.5")
    team: str | None = Field(
        default=None, max_length=100,
        validation_alias=AliasChoices("team", "teamId", "team_id"),
        description="Team of the requester. Group 3 sends its teamId here (answer shows it as `team` and as `teamId`).",
    )
    hiring_manager: str | None = Field(default=None, max_length=100)
    required_skills: list[str] = Field(default_factory=list, max_length=30)
    department_id: str | None = Field(default=None, max_length=64)
    onsite: bool = False

    @field_validator("source_reference", "team", "hiring_manager", "department_id")
    @classmethod
    def blank_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("role_id")
    @classmethod
    def role_id_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("roleId is mandatory")
        return value

    @field_validator("required_skills")
    @classmethod
    def clean_skills(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for skill in values:
            skill = skill.strip()
            if not skill:
                continue
            if len(skill) > 50:
                raise ValueError("a skill can have at most 50 characters")
            if skill.lower() not in (c.lower() for c in cleaned):
                cleaned.append(skill)
        return cleaned

    @model_validator(mode="after")
    def rules(self):
        if self.end_date <= self.start_date:
            raise ValueError("endDate must be after startDate")
        if self.response_deadline >= self.start_date:
            raise ValueError("responseDeadline must be before startDate")
        if self.source != "MANUAL" and not self.source_reference:
            raise ValueError("sourceReference is mandatory when the source is not MANUAL")
        return self


class DispatchOut(BaseModel):
    """US-07: a supplier that received the request, with the contract version valid when it was sent."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)

    supplier_id: str
    supplier_name: str
    contract_reference: str
    contract_version_id: str
    contract_version_number: int
    max_daily_rate: float
    currency: str
    sent_at: datetime


class RequestOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)

    request_id: str
    status: RequestStatus
    source: RequestSource
    source_reference: str | None
    role_id: str
    role_name: str
    category_name: str
    seniority_level: Seniority
    start_date: date
    end_date: date
    volume_person_days: float
    response_deadline: date
    fte: float | None
    team: str | None
    team_id: str | None = None
    hiring_manager: str | None
    required_skills: list[str]
    department_id: str | None
    onsite: bool
    contract_id: str | None
    rejection_reason: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime
    approved_by: str | None = None
    approved_at: datetime | None = None
    sent_by: str | None = None
    sent_at: datetime | None = None
    dispatches: list[DispatchOut] = []


# ---------- maximum daily rate shown while the Hiring Manager fills in the form ----------

class SupplierRateOut(BaseModel):
    supplier_id: str
    supplier_name: str
    contract_reference: str
    version_number: int
    max_daily_rate: float
    currency: str


class SupplierNoRateOut(BaseModel):
    supplier_id: str
    supplier_name: str
    reason: str


class RateOverviewOut(BaseModel):
    """The maximum daily rate of the ACTIVE contract version for one role and level, per supplier that can receive requests.
    `lowest` and `highest` are over the suppliers that have a rate. null if no supplier has one."""

    role_id: str
    seniority: Seniority
    currency: str
    lowest: float | None
    highest: float | None
    rates: list[SupplierRateOut]
    not_allowed: list[SupplierNoRateOut]
