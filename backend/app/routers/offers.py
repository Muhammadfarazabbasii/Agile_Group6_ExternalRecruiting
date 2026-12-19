"""US-08: offers of the suppliers (from Group 7) are checked against the price limits of the pinned contract version.

POST /api/offers        Group 7 (key with role OFFER_INTAKE) or the Sourcing Manager: an offer comes in and is checked
GET  /api/offers        staff: list, filter by requestId and compliance (guests do not see rates)

Offers over a limit are NON_COMPLIANT and not awardable. The reason is stored and shown. Offers after the response
deadline of the request are rejected (422) and not stored (the audit trail notes them). Group 5 gets the event OfferChecked.
"""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import User, require_offer_intake, require_staff
from ..database import get_db
from ..events import publish
from ..models import ContractVersion, ExternalRequest, RequestDispatch, SupplierOffer
from ..offer_rules import COMPLIANT, check_offer
from ..schemas_offers import OfferIn, OfferOut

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


def offer_out(o: SupplierOffer) -> OfferOut:
    return OfferOut(
        offer_id=o.id, external_offer_id=o.external_id, request_id=o.request_id, supplier_id=o.supplier_id,
        supplier_name=o.supplier_name, expert_id=o.expert_id, daily_rate=o.daily_rate, currency=o.currency,
        travel_surcharge=o.travel_surcharge, submitted_at=o.submitted_at, received_at=o.received_at, received_by=o.received_by,
        compliance=o.compliance, reason=o.reason, reason_codes=[c for c in o.reason_codes.split(",") if c],
        awardable=o.compliance == COMPLIANT, contract_version_number=o.contract_version_number,
        max_daily_rate=o.max_daily_rate, travel_surcharge_cap=o.travel_cap)


@router.post("/offers", response_model=OfferOut, response_model_by_alias=True, status_code=201,
             responses={200: {"description": "This offer ID was received before: the stored offer is returned, nothing changes"}})
def receive_offer(data: OfferIn, response: Response, user: User = Depends(require_offer_intake), db: Session = Depends(get_db)):
    existing = db.scalar(select(SupplierOffer).where(SupplierOffer.external_id == data.id))
    if existing is not None:
        if existing.request_id != data.request_id or existing.supplier_id != data.supplier_id:
            raise error(409, "DUPLICATE_OFFER_ID", "This offer ID belongs to another request or supplier")
        response.status_code = 200  # safe retry
        return offer_out(existing)

    if data.status is not None and data.status.lower() != "submitted":
        raise error(422, "OFFER_NOT_SUBMITTED", "Only a submitted offer can be checked, a draft is not sent to us")
    item = db.get(ExternalRequest, data.request_id)
    if item is None:
        raise error(404, "REQUEST_NOT_FOUND", "Request not found")
    if item.status != "SENT":
        raise error(409, "REQUEST_NOT_SENT", f"The request is {item.status}, offers are only taken for SENT requests")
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
    return offer_out(offer)


@router.get("/offers", response_model=list[OfferOut], response_model_by_alias=True)
def list_offers(
    request_id: str | None = Query(default=None, alias="requestId"),
    compliance: str | None = Query(default=None, pattern="^(COMPLIANT|NON_COMPLIANT)$"),
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Offers, newest first. Optional filters: requestId, compliance."""
    query = select(SupplierOffer).order_by(SupplierOffer.received_at.desc(), SupplierOffer.id)
    if request_id:
        query = query.where(SupplierOffer.request_id == request_id)
    if compliance:
        query = query.where(SupplierOffer.compliance == compliance)
    return [offer_out(o) for o in db.scalars(query)]
