"""US-08: offers of the suppliers (from Group 7) are checked against the price limits of the pinned contract version.
US-09: the Hiring Manager compares the offers and selects one.

POST /api/offers              Group 7 (key with role OFFER_INTAKE) or the Sourcing Manager: an offer comes in and is checked
GET  /api/offers              staff: list with filters (requestId, compliance, status, maxRate, availability, availableBy)
                              and sorting (sortBy, order); guests do not see rates
POST /api/offers/{id}/select  Hiring Manager (a person, not an API key): select a COMPLIANT offer, the reason is mandatory

Offers over a limit are NON_COMPLIANT and not awardable. The reason is stored and shown. Offers after the response
deadline of the request are rejected (422) and not stored (the audit trail notes them). Group 5 gets the event OfferChecked.
"""
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import READER, User, require_offer_intake, require_selector, require_staff
from ..database import get_db
from ..events import publish
from ..models import ContractVersion, ExternalRequest, OfferDecision, OfferExpert, OfferSelection, RequestDispatch, SupplierOffer, SupplierOrder
from ..offer_rules import COMPLIANT, check_offer
from ..schemas_offers import ExpertOut, OfferIn, OfferOut, SelectIn, SelectionOut

router = APIRouter(prefix="/api", tags=["Offers and price check (US-08)"])


