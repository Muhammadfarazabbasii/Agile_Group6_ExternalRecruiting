"""US-10: the Contract Manager awards the selected offer, rejects all other offers of the request and creates the order.

POST /api/requests/{id}/award        Contract Manager (a person, not an API key): AWARDED / REJECTED / order ORDERED, once
GET  /api/requests/{id}/award-preview staff: what would happen (confirmation screen)
GET  /api/orders, /api/orders/{id}   staff and read-only keys
GET  /api/orders/overview            staff: dashboard data (awaiting award, awaiting selection, orders, budget)
POST /api/orders/{id}/extend         Contract Manager: new end date (US-11) -> ExternalExpertChanged
POST /api/orders/{id}/cancel         Contract Manager: cancel or terminate early (US-11) -> ExternalExpertCancelled
GET  /api/orders/{id}/handover       staff: the hand-over events of the order and how they were delivered

Group 7 gets OfferAwarded (one) and OfferRejected (one per other offer), Group 5 gets OfferAwarded (agreed rate and budget).
Groups 2, 3, 4 and 5 get ExternalExpertSelected (US-11): expert, role, level, dates, team only.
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
from ..handover import EVENT_TYPE, hand_over
from ..billing_service import invoice_check_for, order_budget_use
from ..models import EventOutbox, OrderInvoice, OrderTimesheet, ExternalRequest, OfferDecision, OrderHandover, OfferExpert, OfferSelection, RequestDispatch, SupplierOffer, SupplierOrder, new_id
from ..schemas_orders import (CancelIn, ExtendIn, HandoverOut, AwardIn, AwardOut, AwardPreview, DecisionOut, Overview, OverviewItem, OrderExpert, OrderOut)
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
    hand_over(db, order, item, "SELECTED", user.name)  # US-11: Groups 2, 3, 4, 5 get the expert (no rate, no other data)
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
        if o.status != "CANCELLED":  # a cancelled order is no budget any more
            totals[o.currency] = round(totals.get(o.currency, 0) + o.budget, 2)
    active = [o for o in orders if o.status != "CANCELLED"]
    pending = db.scalar(select(func.count()).select_from(OrderTimesheet).where(OrderTimesheet.status == "SUBMITTED")) or 0
    orders_by_id = {o.id: o for o in orders}
    differences = sum(1 for i in db.scalars(select(OrderInvoice)) if i.order_id in orders_by_id
                      and invoice_check_for(db, orders_by_id[i.order_id], i).status == "DIFFERENCE")
    warnings = sum(1 for o in active if order_budget_use(db, o).warning)
    return Overview(awaiting_award=awaiting_award, awaiting_selection=awaiting_selection,
                    orders=[order_out(o, user) for o in orders[:20]], order_count=len(orders), total_budget=totals,
                    timesheets_pending=pending, invoice_differences=differences, budget_warnings=warnings)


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


def _order_and_request(db: Session, order_id: str):
    order = db.get(SupplierOrder, order_id)
    if order is None:
        raise error(404, "ORDER_NOT_FOUND", "Order not found")
    return order, db.get(ExternalRequest, order.request_id)


@router.post("/orders/{order_id}/extend", response_model=OrderOut, response_model_by_alias=True,
             responses={409: {"description": "ORDER_CANCELLED or INVALID_END_DATE"}})
def extend_order(order_id: str, body: ExtendIn, user: User = Depends(require_awarder), db: Session = Depends(get_db)):
    """US-11: extend the order to a later end date (optional: additional person-days, the budget is calculated again).
    Event ExternalExpertChanged to Groups 2, 3, 4, 5. Sending the same new end date again changes nothing and sends nothing."""
    order, item = _order_and_request(db, order_id)
    if order.status == "CANCELLED":
        raise error(409, "ORDER_CANCELLED", "A cancelled order cannot be extended")
    if body.new_end_date == order.end_date and db.scalar(select(OrderHandover.id).where(
            OrderHandover.order_id == order.id, OrderHandover.kind == "CHANGED", OrderHandover.new_end_date == body.new_end_date)):
        return order_out(order, user)  # the same extension again (double click, retry)
    if body.new_end_date <= order.end_date:
        raise error(409, "INVALID_END_DATE", f"The new end date must be later than the current end date {order.end_date.isoformat()}")
    previous = order.end_date
    order.end_date = body.new_end_date
    extra = (body.additional_person_days or 0)
    if extra:
        order.volume_person_days = round(order.volume_person_days + extra, 2)
        order.budget = calc_budget(order.daily_rate, order.volume_person_days)
    reason = (body.reason or "").strip() or None
    hand_over(db, order, item, "CHANGED", user.name, extra={"changeType": "EXTENSION", "previousEndDate": previous.isoformat()},
              reason=reason, previous_end_date=previous, new_end_date=body.new_end_date, additional_person_days=body.additional_person_days)
    log(db, user, "order", order.id, "EXTEND", f"End date {previous.isoformat()} -> {body.new_end_date.isoformat()}"
        + (f", +{extra} person-days, budget {order.budget} {order.currency}" if extra else "") + (f". {reason}" if reason else ""))
    db.commit()
    db.refresh(order)
    return order_out(order, user)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut, response_model_by_alias=True,
             responses={422: {"description": "REASON_REQUIRED or INVALID_LAST_DAY"}})
def cancel_order(order_id: str, body: CancelIn, user: User = Depends(require_awarder), db: Session = Depends(get_db)):
    """US-11: cancel the order (before the start) or end it early (`lastDay`). Status CANCELLED, event ExternalExpertCancelled
    to Groups 2, 3, 4, 5. The reason is mandatory. Cancelling twice changes nothing and sends nothing."""
    order, item = _order_and_request(db, order_id)
    if order.status == "CANCELLED":
        return order_out(order, user)
    reason = (body.reason or "").strip()
    if len(reason) < 10:
        raise error(422, "REASON_REQUIRED", "Please give a reason for the cancellation (at least 10 characters)")
    if body.last_day is not None and not (order.start_date <= body.last_day <= order.end_date):
        raise error(422, "INVALID_LAST_DAY", "The last day must be between the start date and the end date of the order")
    previous = order.end_date
    order.status = "CANCELLED"
    if body.last_day is not None:
        order.end_date = body.last_day
    hand_over(db, order, item, "CANCELLED", user.name, extra={"cancelledAt": datetime.now(timezone.utc).isoformat(),
              "lastDay": body.last_day.isoformat() if body.last_day else None}, reason=reason,
              previous_end_date=previous, new_end_date=order.end_date, last_day=body.last_day)
    log(db, user, "order", order.id, "CANCEL", (f"Terminated early, last day {body.last_day.isoformat()}. " if body.last_day else "Cancelled. ") + reason)
    db.commit()
    db.refresh(order)
    return order_out(order, user)


@router.get("/orders/{order_id}/handover", response_model=list[HandoverOut], response_model_by_alias=True)
def order_handover(order_id: str, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """The hand-over events of one order and how they were delivered (webhook) to Groups 2, 3, 4 and 5."""
    order, _ = _order_and_request(db, order_id)
    out = []
    for h in db.scalars(select(OrderHandover).where(OrderHandover.order_id == order.id).order_by(OrderHandover.id)):
        event = db.scalar(select(EventOutbox).where(EventOutbox.event_id == h.event_id))
        out.append(HandoverOut(kind=h.kind, event_type=EVENT_TYPE[h.kind], sequence=h.sequence, event_id=h.event_id,
                               idempotency_key=h.idempotency_key, created_at=h.created_at, changed_by=h.changed_by, reason=h.reason,
                               previous_end_date=h.previous_end_date, new_end_date=h.new_end_date,
                               additional_person_days=h.additional_person_days, last_day=h.last_day,
                               delivery=dict(event.delivery) if event else {}))
    return out
