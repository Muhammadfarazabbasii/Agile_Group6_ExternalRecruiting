"""US-07: approve or reject a request and send it to suitable suppliers.

Status flow: DRAFT -> APPROVED -> SENT, or DRAFT -> REJECTED. Only the Sourcing Manager does this.
A supplier can be chosen only if it can receive requests today (US-02), has an ACTIVE contract version, and that version
has a maximum daily rate for the role and level of the request (US-03/US-04). When the request is sent, the contract
version and rate of every chosen supplier are stored on the request. A SENT request cannot be changed any more.
"""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import EVENT_READER, User, require_event_access, require_hiring_manager, require_redeliver, require_sourcing_manager, require_staff
from ..contract_rules import current_contract, not_selectable_reason
from ..database import get_db
from ..events import deliver, publish
from ..group7_client import Group7Client, Group7Error, get_group7_client
from ..models import EventOutbox, ExternalRequest, RequestDispatch, RequestWorkflow, Supplier
from ..routers.requests import request_out
from ..schemas_requests import RequestOut

router = APIRouter(prefix="/api", tags=["Approve and send (US-07)"])
camel = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class RejectIn(BaseModel):
    model_config = camel
    reason: str = Field(min_length=1, max_length=500)


class SendIn(BaseModel):
    model_config = camel
    supplier_ids: list[str] = Field(min_length=1, max_length=100)


class RequestUpdate(BaseModel):
    """Fields a Hiring Manager may still change while the request is a DRAFT. Missing fields stay as they are."""

    model_config = camel
    start_date: date | None = None
    end_date: date | None = None
    volume_person_days: float | None = Field(default=None, gt=0, le=100000)
    response_deadline: date | None = None
    team: str | None = Field(default=None, max_length=100, validation_alias=AliasChoices("team", "teamId", "team_id"))
    hiring_manager: str | None = Field(default=None, max_length=100)
    department_id: str | None = Field(default=None, max_length=64)
    onsite: bool | None = None


class SuitabilityOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    supplier_id: str
    supplier_name: str
    selectable: bool
    reason: str | None = None
    contract_reference: str | None = None
    contract_version_id: str | None = None
    contract_version_number: int | None = None
    max_daily_rate: float | None = None
    currency: str | None = None