def local_today() -> date:
    """The response deadline is a date. It counts until the end of that day in Frankfurt."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Europe/Berlin")).date()
    except Exception:  # noqa: BLE001 - no time zone data on this machine: use UTC
        return datetime.now(timezone.utc).date()


def error(status: int, code: str, message: str) -> HTTPException:
    """A code, so Group 7 can react by program, and a message for people."""
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def offer_out(o: SupplierOffer, db: Session, user: User) -> OfferOut:
    request = db.get(ExternalRequest, o.request_id)
    profile = db.get(OfferExpert, o.id)
    selection = db.get(OfferSelection, o.id)
    decision = db.get(OfferDecision, o.id)
    request_has_selection = db.scalar(select(OfferSelection.offer_id).where(OfferSelection.request_id == o.request_id)) is not None
    expert = None
    if profile is not None:
        expert = ExpertOut(
            pseudonym_id=profile.pseudonym_id, display_name=None if user.role == READER else profile.display_name,  # no names for Group 5
            role_id=profile.role_id, seniority=profile.seniority_code, skills=list(profile.skills or []),
            availability=profile.availability, available_from=profile.available_from)
    distance = round(o.max_daily_rate - o.daily_rate, 2) if o.max_daily_rate is not None else None
    percent = round(distance / o.max_daily_rate * 100, 1) if distance is not None and o.max_daily_rate else None
    travel_distance = round(o.travel_cap - (o.travel_surcharge or 0), 2) if o.travel_cap is not None else None
    return OfferOut(
        offer_id=o.id, external_offer_id=o.external_id, request_id=o.request_id, supplier_id=o.supplier_id,
        supplier_name=o.supplier_name, expert_id=o.expert_id, daily_rate=o.daily_rate, currency=o.currency,
        travel_surcharge=o.travel_surcharge, submitted_at=o.submitted_at, received_at=o.received_at, received_by=o.received_by,
        compliance=o.compliance, reason=o.reason, reason_codes=[c for c in o.reason_codes.split(",") if c],
        awardable=o.compliance == COMPLIANT, contract_version_number=o.contract_version_number,
        max_daily_rate=o.max_daily_rate, travel_surcharge_cap=o.travel_cap,
        role_name=request.role.name, seniority_level=request.seniority_code,
        status=decision.decision if decision else "SELECTED" if selection else "SUBMITTED",
        decided_at=decision.decided_at if decision else None, decision_reason=decision.reason if decision else None,
        selectable=o.compliance == COMPLIANT and not request_has_selection, expert=expert,
        distance_to_max_rate=distance, distance_to_max_rate_percent=percent, distance_to_travel_cap=travel_distance,
        selection=SelectionOut(selected_by=selection.selected_by, selected_at=selection.selected_at, reason=selection.reason)
        if selection else None)


@router.post("/offers", response_model=OfferOut, response_model_by_alias=True, status_code=201,
             responses={200: {"description": "This offer ID was received before: the stored offer is returned, nothing changes"}})
def receive_offer(data: OfferIn, response: Response, user: User = Depends(require_offer_intake), db: Session = Depends(get_db)):
    existing = db.scalar(select(SupplierOffer).where(SupplierOffer.external_id == data.id))
    if existing is not None:
        if existing.request_id != data.request_id or existing.supplier_id != data.supplier_id:
            raise error(409, "DUPLICATE_OFFER_ID", "This offer ID belongs to another request or supplier")
        response.status_code = 200  # safe retry
        return offer_out(existing, db, user)

    if data.status is not None and data.status.lower() != "submitted":
        raise error(422, "OFFER_NOT_SUBMITTED", "Only a submitted offer can be checked, a draft is not sent to us")
    item = db.get(ExternalRequest, data.request_id)
    if item is None:
        raise error(404, "REQUEST_NOT_FOUND", "Request not found")
    if item.status != "SENT":
        raise error(409, "REQUEST_NOT_SENT", f"The request is {item.status}, offers are only taken for SENT requests")
    if db.scalar(select(SupplierOrder.id).where(SupplierOrder.request_id == item.id)) is not None:
        raise error(409, "REQUEST_ALREADY_ORDERED", "This request is already awarded and ordered, no more offers are taken")
    dispatch = db.scalar(select(RequestDispatch).where(
        RequestDispatch.request_id == item.id, RequestDispatch.supplier_id == data.supplier_id))
    if dispatch is None:
        raise error(422, "SUPPLIER_NOT_ADDRESSED", "This supplier did not receive this request")
    if local_today() > item.response_deadline:
        log(db, user, "offer", data.id, "REJECT", f"After the response deadline {item.response_deadline} (request {item.id}, supplier {data.supplier_id})")
        db.commit()
        raise error(422, "AFTER_RESPONSE_DEADLINE", f"The response deadline of this request was {item.response_deadline}")

    # the check uses the contract version that was pinned when the request was sent, not a newer one
    version = db.get(ContractVersion, dispatch.contract_version_id)
    rate = next((r for r in version.rates if r.role_id == item.role_id and r.seniority_code == item.seniority_code), None)
    result = check_offer(
        daily_rate=data.daily_rate, currency=data.currency, travel_surcharge=data.travel_surcharge,
        max_daily_rate=rate.max_daily_rate if rate else None, rate_currency=rate.currency if rate else None,
        travel_cap=version.travel_surcharge_cap, version_number=version.version_number)

    offer = SupplierOffer(
        external_id=data.id, request_id=item.id, supplier_id=dispatch.supplier_id, supplier_name=dispatch.supplier_name,
        expert_id=data.expert_id, daily_rate=data.daily_rate, currency=data.currency, travel_surcharge=data.travel_surcharge,
        submitted_at=data.submitted_at, received_by=user.name, compliance=result.compliance, reason=result.reason,
        reason_codes=result.codes, contract_version_id=version.id, contract_version_number=version.version_number,
        max_daily_rate=rate.max_daily_rate if rate else None, travel_cap=version.travel_surcharge_cap)
    db.add(offer)
    db.flush()
    if data.expert is not None:
        e = data.expert
        db.add(OfferExpert(offer_id=offer.id, pseudonym_id=e.pseudonym_id, display_name=e.display_name, role_id=e.role_id,
                           seniority_code=e.seniority, skills=e.skills, availability=e.availability, available_from=e.available_from))
        db.flush()
    log(db, user, "offer", offer.id, "CREATE", f"{result.compliance}" + (f": {result.reason}" if result.reason else "")
        + f" (offer {data.id}, request {item.id}, supplier {dispatch.supplier_id})")
    publish(db, "OfferChecked", item.id, ["group5"], {
        "offerId": offer.id, "externalOfferId": offer.external_id, "supplierId": offer.supplier_id, "expertId": offer.expert_id,
        "roleId": item.role_id, "seniorityLevel": item.seniority_code, "departmentId": item.department_id,
        "compliance": offer.compliance, "reasonCodes": [c for c in offer.reason_codes.split(",") if c],
        "dailyRate": offer.daily_rate, "currency": offer.currency, "maxDailyRate": offer.max_daily_rate,
        "travelSurcharge": offer.travel_surcharge, "travelSurchargeCap": offer.travel_cap,
        "contractVersionNumber": offer.contract_version_number,
        "submittedAt": offer.submitted_at.isoformat() if offer.submitted_at else None})
    db.commit()
    db.refresh(offer)
    return offer_out(offer, db, user)


SORTS = {"dailyRate", "availableFrom", "distanceToMaxRate", "receivedAt"}


@router.get("/offers", response_model=list[OfferOut], response_model_by_alias=True)
def list_offers(
    request_id: str | None = Query(default=None, alias="requestId"),
    compliance: str | None = Query(default=None, pattern="^(COMPLIANT|NON_COMPLIANT)$"),
    status: str | None = Query(default=None, pattern="^(SUBMITTED|SELECTED|AWARDED|REJECTED)$"),
    max_rate: float | None = Query(default=None, alias="maxRate", ge=0, description="Only offers with a daily rate up to this value"),
    availability: Literal["available", "proposed", "assigned"] | None = Query(default=None, description="Availability of the expert"),
    available_by: date | None = Query(default=None, alias="availableBy", description="Only experts available on or before this date (no date = not shown)"),
    sort_by: Literal["dailyRate", "availableFrom", "distanceToMaxRate", "receivedAt"] = Query(default="receivedAt", alias="sortBy"),
    order: Literal["asc", "desc"] | None = Query(default=None, description="Default: newest first for receivedAt, otherwise asc"),
    user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Offers with filters and sorting. Without sortBy: newest first. Offers without a value for the sort field come last."""
    query = select(SupplierOffer).order_by(SupplierOffer.received_at.desc(), SupplierOffer.id)
    if request_id:
        query = query.where(SupplierOffer.request_id == request_id)
    if compliance:
        query = query.where(SupplierOffer.compliance == compliance)
    if max_rate is not None:
        query = query.where(SupplierOffer.daily_rate <= max_rate)
    items = [offer_out(o, db, user) for o in db.scalars(query)]
    if status:
        items = [o for o in items if o.status == status]
    if availability:
        items = [o for o in items if o.expert and o.expert.availability == availability]
    if available_by:
        items = [o for o in items if o.expert and o.expert.available_from and o.expert.available_from <= available_by]
    if sort_by != "receivedAt" or order == "asc":
        reverse = order == "desc"
        key = {"dailyRate": lambda o: o.daily_rate,
               "availableFrom": lambda o: o.expert.available_from if o.expert else None,
               "distanceToMaxRate": lambda o: o.distance_to_max_rate,
               "receivedAt": lambda o: o.received_at}[sort_by]
        with_value = sorted([o for o in items if key(o) is not None], key=key, reverse=reverse)
        items = with_value + [o for o in items if key(o) is None]
    return items


