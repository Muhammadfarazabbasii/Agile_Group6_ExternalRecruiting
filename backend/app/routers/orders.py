"""US-10: the Contract Manager awards the selected offer, rejects all other offers of the request and creates the order.

POST /api/requests/{id}/award        Contract Manager (a person, not an API key): AWARDED / REJECTED / order ORDERED, once
GET  /api/requests/{id}/award-preview staff: what would happen (confirmation screen)
GET  /api/orders, /api/orders/{id}   staff and read-only keys
GET  /api/orders/overview            staff: dashboard data (awaiting award, awaiting selection, orders, budget)

Group 7 gets OfferAwarded (one) and OfferRejected (one per other offer), Group 5 gets OfferAwarded (agreed rate and budget).
Events are stored in the outbox and can be read with GET /api/events, optional webhooks GROUP7_EVENT_URL and GROUP5_EVENT_URL.
"""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import log
from ..auth import READER, User, require_awarder, require_staff
from ..database import get_db
from ..events import publish
from ..models import ExternalRequest, OfferDecision, OfferExpert, OfferSelection, RequestDispatch, SupplierOffer, SupplierOrder, new_id
from ..schemas_orders import (AwardIn, AwardOut, AwardPreview, DecisionOut, Overview, OverviewItem, OrderExpert, OrderOut)
from .offers import error, offer_out

router = APIRouter(prefix="/api", tags=["Award and order (US-10)"])

BUDGET_BASIS = "daily rate x person-days of the request (travel surcharge not included)"
REJECT_REASON = "Another offer was awarded for this request"