def get_or_404(db: Session, request_id: str) -> ExternalRequest:
    item = db.get(ExternalRequest, request_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return item


def check_supplier(supplier: Supplier, item: ExternalRequest, today: date) -> dict:
    """Is this supplier suitable for this request? Returns the answer with the reason or the version and rate to store."""
    base = {"supplier_id": supplier.id, "supplier_name": supplier.name, "selectable": False}
    reason = not_selectable_reason(supplier, today)
    if reason is not None:
        return {**base, "reason": reason}
    contract = current_contract(supplier, today)
    version = next((v for v in contract.versions if v.status == "ACTIVE"), None)
    if version is None:
        return {**base, "reason": "No ACTIVE contract version"}
    rate = next((r for r in version.rates if r.role_id == item.role_id and r.seniority_code == item.seniority_code), None)
    if rate is None:
        return {**base, "reason": "No maximum daily rate for this role and level"}
    return {**base, "selectable": True, "contract_reference": contract.reference, "contract_version_id": version.id,
            "contract_version_number": version.version_number, "max_daily_rate": rate.max_daily_rate, "currency": rate.currency}


def change_status(db: Session, item: ExternalRequest, new_status: str, user: User, extra: dict | None = None) -> None:
    """Moves the request on and publishes RequestStatusChanged to the group that sent it (Groups 1 and 3)."""
    old = item.status
    item.status = new_status
    receivers = {"GROUP1_VACANCY": ["group1"], "GROUP3_CAPACITY_GAP": ["group3"]}.get(item.source, [])
    publish(db, "RequestStatusChanged", item.id, receivers, {
        "source": item.source, "sourceReference": item.source_reference,
        "status": new_status, "previousStatus": old,
        # what Group 3 needs for its capacity outlook
        "teamId": item.team, "startDate": item.start_date.isoformat(), "endDate": item.end_date.isoformat(),
        "fte": item.fte, **(extra or {})})


@router.patch("/requests/{request_id}", response_model=RequestOut, response_model_by_alias=True)
def update_request(request_id: str, body: RequestUpdate, user: User = Depends(require_hiring_manager), db: Session = Depends(get_db)):
    """Change a DRAFT request. Once it is APPROVED, REJECTED or SENT it cannot be edited any more (409)."""
    item = get_or_404(db, request_id)
    if item.status != "DRAFT":
        raise HTTPException(status_code=409, detail=f"A request cannot be edited any more once it is {item.status}")
    changes = body.model_dump(exclude_unset=True)
    start = changes.get("start_date", item.start_date)
    end = changes.get("end_date", item.end_date)
    deadline = changes.get("response_deadline", item.response_deadline)
    if end <= start:
        raise HTTPException(status_code=422, detail="endDate must be after startDate")
    if deadline >= start:
        raise HTTPException(status_code=422, detail="responseDeadline must be before startDate")
    for field, value in changes.items():
        setattr(item, field, value)
    log(db, user, "request", item.id, "UPDATE", "changed: " + ", ".join(sorted(changes)))
    db.commit()
    db.refresh(item)
    return request_out(item)


@router.post("/requests/{request_id}/approve", response_model=RequestOut, response_model_by_alias=True)
def approve_request(request_id: str, user: User = Depends(require_sourcing_manager), db: Session = Depends(get_db)):
    """DRAFT -> APPROVED. 409 if the request is in any other status."""
    item = get_or_404(db, request_id)
    if item.status != "DRAFT":
        raise HTTPException(status_code=409, detail=f"Only a DRAFT request can be approved. This one is {item.status}")
    if item.workflow is None:
        item.workflow = RequestWorkflow()
    item.workflow.approved_by = user.name
    item.workflow.approved_at = datetime.now(timezone.utc)
    change_status(db, item, "APPROVED", user)
    log(db, user, "request", item.id, "APPROVE", "status DRAFT -> APPROVED")
    db.commit()
    db.refresh(item)
    return request_out(item)


@router.post("/requests/{request_id}/reject", response_model=RequestOut, response_model_by_alias=True)
def reject_request(request_id: str, body: RejectIn, user: User = Depends(require_sourcing_manager), db: Session = Depends(get_db)):
    """DRAFT -> REJECTED with a reason. 409 if the request is in any other status."""
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A reason is required")
    item = get_or_404(db, request_id)
    if item.status != "DRAFT":
        raise HTTPException(status_code=409, detail=f"Only a DRAFT request can be rejected. This one is {item.status}")
    item.rejection_reason = reason
    change_status(db, item, "REJECTED", user, {"reason": reason})
    log(db, user, "request", item.id, "REJECT", f"status DRAFT -> REJECTED, reason: {reason}")
    db.commit()
    db.refresh(item)
    return request_out(item)


@router.get("/requests/{request_id}/suppliers", response_model=list[SuitabilityOut], response_model_by_alias=True,
            dependencies=[Depends(require_staff)])
def supplier_suitability(request_id: str, db: Session = Depends(get_db)):
    """All suppliers with the answer whether they can get this request. Suitable first, then by name.
    For a SENT request this shows today's situation, the versions actually used are in `dispatches` of the request."""
    item = get_or_404(db, request_id)
    today = date.today()
    answers = [check_supplier(s, item, today) for s in db.scalars(select(Supplier).order_by(Supplier.name)).all()]
    return sorted(answers, key=lambda a: (not a["selectable"], a["supplier_name"].lower()))


@router.post("/requests/{request_id}/send", response_model=RequestOut, response_model_by_alias=True)
def send_request(
    request_id: str,
    body: SendIn,
    user: User = Depends(require_sourcing_manager),
    client: Group7Client = Depends(get_group7_client),
    db: Session = Depends(get_db),
):
    """APPROVED -> SENT. All chosen suppliers must be suitable (422 lists the reasons). The contract version and rate of each
    supplier are stored. Then Group 7 gets the request (POST /sourcing-requests, once per supplier) and the events RequestSent
    and RequestSentKpi are published. If Group 7 does not accept, nothing is stored and the request stays APPROVED (502)."""
    item = get_or_404(db, request_id)
    if item.status != "APPROVED":
        raise HTTPException(status_code=409, detail=f"Only an APPROVED request can be sent. This one is {item.status}")
    today = date.today()
    chosen, problems = [], []
    for supplier_id in dict.fromkeys(body.supplier_ids):  # no duplicates, order kept
        supplier = db.get(Supplier, supplier_id)
        if supplier is None:
            problems.append(f"{supplier_id}: supplier not found")
            continue
        answer = check_supplier(supplier, item, today)
        if answer["selectable"]:
            chosen.append(answer)
        else:
            problems.append(f"{supplier.name}: {answer['reason']}")
    if problems:
        raise HTTPException(status_code=422, detail="These suppliers cannot get the request: " + "; ".join(problems))

    for answer in chosen:
        payload = {
            "id": item.id, "contractId": answer["contract_reference"], "contractVersionId": answer["contract_version_id"],
            "supplierId": answer["supplier_id"], "roleId": item.role_id, "seniority": item.seniority_code,
            "skills": list(item.required_skills or []), "startDate": item.start_date.isoformat(),
            "endDate": item.end_date.isoformat(),
            # Group 7 contract 0.3.0: responseDeadline is a date-time (our deadline is a date: the end of that day, UTC),
            # maxDailyRate is a Money object {amount, currency}
            "responseDeadline": f"{item.response_deadline.isoformat()}T23:59:59Z",
            "volumePersonDays": item.volume_person_days, "onsite": item.onsite, "departmentId": item.department_id,
            "maxDailyRate": {"amount": answer["max_daily_rate"], "currency": answer["currency"]}, "status": "open",
        }
        try:
            client.send_sourcing_request(payload)
        except Group7Error as e:
            db.rollback()
            raise HTTPException(status_code=502, detail=f"{e}. Nothing was sent, the request is still APPROVED")

    now = datetime.now(timezone.utc)
    for answer in chosen:
        item.dispatches.append(RequestDispatch(
            supplier_id=answer["supplier_id"], supplier_name=answer["supplier_name"],
            contract_reference=answer["contract_reference"], contract_version_id=answer["contract_version_id"],
            contract_version_number=answer["contract_version_number"], max_daily_rate=answer["max_daily_rate"],
            currency=answer["currency"], sent_at=now))
    if item.workflow is None:
        item.workflow = RequestWorkflow()
    item.workflow.sent_by = user.name
    item.workflow.sent_at = now
    change_status(db, item, "SENT", user)
    suppliers = [{"supplierId": a["supplier_id"], "contractId": a["contract_reference"],
                  "contractVersionId": a["contract_version_id"], "contractVersionNumber": a["contract_version_number"],
                  "maxDailyRate": a["max_daily_rate"], "currency": a["currency"]} for a in chosen]
    publish(db, "RequestSent", item.id, ["group7"], {
        "source": item.source, "sourceReference": item.source_reference, "roleId": item.role_id,
        "seniority": item.seniority_code, "startDate": item.start_date.isoformat(), "endDate": item.end_date.isoformat(),
        "responseDeadline": item.response_deadline.isoformat(), "suppliers": suppliers})
    created = item.created_at if item.created_at.tzinfo else item.created_at.replace(tzinfo=timezone.utc)
    publish(db, "RequestSentKpi", item.id, ["group5"], {
        "roleId": item.role_id, "seniority": item.seniority_code, "departmentId": item.department_id,
        "source": item.source, "supplierCount": len(chosen), "createdAt": created.isoformat(),
        "sentAt": now.isoformat(), "secondsFromCreationToSending": int((now - created).total_seconds())})
    log(db, user, "request", item.id, "SEND",
        "status APPROVED -> SENT, suppliers: " + ", ".join(f"{a['supplier_name']} (contract {a['contract_reference']} "
        f"v{a['contract_version_number']}, max {a['max_daily_rate']:g} {a['currency']})" for a in chosen))
    db.commit()
    db.refresh(item)
    return request_out(item)


@router.get("/events")
def list_events(
    after_id: int = Query(default=0, description="Only events with a larger id (oldest first). Store the last id you processed."),
    event_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_event_access),
    db: Session = Depends(get_db),
):
    """The events we published. For receivers that poll instead of getting a webhook. `delivery` says whether a webhook call
    was made. A key with the role EVENT_READER (Groups 2, 3, 4) sees only the events that were sent to its own group."""
    query = select(EventOutbox).where(EventOutbox.id > after_id).order_by(EventOutbox.id)
    if event_type:
        query = query.where(EventOutbox.event_type == event_type)
    rows = []
    for e in db.scalars(query):
        if user.role == EVENT_READER and user.name not in (e.delivery or {}):
            continue
        rows.append({"id": e.id, "delivery": e.delivery, **e.payload})
        if len(rows) >= limit:
            break
    return rows


@router.post("/events/{event_id}/redeliver")
def redeliver_event(event_id: int, receiver: str | None = Query(default=None, description="Only this group, for example group2"),
                    user: User = Depends(require_redeliver), db: Session = Depends(get_db)):
    """A webhook call failed (`delivery` says `failed: ...`): send the same event again. The payload and the header
    Idempotency-Key are the same as the first time, so a receiver that already has the event can ignore it."""
    row = db.get(EventOutbox, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    delivery = dict(row.delivery or {})
    for name in ([receiver] if receiver else list(delivery)):
        if name not in delivery:
            raise HTTPException(status_code=422, detail=f"{name} is not a receiver of this event")
        if delivery[name].startswith("failed"):
            delivery[name] = deliver(name, row.payload)
    row.delivery = delivery
    log(db, user, "event", str(row.id), "REDELIVER", f"{row.event_type}: {delivery}")
    db.commit()
    return {"id": row.id, "eventId": row.event_id, "delivery": row.delivery}