@router.post("/offers/{offer_id}/select", response_model=OfferOut, response_model_by_alias=True,
             responses={409: {"description": "OFFER_NOT_COMPLIANT or ALREADY_SELECTED"}, 422: {"description": "REASON_REQUIRED"}})
def select_offer(offer_id: str, body: SelectIn, user: User = Depends(require_selector), db: Session = Depends(get_db)):
    """US-09: the Hiring Manager selects an offer. Only a COMPLIANT offer can be selected and a reason is mandatory.
    The offer then has the status SELECTED. One offer per request. Selecting the same offer again changes nothing."""
    offer = db.get(SupplierOffer, offer_id)
    if offer is None:
        raise error(404, "OFFER_NOT_FOUND", "Offer not found")
    existing = db.scalar(select(OfferSelection).where(OfferSelection.request_id == offer.request_id))
    if existing is not None:
        if existing.offer_id == offer.id:
            return offer_out(offer, db, user)  # safe retry
    if offer.compliance != COMPLIANT:
        raise error(409, "OFFER_NOT_COMPLIANT", "A NON_COMPLIANT offer cannot be selected: " + (offer.reason or "it is over a price limit"))
    if existing is not None:
        raise error(409, "ALREADY_SELECTED", "Another offer of this request is already selected")
    reason = (body.reason or "").strip()
    if len(reason) < 10:
        raise error(422, "REASON_REQUIRED", "Please give a reason for the selection (at least 10 characters)")

    item = db.get(ExternalRequest, offer.request_id)
    now = datetime.now(timezone.utc)
    db.add(OfferSelection(offer_id=offer.id, request_id=offer.request_id, selected_by=user.name, selected_at=now, reason=reason))
    db.flush()
    log(db, user, "offer", offer.id, "SELECT", f"Selected for request {offer.request_id} (supplier {offer.supplier_id}, expert {offer.expert_id}): {reason}")
    dispatch = db.scalar(select(RequestDispatch).where(
        RequestDispatch.request_id == item.id, RequestDispatch.supplier_id == offer.supplier_id))
    profile = db.get(OfferExpert, offer.id)
    publish(db, "ExternalExpertSelected", item.id, ["group2", "group3", "group4", "group5"], {
        "expertId": offer.expert_id, "expertPseudonymId": profile.pseudonym_id if profile else None, "offerId": offer.id,
        "externalOfferId": offer.external_id, "sourceReference": item.source_reference, "roleId": item.role_id,
        "seniorityLevel": item.seniority_code, "team": item.team, "teamId": item.team, "departmentId": item.department_id,
        "supplierId": offer.supplier_id, "contractId": dispatch.contract_reference if dispatch else None, "fte": item.fte,
        "onsite": item.onsite, "startDate": item.start_date.isoformat(), "endDate": item.end_date.isoformat(),
        "selectedAt": now.isoformat()})
    db.commit()
    db.refresh(offer)
    return offer_out(offer, db, user)