def calc_budget(daily_rate: float, person_days: float) -> float:
    """Order budget = agreed daily rate x requested person-days, rounded to cents. The travel surcharge is not included
    (Group 7 confirmed: the surcharge is per working day, same currency as the daily rate. Whether it is added to the budget is a team decision)."""
    return float((Decimal(str(daily_rate)) * Decimal(str(person_days))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def order_out(o: SupplierOrder, user: User) -> OrderOut:
    return OrderOut(
        order_id=o.id, order_number=o.order_number, status=o.status, request_id=o.request_id, offer_id=o.offer_id,
        external_offer_id=o.external_offer_id, supplier_id=o.supplier_id, supplier_name=o.supplier_name,
        expert=OrderExpert(expert_id=o.expert_id, pseudonym_id=o.expert_pseudonym_id,
                           display_name=None if user.role == READER else o.expert_name),  # no names for Group 5
        role_id=o.role_id, role_name=o.role_name, seniority_level=o.seniority_code, daily_rate=o.daily_rate,
        currency=o.currency, travel_surcharge=o.travel_surcharge, start_date=o.start_date, end_date=o.end_date,
        volume_person_days=o.volume_person_days, budget=o.budget, budget_basis=BUDGET_BASIS,
        contract_reference=o.contract_reference, contract_version_number=o.contract_version_number,
        department_id=o.department_id, note=o.note, created_by=o.created_by, created_at=o.created_at)


def _blocked(db: Session, item: ExternalRequest):
    """(code, message, selected offer or None) when the request cannot be awarded now."""
    if db.scalar(select(SupplierOrder.id).where(SupplierOrder.request_id == item.id)) is not None:
        return "ALREADY_AWARDED", "This request is already awarded and ordered", None
    if item.status != "SENT":
        return "REQUEST_NOT_SENT", f"The request is {item.status}", None
    selection = db.scalar(select(OfferSelection).where(OfferSelection.request_id == item.id))
    if selection is None:
        return "NO_SELECTED_OFFER", "The Hiring Manager has not selected an offer yet", None
    return None, None, db.get(SupplierOffer, selection.offer_id)


@router.get("/requests/{request_id}/award-preview", response_model=AwardPreview, response_model_by_alias=True)
def award_preview(request_id: str, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    item = db.get(ExternalRequest, request_id)
    if item is None:
        raise error(404, "REQUEST_NOT_FOUND", "Request not found")
    code, message, chosen = _blocked(db, item)
    order = db.scalar(select(SupplierOrder).where(SupplierOrder.request_id == item.id))
    offers = list(db.scalars(select(SupplierOffer).where(SupplierOffer.request_id == item.id).order_by(SupplierOffer.received_at, SupplierOffer.id)))
    selected_id = chosen.id if chosen else (order.offer_id if order else None)
    return AwardPreview(
        request_id=item.id, role_name=item.role.name, seniority_level=item.seniority_code, start_date=item.start_date,
        end_date=item.end_date, volume_person_days=item.volume_person_days, can_award=code is None,
        blocked_code=code, blocked_message=message,
        selected_offer=offer_out(next(o for o in offers if o.id == selected_id), db, user) if selected_id else None,
        other_offers=[offer_out(o, db, user) for o in offers if o.id != selected_id],
        budget=calc_budget(chosen.daily_rate, item.volume_person_days) if chosen else (order.budget if order else None),
        currency=chosen.currency if chosen else (order.currency if order else None), budget_basis=BUDGET_BASIS,
        order=order_out(order, user) if order else None)


@router.post("/requests/{request_id}/award", response_model=AwardOut, response_model_by_alias=True, status_code=201,
             responses={409: {"description": "ALREADY_AWARDED, NO_SELECTED_OFFER, REQUEST_NOT_SENT or OFFER_NOT_COMPLIANT"}})
def award(request_id: str, body: AwardIn | None = None, user: User = Depends(require_awarder), db: Session = Depends(get_db)):
    """Award the selected offer, reject every other offer of the request and create the order (status ORDERED).
    Possible once per request. Needs a selected offer (US-09)."""
    item = db.get(ExternalRequest, request_id)
    if item is None:
        raise error(404, "REQUEST_NOT_FOUND", "Request not found")
    code, message, chosen = _blocked(db, item)
    if code:
        raise error(409, code, message)
    if chosen.compliance != "COMPLIANT":  # cannot happen through the select endpoint, checked again for safety
        raise error(409, "OFFER_NOT_COMPLIANT", "A NON_COMPLIANT offer cannot be awarded")

    dispatch = db.scalar(select(RequestDispatch).where(
        RequestDispatch.request_id == item.id, RequestDispatch.supplier_id == chosen.supplier_id))
    profile = db.get(OfferExpert, chosen.id)
    note = (body.note or "").strip() if body else ""
    order_id = new_id()
    order = SupplierOrder(
        id=order_id, order_number=f"ORD-{datetime.now(timezone.utc).year}-{order_id[:8].upper()}", request_id=item.id, offer_id=chosen.id, external_offer_id=chosen.external_id,
        supplier_id=chosen.supplier_id, supplier_name=chosen.supplier_name, expert_id=chosen.expert_id,
        expert_pseudonym_id=profile.pseudonym_id if profile else None, expert_name=profile.display_name if profile else None,
        role_id=item.role_id, role_name=item.role.name, seniority_code=item.seniority_code, daily_rate=chosen.daily_rate,
        currency=chosen.currency, travel_surcharge=chosen.travel_surcharge, start_date=item.start_date, end_date=item.end_date,
        volume_person_days=item.volume_person_days, budget=calc_budget(chosen.daily_rate, item.volume_person_days),
        contract_reference=dispatch.contract_reference if dispatch else None, contract_version_id=chosen.contract_version_id,
        contract_version_number=chosen.contract_version_number, department_id=item.department_id, note=note or None,
        created_by=user.name)
    db.add(order)
    db.flush()
    db.add(OfferDecision(offer_id=chosen.id, request_id=item.id, decision="AWARDED", decided_by=user.name))
    others = list(db.scalars(select(SupplierOffer).where(SupplierOffer.request_id == item.id, SupplierOffer.id != chosen.id)
                             .order_by(SupplierOffer.received_at, SupplierOffer.id)))
    for o in others:
        db.add(OfferDecision(offer_id=o.id, request_id=item.id, decision="REJECTED", reason=REJECT_REASON, decided_by=user.name))
    try:
        db.flush()
    except IntegrityError:  # two awards at the same time: the unique request_id wins
        db.rollback()
        raise error(409, "ALREADY_AWARDED", "This request is already awarded and ordered")

    log(db, user, "order", order.id, "CREATE",
        f"Order {order.order_number} for request {item.id}: offer {chosen.external_id}, {order.daily_rate} {order.currency}/day, "
        f"{order.volume_person_days} person-days, budget {order.budget} {order.currency}, contract version {order.contract_version_number}")
    log(db, user, "offer", chosen.id, "AWARD", f"Awarded, order {order.order_number}")
    for o in others:
        log(db, user, "offer", o.id, "REJECT_OFFER", REJECT_REASON)

    common = {"orderId": order.id, "orderNumber": order.order_number}
    publish(db, "OfferAwarded", item.id, ["group7", "group5"], {
        **common, "orderStatus": order.status, "offerId": chosen.id, "externalOfferId": chosen.external_id,
        "supplierId": chosen.supplier_id, "expertId": chosen.expert_id, "expertPseudonymId": order.expert_pseudonym_id,
        "roleId": item.role_id, "seniorityLevel": item.seniority_code, "departmentId": item.department_id,
        "dailyRate": order.daily_rate, "currency": order.currency, "travelSurcharge": order.travel_surcharge,
        "startDate": item.start_date.isoformat(), "endDate": item.end_date.isoformat(),
        "volumePersonDays": order.volume_person_days, "budget": order.budget,
        "contractId": order.contract_reference, "contractVersionNumber": order.contract_version_number,
        "awardedAt": order.created_at.isoformat()})
    for o in others:
        publish(db, "OfferRejected", item.id, ["group7"], {
            "offerId": o.id, "externalOfferId": o.external_id, "supplierId": o.supplier_id, "expertId": o.expert_id,
            "reasonCode": "ANOTHER_OFFER_AWARDED", "reason": REJECT_REASON, "awardedOfferId": chosen.id,
            "awardedExternalOfferId": chosen.external_id, "rejectedAt": order.created_at.isoformat()})
    db.commit()
    db.refresh(order)
    decisions = [DecisionOut(offer_id=chosen.id, external_offer_id=chosen.external_id, supplier_name=chosen.supplier_name, decision="AWARDED")]
    decisions += [DecisionOut(offer_id=o.id, external_offer_id=o.external_id, supplier_name=o.supplier_name, decision="REJECTED") for o in others]
    return AwardOut(order=order_out(order, user), decisions=decisions)


@router.get("/orders/overview", response_model=Overview, response_model_by_alias=True)
def overview(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Dashboard of the Contract Manager: what waits for the award, what waits for the selection, the orders, the budget."""
    ordered_ids = set(db.scalars(select(SupplierOrder.request_id)))
    selections = {s.request_id: s for s in db.scalars(select(OfferSelection))}
    counts = dict(db.execute(select(SupplierOffer.request_id, func.count()).group_by(SupplierOffer.request_id)).all())
    awaiting_award, awaiting_selection = [], []
    for item in db.scalars(select(ExternalRequest).where(ExternalRequest.status == "SENT").order_by(ExternalRequest.created_at)):
        if item.id in ordered_ids:
            continue
        base = {"request_id": item.id, "role_name": item.role.name, "seniority_level": item.seniority_code, "offers": counts.get(item.id, 0)}
        sel = selections.get(item.id)
        if sel is not None:
            o = db.get(SupplierOffer, sel.offer_id)
            p = db.get(OfferExpert, o.id)
            label = (p.display_name if p and p.display_name and user.role != READER else None) or (p.pseudonym_id if p else None) or o.expert_id
            awaiting_award.append(OverviewItem(**base, supplier_name=o.supplier_name, expert_label=label, daily_rate=o.daily_rate,
                                               currency=o.currency, budget=calc_budget(o.daily_rate, item.volume_person_days),
                                               selected_at=sel.selected_at))
        elif counts.get(item.id, 0) > 0:
            awaiting_selection.append(OverviewItem(**base))
    orders = list(db.scalars(select(SupplierOrder).order_by(SupplierOrder.created_at.desc())))
    totals: dict[str, float] = {}
    for o in orders:
        totals[o.currency] = round(totals.get(o.currency, 0) + o.budget, 2)
    return Overview(awaiting_award=awaiting_award, awaiting_selection=awaiting_selection,
                    orders=[order_out(o, user) for o in orders[:20]], order_count=len(orders), total_budget=totals)


@router.get("/orders", response_model=list[OrderOut], response_model_by_alias=True)
def list_orders(request_id: str | None = Query(default=None, alias="requestId"),
                status: str | None = Query(default=None, pattern="^ORDERED$"),
                user: User = Depends(require_staff), db: Session = Depends(get_db)):
    query = select(SupplierOrder).order_by(SupplierOrder.created_at.desc())
    if request_id:
        query = query.where(SupplierOrder.request_id == request_id)
    if status:
        query = query.where(SupplierOrder.status == status)
    return [order_out(o, user) for o in db.scalars(query)]


@router.get("/orders/{order_id}", response_model=OrderOut, response_model_by_alias=True)
def get_order(order_id: str, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    o = db.get(SupplierOrder, order_id)
    if o is None:
        raise error(404, "ORDER_NOT_FOUND", "Order not found")
    return order_out(o, user)
