"""US-06: Create External Expert Request.

The Hiring Manager (screen), Group 1 (unfilled vacancy) and Group 3 (capacity gap) create requests here.
A request is saved as DRAFT. Approving and sending it to suppliers is US-07.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import EVENT_READER, VIEWER, User, current_user, require_hiring_manager, require_staff
from ..contract_rules import current_contract, not_selectable_reason
from ..database import get_db
from ..models import ExternalRequest, Role, Supplier
from ..schemas_requests import (
    DispatchOut,
    RateOverviewOut,
    RequestCreate,
    RequestOut,
    RequestSource,
    RequestStatus,
    Seniority,
)

router = APIRouter(prefix="/api", tags=["Requests (US-06)"])


def request_out(item: ExternalRequest) -> RequestOut:
    return RequestOut(
        request_id=item.id,
        status=item.status,
        source=item.source,
        source_reference=item.source_reference,
        role_id=item.role_id,
        role_name=item.role.name,
        category_name=item.role.category.name,
        seniority_level=item.seniority_code,
        start_date=item.start_date,
        end_date=item.end_date,
        volume_person_days=item.volume_person_days,
        response_deadline=item.response_deadline,
        fte=item.fte,
        team=item.team,
        team_id=item.team,
        hiring_manager=item.hiring_manager,
        required_skills=list(item.required_skills or []),
        department_id=item.department_id,
        onsite=item.onsite,
        contract_id=item.contract_id,
        rejection_reason=item.rejection_reason,
        created_by=item.created_by,
        created_at=item.created_at,
        updated_at=item.updated_at,
        approved_by=item.workflow.approved_by if item.workflow else None,
        approved_at=item.workflow.approved_at if item.workflow else None,
        sent_by=item.workflow.sent_by if item.workflow else None,
        sent_at=item.workflow.sent_at if item.workflow else None,
        dispatches=[DispatchOut.model_validate(d) for d in item.dispatches],
    )


def for_user(out: RequestOut, user: User) -> RequestOut:
    """A guest (another group) sees the request and its status, but not which suppliers got it and at which rate."""
    if user.role in (VIEWER, EVENT_READER):
        out.dispatches = []
    return out


def find_by_source(db: Session, source: str, reference: str | None) -> ExternalRequest | None:
    if not reference:
        return None
    return db.scalar(
        select(ExternalRequest).where(ExternalRequest.source == source, ExternalRequest.source_reference == reference)
    )


def check_skills(role: Role, chosen: list[str]) -> list[str]:
    """If the role has a skill list, at least one skill must be chosen and every skill must be on the list.
    Roles without a list (new roles) keep the old free text behaviour. Returns the skills in the catalogue spelling."""
    allowed = {s.name.lower(): s.name for s in role.skills}
    if not allowed:
        return chosen
    if not chosen:
        raise HTTPException(status_code=422, detail=f"Choose at least one skill for {role.name}")
    unknown = [s for s in chosen if s.lower() not in allowed]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown skill for {role.name}: {', '.join(unknown)}. Allowed: {', '.join(allowed.values())}",
        )
    return [allowed[s.lower()] for s in chosen]


@router.post("/requests", response_model=RequestOut, response_model_by_alias=True, status_code=201)
def create_request(
    body: RequestCreate,
    response: Response,
    user: User = Depends(require_hiring_manager),
    db: Session = Depends(get_db),
):
    """Creates a request with status DRAFT. Used by the Hiring Manager screen and by the intake of Group 1
    (source GROUP1_VACANCY) and Group 3 (source GROUP3_CAPACITY_GAP).

    The same source and sourceReference is accepted once. A second call returns the existing request with status 200
    and creates nothing. 404 if the role does not exist or is deactivated, 422 for a missing field or a broken rule
    (endDate after startDate, responseDeadline before startDate)."""
    existing = find_by_source(db, body.source, body.source_reference)
    if existing is not None:
        response.status_code = 200
        return request_out(existing)

    role = db.get(Role, body.role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found. Use a roleId from GET /api/catalogue")
    if not role.active or not role.category.active:
        raise HTTPException(status_code=404, detail=f"Role '{role.name}' is deactivated and cannot be requested")

    skills = check_skills(role, body.required_skills)

    item = ExternalRequest(
        source=body.source,
        source_reference=body.source_reference,
        role_id=role.id,
        seniority_code=body.seniority_level,
        start_date=body.start_date,
        end_date=body.end_date,
        volume_person_days=body.volume_person_days,
        fte=body.fte,
        team=body.team,
        hiring_manager=body.hiring_manager,
        required_skills=skills,
        department_id=body.department_id,
        onsite=body.onsite,
        response_deadline=body.response_deadline,
        status="DRAFT",
        created_by=user.name,
    )
    db.add(item)
    try:
        db.flush()
    except IntegrityError:
        # Two calls with the same source and reference arrived together: the second one gets the first request.
        db.rollback()
        existing = find_by_source(db, body.source, body.source_reference)
        if existing is None:
            raise
        response.status_code = 200
        return request_out(existing)
    log(
        db, user, "request", item.id, "CREATE",
        f"source={item.source}"
        + (f" ({item.source_reference})" if item.source_reference else "")
        + f", {role.category.name} / {role.name} / {item.seniority_code}, {item.start_date} to {item.end_date}, "
        f"{item.volume_person_days:g} person-days, offers due {item.response_deadline}, status DRAFT",
    )
    db.commit()
    db.refresh(item)
    return request_out(item)


@router.get("/requests", response_model=list[RequestOut], response_model_by_alias=True)
def list_requests(
    status: RequestStatus | None = None,
    source: RequestSource | None = None,
    source_reference: str | None = Query(default=None, alias="sourceReference", description="Your own ID (vacancyId or capacity-gap ID), so you can find a request without knowing our requestId"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """All requests, newest first. Filter by status, source or sourceReference. Guests do not get the suppliers and rates (`dispatches`)."""
    query = select(ExternalRequest).order_by(ExternalRequest.created_at.desc(), ExternalRequest.id)
    if status is not None:
        query = query.where(ExternalRequest.status == status)
    if source is not None:
        query = query.where(ExternalRequest.source == source)
    if source_reference is not None:
        query = query.where(ExternalRequest.source_reference == source_reference)
    return [for_user(request_out(r), user) for r in db.scalars(query).all()]


@router.get("/requests/{request_id}", response_model=RequestOut, response_model_by_alias=True)
def get_request(request_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One request with its current status. Groups 1 and 3 can poll this."""
    item = db.get(ExternalRequest, request_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return for_user(request_out(item), user)


@router.get("/rate-overview", response_model=RateOverviewOut, tags=["Requests (US-06)"], dependencies=[Depends(require_staff)])
def rate_overview(
    role_id: str = Query(description="Role ID from GET /api/catalogue"),
    seniority: Seniority = Query(description="JUNIOR, SENIOR or EXPERT"),
    db: Session = Depends(get_db),
):
    """The maximum daily rate of the ACTIVE contract version for a role and level, per supplier that can receive requests
    (active supplier with a framework contract valid today). The request form shows this after the role and level are chosen.
    A request is not linked to one supplier yet (the Sourcing Manager picks them in US-07), so the overview lists all."""
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")
    today = date.today()
    rates, not_allowed = [], []
    for supplier in db.scalars(select(Supplier).order_by(Supplier.name)).all():
        if not_selectable_reason(supplier, today) is not None:
            continue  # cannot receive requests, so its rates do not matter here
        contract = current_contract(supplier, today)
        version = next((v for v in contract.versions if v.status == "ACTIVE"), None)
        if version is None:
            not_allowed.append({"supplier_id": supplier.id, "supplier_name": supplier.name,
                                "reason": "No active contract version with price limits"})
            continue
        rate = next((r for r in version.rates if r.role_id == role_id and r.seniority_code == seniority), None)
        if rate is None:
            not_allowed.append({"supplier_id": supplier.id, "supplier_name": supplier.name,
                                "reason": "No maximum daily rate for this role and level"})
            continue
        rates.append({"supplier_id": supplier.id, "supplier_name": supplier.name,
                      "contract_reference": contract.reference, "version_number": version.version_number,
                      "max_daily_rate": rate.max_daily_rate, "currency": rate.currency})
    values = [r["max_daily_rate"] for r in rates]
    return {
        "role_id": role_id, "seniority": seniority, "currency": "EUR",
        "lowest": min(values) if values else None, "highest": max(values) if values else None,
        "rates": sorted(rates, key=lambda r: (r["max_daily_rate"], r["supplier_name"])),
        "not_allowed": not_allowed,
    }
