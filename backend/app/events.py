"""Events we publish (US-07). Every event is saved in the table event_outbox. If the receiver has a webhook address in the
environment, the event is also posted there (best effort: a failing receiver never stops our own work).

  RequestStatusChanged -> Group 1 / Group 3 (the one that sent the request): GROUP1_EVENT_URL / GROUP3_EVENT_URL
  RequestSent          -> Group 7: GROUP7_EVENT_URL (the API call POST /sourcing-requests carries the same data)
  RequestSentKpi       -> Group 5: GROUP5_EVENT_URL
  OfferChecked         -> Group 5 (US-08)
  ExternalExpertSelected / ExternalExpertChanged / ExternalExpertCancelled -> Groups 2, 3, 4, 5 (US-11, see handover.py):
                          GROUP2/3/4/5_EVENT_URL. A webhook call carries the header Idempotency-Key (= payload.idempotencyKey)
Without an address the event is only stored and can be read with GET /api/events.
"""
import os
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import EventOutbox

RECEIVER_URLS = {
    "group2": "GROUP2_EVENT_URL",
    "group4": "GROUP4_EVENT_URL",
    "group1": "GROUP1_EVENT_URL",
    "group3": "GROUP3_EVENT_URL",
    "group5": "GROUP5_EVENT_URL",
    "group7": "GROUP7_EVENT_URL",
}


def next_version(db: Session, request_id: str, event_type: str) -> int:
    """Counts up per request, so receivers can ignore an old or repeated event."""
    count = db.scalar(select(func.count()).select_from(EventOutbox).where(
        EventOutbox.request_id == request_id, EventOutbox.event_type == event_type))
    return (count or 0) + 1


def deliver(receiver: str, payload: dict, transport=None) -> str:
    """One webhook call. Returns the text for `delivery`. The header Idempotency-Key is the same for every retry, so a receiver
    can ignore an event it already has."""
    url = os.getenv(RECEIVER_URLS[receiver], "").strip()
    if not url:
        return "stored only (no address set)"
    try:
        kwargs = {"timeout": 3.0}
        if transport is not None:
            kwargs["transport"] = transport
        headers = {"Idempotency-Key": str(payload.get("idempotencyKey") or payload["eventId"])}
        with httpx.Client(**kwargs) as http:
            http.post(url, json=payload, headers=headers).raise_for_status()
        return "delivered"
    except Exception as e:  # noqa: BLE001 - any problem is only noted, never raised
        return f"failed: {type(e).__name__}"


def publish(db: Session, event_type: str, request_id: str, receivers: list[str], data: dict, transport=None) -> EventOutbox:
    event_id = str(uuid.uuid4())
    occurred = datetime.now(timezone.utc)
    payload = {"eventId": event_id, "eventType": event_type, "occurredAt": occurred.isoformat(),
               "version": next_version(db, request_id, event_type), "requestId": request_id, **data}
    delivery = {receiver: deliver(receiver, payload, transport) for receiver in receivers}
    row = EventOutbox(event_id=event_id, event_type=event_type, occurred_at=occurred, request_id=request_id,
                      payload=payload, delivery=delivery)
    db.add(row)
    db.flush()
    return row
