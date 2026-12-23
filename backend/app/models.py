"""Database tables for US-01 (from our ERD): seniority_level, role_category, role, audit_log."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SeniorityLevel(Base):
    __tablename__ = "seniority_level"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)  # JUNIOR / SENIOR / EXPERT
    label: Mapped[str] = mapped_column(String(50))
    sort_order: Mapped[int] = mapped_column(Integer)


class RoleCategory(Base):
    __tablename__ = "role_category"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    roles: Mapped[list["Role"]] = relationship(back_populates="category")


class Role(Base):
    __tablename__ = "role"
    __table_args__ = (UniqueConstraint("category_id", "name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    category_id: Mapped[str] = mapped_column(ForeignKey("role_category.id"))
    name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    category: Mapped[RoleCategory] = relationship(back_populates="roles")
    skills: Mapped[list["RoleSkill"]] = relationship(
        back_populates="role", cascade="all, delete-orphan", order_by="RoleSkill.name"
    )


class RoleSkill(Base):
    """A skill a Hiring Manager can pick for a role in a request (US-06). Group 6 maintains the list per role."""

    __tablename__ = "role_skill"
    __table_args__ = (UniqueConstraint("role_id", "name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    role_id: Mapped[str] = mapped_column(ForeignKey("role.id"))
    name: Mapped[str] = mapped_column(String(50))

    role: Mapped[Role] = relationship(back_populates="skills")


class AuditLog(Base):
    """Who changed what and when (acceptance criterion: audit trail)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    actor: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str] = mapped_column(Text, default="")


class Supplier(Base):
    """US-02: pre-selected supplier. `id` is the shared supplierId used with Group 7.

    Group 7 uses short text IDs such as `sup-01`, so the ID is text (up to 64 characters), not only a UUID.
    If we create a supplier ourselves, the ID is a generated UUID.
    """

    __tablename__ = "supplier"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    contracts: Mapped[list["FrameworkContract"]] = relationship(
        back_populates="supplier", order_by="FrameworkContract.valid_from.desc()"
    )


