"""US-11: hand over the selected expert to Onboarding (Group 2), Capacity (Group 3), Learning (Group 4) and Group 5.

  ExternalExpertSelected   after the order is created (award, US-10)
  ExternalExpertChanged    after an extension of the order
  ExternalExpertCancelled  after a cancellation or an early termination of the order

The event has the expert ID, the role, the level, the start date, the end date and the team, nothing else: no rate, no name, no
supplier, no budget. Every event has an `idempotencyKey` (order id : kind : counter). It is the same for a retry, so a receiver
can ignore an event it has already. The table `order_handover` has unique keys, so one order never produces two SELECTED or two
CANCELLED events.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .events import publish
from .models import ExternalRequest, OrderHandover, SupplierOrder

RECEIVERS = ["group2", "group3", "group4", "group5"]
EVENT_TYPE = {"SELECTED": "ExternalExpertSelected", "CHANGED": "ExternalExpertChanged", "CANCELLED": "ExternalExpertCancelled"}


def handover_data(order: SupplierOrder, item: ExternalRequest) -> dict:
    """The only data that leaves with the event."""
    return {"orderId": order.id, "expertId": order.expert_id, "roleId": order.role_id, "roleName": order.role_name,
            "seniorityLevel": order.seniority_code, "startDate": order.start_date.isoformat(),
            "endDate": order.end_date.isoformat(), "team": item.team, "teamId": item.team}


class HandoverAlreadySent(Exception):
    """SELECTED or CANCELLED was already sent for this order."""


def next_sequence(db: Session, order_id: str, kind: str) -> int:
    if kind != "CHANGED":
        return 1  # once per order: a second one hits the unique key
    return (db.scalar(select(func.count()).select_from(OrderHandover).where(
        OrderHandover.order_id == order_id, OrderHandover.kind == kind)) or 0) + 1


def hand_over(db: Session, order: SupplierOrder, item: ExternalRequest, kind: str, changed_by: str, extra: dict | None = None,
              reason: str | None = None, previous_end_date=None, new_end_date=None, additional_person_days=None, last_day=None):
    """Publish one hand-over event and record it. Call it inside the transaction of the change. The unique keys of
    `order_handover` make a second SELECTED or CANCELLED for the same order impossible."""
    sequence = next_sequence(db, order.id, kind)
    if db.scalar(select(OrderHandover.id).where(OrderHandover.order_id == order.id, OrderHandover.kind == kind,
                                                OrderHandover.sequence == sequence)):
        raise HandoverAlreadySent(f"{kind} was already sent for order {order.id}")  # before anything is published
    key = f"{order.id}:{kind}:{sequence}"
    data = {**handover_data(order, item), **(extra or {}), "idempotencyKey": key}
    event = publish(db, EVENT_TYPE[kind], item.id, RECEIVERS, data)
    row = OrderHandover(order_id=order.id, kind=kind, sequence=sequence, idempotency_key=key, event_id=event.event_id,
                        changed_by=changed_by, reason=reason, previous_end_date=previous_end_date, new_end_date=new_end_date,
                        additional_person_days=additional_person_days, last_day=last_day)
    db.add(row)
    db.flush()
    return event, row