class FrameworkContract(Base):
    """US-02: master agreement of a supplier.

    `reference` is the contract ID that we share with Group 7 (for example `fc-2027`). Several suppliers can sign the
    same framework contract, so the reference is unique per supplier, not for the whole table.
    `base_status` is what a person set: DRAFT, ACTIVE or TERMINATED.
    The status shown to users (ACTIVE, SCHEDULED, EXPIRED ...) is calculated from the dates,
    see contract_rules.py, so expired contracts show as expired without any job.
    """

    __tablename__ = "framework_contract"
    __table_args__ = (UniqueConstraint("supplier_id", "reference"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.id"))
    reference: Mapped[str] = mapped_column(String(100))
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date] = mapped_column(Date)
    base_status: Mapped[str] = mapped_column(String(20), default="DRAFT")

    supplier: Mapped[Supplier] = relationship(back_populates="contracts")
    versions: Mapped[list["ContractVersion"]] = relationship(
        back_populates="contract", order_by="ContractVersion.version_number"
    )


class ContractVersion(Base):
    """US-03: one negotiation round of a framework contract, with the price limits agreed in that round.

    `status` is DRAFT, IN_NEGOTIATION, ACTIVE or SUPERSEDED. The moves between them are in version_rules.py.
    The partial unique index allows at most one ACTIVE version per framework contract. The database enforces it,
    not only the code.
    """

    __tablename__ = "contract_version"
    __table_args__ = (
        UniqueConstraint("framework_contract_id", "version_number"),
        Index(
            "uq_one_active_version_per_contract",
            "framework_contract_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    framework_contract_id: Mapped[str] = mapped_column(ForeignKey("framework_contract.id"))
    version_number: Mapped[int] = mapped_column(Integer)
    version_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    travel_surcharge_cap: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)

    contract: Mapped[FrameworkContract] = relationship(back_populates="versions")
    rates: Mapped[list["ContractRate"]] = relationship(
        back_populates="version", cascade="all, delete-orphan", order_by="ContractRate.id"
    )


class ContractRate(Base):
    """US-03/US-04: maximum daily rate for one role and seniority level within one contract version.

    Exactly one rate per (version, role, seniority level): the unique constraint enforces it. A role and level without
    a rate is not allowed for the supplier. Currency has no default, so it must always be given (US-04).
    """

    __tablename__ = "contract_rate"
    __table_args__ = (UniqueConstraint("contract_version_id", "role_id", "seniority_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contract_version_id: Mapped[str] = mapped_column(ForeignKey("contract_version.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("role.id"))
    seniority_code: Mapped[str] = mapped_column(ForeignKey("seniority_level.code"))
    max_daily_rate: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    currency: Mapped[str] = mapped_column(String(3))

    version: Mapped[ContractVersion] = relationship(back_populates="rates")
    role: Mapped[Role] = relationship()


class ExternalRequest(Base):
    """US-06: a request for an external expert (role, level, period, volume, deadline). Created as DRAFT.

    `source` says where it came from: MANUAL (our Hiring Manager), GROUP1_VACANCY or GROUP3_CAPACITY_GAP (intake by API).
    For the two group sources `source_reference` is the vacancy ID or capacity-gap ID. The same source and reference can
    exist only once (the database enforces it), so a repeated call from Group 1 or 3 never creates a second request.
    MANUAL requests have no reference (NULL), and NULLs do not collide in the unique constraint.
    The status moves on in US-07 (APPROVED, REJECTED, SENT) and US-10 (ORDERED).
    """

    __tablename__ = "external_request"
    __table_args__ = (UniqueConstraint("source", "source_reference"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(30), default="MANUAL")
    source_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("role.id"))
    seniority_code: Mapped[str] = mapped_column(ForeignKey("seniority_level.code"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    volume_person_days: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    fte: Mapped[float | None] = mapped_column(Numeric(4, 2, asdecimal=False), nullable=True)
    team: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hiring_manager: Mapped[str | None] = mapped_column(String(100), nullable=True)
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    department_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    onsite: Mapped[bool] = mapped_column(Boolean, default=False)
    response_deadline: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    contract_id: Mapped[str | None] = mapped_column(String(100), nullable=True)  # set when sent (US-07)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)  # set when rejected (US-07)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    role: Mapped[Role] = relationship()
    workflow: Mapped["RequestWorkflow | None"] = relationship(back_populates="request", uselist=False, cascade="all, delete-orphan")
    dispatches: Mapped[list["RequestDispatch"]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="RequestDispatch.supplier_name"
    )


class RequestWorkflow(Base):
    """US-07: who approved and who sent a request, and when. One row per request, created at the first approval.
    A separate table, so the existing table external_request needs no new columns (the cloud database has no migrations)."""

    __tablename__ = "request_workflow"

    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"), primary_key=True)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    request: Mapped[ExternalRequest] = relationship(back_populates="workflow")


class RequestDispatch(Base):
    """US-07: one supplier that received the request. Stores the contract version that was ACTIVE at the time of sending
    (and its rate), so it can still be seen later when the contract moves on to a new version."""

    __tablename__ = "request_dispatch"
    __table_args__ = (UniqueConstraint("request_id", "supplier_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.id"))
    supplier_name: Mapped[str] = mapped_column(String(200))
    contract_reference: Mapped[str] = mapped_column(String(100))
    contract_version_id: Mapped[str] = mapped_column(ForeignKey("contract_version.id"))
    contract_version_number: Mapped[int] = mapped_column(Integer)
    max_daily_rate: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    currency: Mapped[str] = mapped_column(String(3))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    request: Mapped[ExternalRequest] = relationship(back_populates="dispatches")


class SupplierOffer(Base):
    """US-08: an offer of a supplier (from Group 7) for a sent request, with the result of the price check.

    The check uses the contract version that was pinned when the request was sent (RequestDispatch). `compliance` is
    COMPLIANT or NON_COMPLIANT, `reason` says why in plain words. Only a new table, so the cloud database needs no change
    of existing tables."""

    __tablename__ = "supplier_offer"
    __table_args__ = (UniqueConstraint("external_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    external_id: Mapped[str] = mapped_column(String(100))  # the offer ID of Group 7, for example off-311
    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"))
    supplier_id: Mapped[str] = mapped_column(ForeignKey("supplier.id"))
    supplier_name: Mapped[str] = mapped_column(String(200))
    expert_id: Mapped[str] = mapped_column(String(100))
    daily_rate: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    currency: Mapped[str] = mapped_column(String(3))
    travel_surcharge: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    received_by: Mapped[str] = mapped_column(String(100))
    # result of the check
    compliance: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")
    reason_codes: Mapped[str] = mapped_column(String(300), default="")
    contract_version_id: Mapped[str] = mapped_column(ForeignKey("contract_version.id"))
    contract_version_number: Mapped[int] = mapped_column(Integer)
    max_daily_rate: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)
    travel_cap: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)


class OfferExpert(Base):
    """US-09: the expert profile that Group 7 sends inside the offer (field `expert`). One row per offer. A new table, so the
    cloud database needs no change of existing tables. `display_name` is optional: Group 7 has not yet confirmed that the name
    may be shared, `pseudonym_id` is the stable ID without a name."""

    __tablename__ = "offer_expert"

    offer_id: Mapped[str] = mapped_column(ForeignKey("supplier_offer.id"), primary_key=True)
    pseudonym_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    seniority_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    availability: Mapped[str | None] = mapped_column(String(20), nullable=True)  # available, proposed, assigned
    available_from: Mapped[date | None] = mapped_column(Date, nullable=True)


class OfferSelection(Base):
    """US-09: the Hiring Manager selected this offer (status SELECTED) and gave a reason. `request_id` is unique: one
    selected offer per request (one request is one position)."""

    __tablename__ = "offer_selection"
    __table_args__ = (UniqueConstraint("request_id"),)

    offer_id: Mapped[str] = mapped_column(ForeignKey("supplier_offer.id"), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"))
    selected_by: Mapped[str] = mapped_column(String(100))
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    reason: Mapped[str] = mapped_column(Text)


class OfferDecision(Base):
    """US-10: the decision about an offer when the Contract Manager awards the request: AWARDED (the selected offer) or
    REJECTED (all other offers of the request). One row per offer. A new table, no change of `supplier_offer`."""

    __tablename__ = "offer_decision"

    offer_id: Mapped[str] = mapped_column(ForeignKey("supplier_offer.id"), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"))
    decision: Mapped[str] = mapped_column(String(10))  # AWARDED or REJECTED
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(String(100))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SupplierOrder(Base):
    """US-10: the order that is created when the selected offer is awarded. `request_id` and `offer_id` are unique, so a
    request can be awarded only once. Rate, period, budget and the contract version are copied here (pinned), so the order
    does not change when offers or contracts change later."""

    __tablename__ = "supplier_order"
    __table_args__ = (UniqueConstraint("request_id"), UniqueConstraint("offer_id"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    order_number: Mapped[str] = mapped_column(String(30), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="ORDERED")
    request_id: Mapped[str] = mapped_column(ForeignKey("external_request.id"))
    offer_id: Mapped[str] = mapped_column(ForeignKey("supplier_offer.id"))
    external_offer_id: Mapped[str] = mapped_column(String(100))
    supplier_id: Mapped[str] = mapped_column(String(36))
    supplier_name: Mapped[str] = mapped_column(String(200))
    expert_id: Mapped[str] = mapped_column(String(100))
    expert_pseudonym_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    expert_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role_id: Mapped[str] = mapped_column(String(64))
    role_name: Mapped[str] = mapped_column(String(200))
    seniority_code: Mapped[str] = mapped_column(String(20))
    daily_rate: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    currency: Mapped[str] = mapped_column(String(3))
    travel_surcharge: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    volume_person_days: Mapped[float] = mapped_column(Numeric(10, 2, asdecimal=False))
    budget: Mapped[float] = mapped_column(Numeric(14, 2, asdecimal=False))  # daily rate x person-days, without travel surcharge
    contract_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contract_version_id: Mapped[str] = mapped_column(String(36))
    contract_version_number: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class OrderHandover(Base):
    """US-11: every hand-over event of an order (SELECTED after the order is created, CHANGED after an extension, CANCELLED after
    a cancellation or termination). The unique keys are the guarantee that the same expert is never sent twice for the same
    order: SELECTED and CANCELLED exist once per order, CHANGED has a counting `sequence`. A new table, no change of old tables."""

    __tablename__ = "order_handover"
    __table_args__ = (UniqueConstraint("order_id", "kind", "sequence"), UniqueConstraint("idempotency_key"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("supplier_order.id"))
    kind: Mapped[str] = mapped_column(String(10))  # SELECTED, CHANGED, CANCELLED
    sequence: Mapped[int] = mapped_column(Integer, default=1)
    idempotency_key: Mapped[str] = mapped_column(String(120))  # order id : kind : sequence, also sent with the event
    event_id: Mapped[str] = mapped_column(String(36))
    changed_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    new_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    additional_person_days: Mapped[float | None] = mapped_column(Numeric(10, 2, asdecimal=False), nullable=True)
    last_day: Mapped[date | None] = mapped_column(Date, nullable=True)


class OrderTimesheet(Base):
    """US-12: a timesheet of Group 7 for one order (a period and the worked days). The Contract Manager approves or rejects it.
    `external_id` is the ID of Group 7, unique, so sending it again changes nothing. A new table."""

    __tablename__ = "order_timesheet"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    external_id: Mapped[str] = mapped_column(String(100), unique=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("supplier_order.id"))
    supplier_id: Mapped[str] = mapped_column(String(36))
    expert_id: Mapped[str] = mapped_column(String(100))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    days: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    travel_days: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False), default=0)  # days with a travel surcharge
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="SUBMITTED")  # SUBMITTED, APPROVED, REJECTED
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_by: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class OrderInvoice(Base):
    """US-12: an invoice of Group 7 for one order. The check against the approved days and the rates is calculated when it is
    read (so it follows later approvals), see billing_rules.py. A new table."""

    __tablename__ = "order_invoice"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    external_id: Mapped[str] = mapped_column(String(100), unique=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("supplier_order.id"))
    supplier_id: Mapped[str] = mapped_column(String(36))
    invoice_number: Mapped[str] = mapped_column(String(100))
    invoice_date: Mapped[date] = mapped_column(Date)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(14, 2, asdecimal=False))  # total net amount of the invoice
    travel_amount: Mapped[float | None] = mapped_column(Numeric(14, 2, asdecimal=False), nullable=True)  # part of it for travel
    currency: Mapped[str] = mapped_column(String(3))
    days: Mapped[float | None] = mapped_column(Numeric(8, 2, asdecimal=False), nullable=True)  # invoiced days, if Group 7 sends it
    received_by: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    check_reported: Mapped[str | None] = mapped_column(String(12), nullable=True)  # last check status that went to Group 5


class EventOutbox(Base):
    """US-07: events we publish (RequestStatusChanged, RequestSent, RequestSentKpi). Every event is stored here first, so
    nothing is lost; other groups can read them with GET /api/events. If a webhook address is set for the receiver, we also
    post the event there (`delivery` says how that went)."""

    __tablename__ = "event_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True, default=new_id)
    event_type: Mapped[str] = mapped_column(String(50))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    request_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[dict] = mapped_column(JSON)
    delivery: Mapped[dict] = mapped_column(JSON, default=dict)  # receiver -> "stored only", "delivered" or "failed: reason"
