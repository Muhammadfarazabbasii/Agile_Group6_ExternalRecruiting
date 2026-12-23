"""US-11: hand over the selected expert (ExternalExpertSelected / Changed / Cancelled) to Groups 2, 3, 4 and 5.
The receivers are mock consumers: they take the webhook calls, remember the Idempotency-Key and can fail on demand."""
from types import SimpleNamespace

import httpx
import pytest

from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_award_order import award, prepare  # noqa: F401
from tests.test_offer_selection import CONTRACT_MANAGER, make, select  # noqa: F401
from tests.test_offers import offer, post, sent  # noqa: F401 (fixtures)
from tests.test_request_flow import VIEWER, group7  # noqa: F401 (fixtures)
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

HANDOVER_TYPES = ("ExternalExpertSelected", "ExternalExpertChanged", "ExternalExpertCancelled")
SELECTED_KEYS = {"eventId", "eventType", "occurredAt", "version", "requestId", "orderId", "expertId", "roleId", "roleName",
                 "seniorityLevel", "startDate", "endDate", "team", "teamId", "idempotencyKey"}


class MockConsumer:
    """One mock server for all receivers. `fail` = receivers that answer 500 until `heal()`."""

    def __init__(self):
        self.calls = []  # (receiver, idempotency key, payload) of every call
        self.accepted = {}  # receiver -> {key: payload}: what an idempotent consumer stored
        self.fail = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        receiver = request.url.host.split(".")[0]  # group2.test -> group2
        import json
        payload = json.loads(request.content)
        key = request.headers.get("Idempotency-Key")
        self.calls.append((receiver, key, payload))
        if receiver in self.fail:
            return httpx.Response(500)
        self.accepted.setdefault(receiver, {}).setdefault(key, payload)  # a repeated key is ignored
        return httpx.Response(200)

    def calls_of(self, receiver, *types):
        return [c for c in self.calls if c[0] == receiver and c[2]["eventType"] in (types or HANDOVER_TYPES)]


@pytest.fixture()
def consumer(monkeypatch):
    mock = MockConsumer()
    real = httpx.Client

    def factory(**kwargs):
        kwargs["transport"] = httpx.MockTransport(mock.handler)
        return real(**kwargs)

    monkeypatch.setattr("app.events.httpx", SimpleNamespace(Client=factory))
    for n in (2, 3, 4, 5):
        monkeypatch.setenv(f"GROUP{n}_EVENT_URL", f"http://group{n}.test/events")
    return mock


def ordered(client, sent):
    prepare(client, sent)
    r = award(client, sent["rid"])
    assert r.status_code == 201, r.text
    return r.json()["order"]


def extend(client, order_id, end, headers=CONTRACT_MANAGER, **extra):
    return client.post(f"/api/orders/{order_id}/extend", json={"newEndDate": end, **extra}, headers=headers)


def cancel(client, order_id, reason="Project stopped by the department", headers=CONTRACT_MANAGER, **extra):
    return client.post(f"/api/orders/{order_id}/cancel", json={"reason": reason, **extra} if reason is not None else extra, headers=headers)


# ---------- ExternalExpertSelected after the order ----------

def test_selected_event_is_sent_to_groups_2_3_4_5_when_the_order_is_created(client, sent, consumer):
    order = ordered(client, sent)
    for receiver in ("group2", "group3", "group4", "group5"):
        calls = consumer.calls_of(receiver)
        assert len(calls) == 1, receiver
        _, key, e = calls[0]
        assert e["eventType"] == "ExternalExpertSelected" and key == e["idempotencyKey"] == f"{order['orderId']}:SELECTED:1"
    e = consumer.calls_of("group2")[0][2]
    assert e["expertId"] == "exp-1" and e["orderId"] == order["orderId"] and e["roleId"] == order["roleId"]
    assert e["seniorityLevel"] == "SENIOR" and e["startDate"] == order["startDate"] and e["endDate"] == order["endDate"]
    assert e["team"] == e["teamId"] and e["requestId"] == sent["rid"]


def test_selected_event_has_no_rate_and_no_other_personal_data(client, sent, consumer):
    ordered(client, sent)
    for receiver in ("group2", "group3", "group4", "group5"):
        assert set(consumer.calls_of(receiver)[0][2]) == SELECTED_KEYS, receiver
    text = str(consumer.calls_of("group2")[0][2])
    for forbidden in ("Alex Example", "ext-7f3a9c", "dailyRate", "budget", "supplier", "currency", "offer", "Skills", "Python"):
        assert forbidden not in text, forbidden


def test_groups_2_3_4_get_only_handover_events_group_7_events_stay_with_group_7_and_5(client, sent, consumer):
    ordered(client, sent)
    for receiver in ("group2", "group3", "group4"):
        assert {c[2]["eventType"] for c in consumer.calls if c[0] == receiver} == {"ExternalExpertSelected"}
    assert {c[2]["eventType"] for c in consumer.calls if c[0] == "group5"} >= {"OfferAwarded", "ExternalExpertSelected"}


def test_no_handover_at_the_selection_only_after_the_order(client, sent, consumer):
    a, *_ = prepare(client, sent)
    assert [c for c in consumer.calls if c[2]["eventType"] in HANDOVER_TYPES] == []
    assert award(client, sent["rid"]).status_code == 201
    assert len(consumer.calls_of("group3")) == 1


def test_the_same_expert_is_never_sent_twice_for_the_same_order(client, sent, consumer):
    order = ordered(client, sent)
    assert award(client, sent["rid"]).status_code == 409  # awarding twice is not possible
    assert cancel(client, order["orderId"]).status_code == 200 and cancel(client, order["orderId"]).status_code == 200
    for receiver in ("group2", "group3", "group4", "group5"):
        assert len(consumer.calls_of(receiver, "ExternalExpertSelected")) == 1
        assert len(consumer.calls_of(receiver, "ExternalExpertCancelled")) == 1
    keys = [c[1] for c in consumer.calls if c[0] == "group2"]
    assert len(keys) == len(set(keys))


def test_database_and_code_block_a_second_selected_or_cancelled_for_one_order(client, sent):
    from app.database import SessionLocal
    from app.handover import HandoverAlreadySent, hand_over
    from app.models import ExternalRequest, SupplierOrder
    order = ordered(client, sent)
    with SessionLocal() as db:
        o = db.get(SupplierOrder, order["orderId"])
        item = db.get(ExternalRequest, o.request_id)
        with pytest.raises(HandoverAlreadySent):
            hand_over(db, o, item, "SELECTED", "someone")
        hand_over(db, o, item, "CANCELLED", "someone")
        with pytest.raises(HandoverAlreadySent):
            hand_over(db, o, item, "CANCELLED", "someone")
        db.rollback()


# ---------- ExternalExpertChanged (extension) ----------

def test_extension_sends_changed_with_the_new_end_date_and_updates_the_budget(client, sent, consumer):
    order = ordered(client, sent)
    new_end = "2028-01-31"
    r = extend(client, order["orderId"], new_end, additionalPersonDays=20, reason="Project runs longer")
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["endDate"] == new_end and o["status"] == "ORDERED" and o["volumePersonDays"] == order["volumePersonDays"] + 20
    assert o["budget"] == round(o["dailyRate"] * o["volumePersonDays"], 2)
    for receiver in ("group2", "group3", "group4", "group5"):
        calls = consumer.calls_of(receiver, "ExternalExpertChanged")
        assert len(calls) == 1, receiver
        _, key, e = calls[0]
        assert key == e["idempotencyKey"] == f"{order['orderId']}:CHANGED:1"
        assert e["endDate"] == new_end and e["previousEndDate"] == order["endDate"] and e["changeType"] == "EXTENSION"
        assert e["expertId"] == "exp-1" and e["startDate"] == order["startDate"] and "budget" not in e and "dailyRate" not in e


def test_same_extension_again_is_safe_and_sends_nothing(client, sent, consumer):
    order = ordered(client, sent)
    assert extend(client, order["orderId"], "2028-01-31").status_code == 200
    again = extend(client, order["orderId"], "2028-01-31")
    assert again.status_code == 200 and again.json()["endDate"] == "2028-01-31"
    assert len(consumer.calls_of("group2", "ExternalExpertChanged")) == 1


def test_two_different_extensions_are_two_events_with_different_keys(client, sent, consumer):
    order = ordered(client, sent)
    extend(client, order["orderId"], "2028-01-31")
    extend(client, order["orderId"], "2028-03-31")
    keys = [c[1] for c in consumer.calls_of("group3", "ExternalExpertChanged")]
    assert keys == [f"{order['orderId']}:CHANGED:1", f"{order['orderId']}:CHANGED:2"]


def test_extension_needs_a_later_end_date(client, sent, consumer):
    order = ordered(client, sent)
    for end in (order["endDate"], "2020-01-01"):
        r = extend(client, order["orderId"], end)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "INVALID_END_DATE", end
    assert consumer.calls_of("group2", "ExternalExpertChanged") == []


# ---------- ExternalExpertCancelled (cancellation, termination) ----------

def test_cancellation_sends_cancelled_and_sets_the_status(client, sent, consumer):
    order = ordered(client, sent)
    r = cancel(client, order["orderId"])
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED" and r.json()["endDate"] == order["endDate"]
    for receiver in ("group2", "group3", "group4", "group5"):
        _, key, e = consumer.calls_of(receiver, "ExternalExpertCancelled")[0]
        assert key == f"{order['orderId']}:CANCELLED:1" and e["lastDay"] is None and e["expertId"] == "exp-1"
        assert e["cancelledAt"] and e["startDate"] == order["startDate"] and "reason" not in e and "Project stopped" not in str(e)


def test_early_termination_has_a_last_day(client, sent, consumer):
    order = ordered(client, sent)
    last = order["startDate"]
    r = cancel(client, order["orderId"], lastDay=last)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED" and r.json()["endDate"] == last
    e = consumer.calls_of("group4", "ExternalExpertCancelled")[0][2]
    assert e["lastDay"] == last and e["endDate"] == last


def test_cancellation_needs_a_reason_and_a_valid_last_day(client, sent, consumer):
    order = ordered(client, sent)
    for reason in (None, "", "short"):
        r = cancel(client, order["orderId"], reason=reason)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "REASON_REQUIRED", reason
    r = cancel(client, order["orderId"], lastDay="2020-01-01")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "INVALID_LAST_DAY"
    assert consumer.calls_of("group2", "ExternalExpertCancelled") == []
    assert client.get(f"/api/orders/{order['orderId']}", headers=CONTRACT_MANAGER).json()["status"] == "ORDERED"


def test_cancelled_order_cannot_be_extended_and_is_no_budget(client, sent, consumer):
    order = ordered(client, sent)
    assert client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()["totalBudget"]["EUR"] == order["budget"]
    cancel(client, order["orderId"])
    r = extend(client, order["orderId"], "2028-01-31")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ORDER_CANCELLED"
    o = client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()
    assert o["totalBudget"] == {} and o["orderCount"] == 1
    assert award(client, sent["rid"]).status_code == 409  # a cancelled request cannot be awarded again


def test_audit_and_handover_list(client, sent, consumer):
    order = ordered(client, sent)
    extend(client, order["orderId"], "2028-01-31", reason="Project runs longer")
    cancel(client, order["orderId"])
    actions = [e["action"] for e in client.get("/api/audit-log?entity=order", headers=SOURCING_MANAGER).json()]
    assert sorted(actions) == ["CANCEL", "CREATE", "EXTEND"]
    h = client.get(f"/api/orders/{order['orderId']}/handover", headers=SOURCING_MANAGER).json()
    assert [(x["kind"], x["eventType"], x["sequence"]) for x in h] == [
        ("SELECTED", "ExternalExpertSelected", 1), ("CHANGED", "ExternalExpertChanged", 1), ("CANCELLED", "ExternalExpertCancelled", 1)]
    assert h[1]["newEndDate"] == "2028-01-31" and h[1]["reason"] == "Project runs longer" and h[0]["idempotencyKey"].endswith(":SELECTED:1")
    assert h[0]["delivery"] == {r: "delivered" for r in ("group2", "group3", "group4", "group5")}


# ---------- a failing consumer, retry without duplicates ----------

def test_failed_webhook_is_noted_and_can_be_sent_again_without_a_duplicate(client, sent, consumer):
    consumer.fail.add("group3")
    order = ordered(client, sent)  # our own work does not stop
    ev = client.get("/api/events?event_type=ExternalExpertSelected", headers=SOURCING_MANAGER).json()[0]
    assert ev["delivery"]["group3"].startswith("failed") and ev["delivery"]["group2"] == "delivered"
    assert "group3" not in consumer.accepted

    consumer.fail.clear()
    r = client.post(f"/api/events/{ev['id']}/redeliver", headers=CONTRACT_MANAGER)
    assert r.status_code == 200 and r.json()["delivery"]["group3"] == "delivered"
    assert list(consumer.accepted["group3"]) == [f"{order['orderId']}:SELECTED:1"]  # same key as the first try
    first_try, retry = consumer.calls_of("group3")
    assert first_try[1] == retry[1] and first_try[2]["eventId"] == retry[2]["eventId"]

    before = len(consumer.calls)
    client.post(f"/api/events/{ev['id']}/redeliver", headers=SOURCING_MANAGER)  # nothing failed any more
    assert len(consumer.calls) == before and len(consumer.calls_of("group2")) == 1


def test_redeliver_permissions_and_unknown_event(client, sent, consumer):
    ordered(client, sent)
    ev = client.get("/api/events?event_type=ExternalExpertSelected", headers=SOURCING_MANAGER).json()[0]
    for headers in (HIRING_MANAGER, VIEWER):
        assert client.post(f"/api/events/{ev['id']}/redeliver", headers=headers).status_code == 403
    assert client.post("/api/events/99999/redeliver", headers=CONTRACT_MANAGER).status_code == 404
    assert client.post(f"/api/events/{ev['id']}/redeliver?receiver=group9", headers=CONTRACT_MANAGER).status_code == 422


# ---------- roles and keys ----------

def test_only_the_contract_manager_can_extend_or_cancel(client, sent, consumer):
    order = ordered(client, sent)
    for headers in (SOURCING_MANAGER, HIRING_MANAGER, VIEWER):
        assert extend(client, order["orderId"], "2028-01-31", headers=headers).status_code == 403
        assert cancel(client, order["orderId"], headers=headers).status_code == 403
    assert extend(client, "unknown", "2028-01-31").status_code == 404 and cancel(client, "unknown").status_code == 404
    assert consumer.calls_of("group2", "ExternalExpertChanged", "ExternalExpertCancelled") == []


def _login_mode(monkeypatch, keys):
    monkeypatch.setenv("AUTH_MODE", "login")
    monkeypatch.setenv("APP_USERS", "abbasi:Secret-1:SOURCING_MANAGER;carla:Secret-3:CONTRACT_MANAGER")
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("API_KEYS", keys)
    monkeypatch.setattr("time.sleep", lambda s: None)


KEYS = "group2:key-two:EVENT_READER;group3:key-three:EVENT_READER;group4:key-four:EVENT_READER;group5:key-five:READER;group1:key-one"


def test_event_reader_key_sees_only_events_sent_to_its_group_and_nothing_else(client, sent, monkeypatch):
    ordered(client, sent)  # dev mode: request flow, offers, order
    _login_mode(monkeypatch, KEYS)
    two = {"X-API-Key": "key-two"}
    ev = client.get("/api/events", headers=two).json()
    assert {e["eventType"] for e in ev} == {"ExternalExpertSelected"} and all("group2" in e["delivery"] for e in ev)
    assert client.get("/api/events?event_type=OfferAwarded", headers=two).json() == []  # not for group 2
    assert client.get("/api/events?event_type=ExternalExpertSelected&after_id=99999", headers=two).json() == []
    for path in ("/api/offers", "/api/orders", "/api/suppliers", "/api/audit-log"):
        assert client.get(path, headers=two).status_code == 403, path
    assert client.post("/api/requests/x/award", headers=two).status_code == 403
    seen = client.get("/api/requests", headers=two)  # like a guest: the requests, but not the suppliers and rates
    assert seen.status_code == 200 and all(r["dispatches"] == [] for r in seen.json())
    assert client.get("/api/events", headers={"X-API-Key": "wrong"}).status_code == 401
    # the other groups see their own events: group 5 (READER) also sees OfferAwarded, group 3 not
    assert {e["eventType"] for e in client.get("/api/events", headers={"X-API-Key": "key-five"}).json()} >= {"OfferAwarded", "ExternalExpertSelected"}
    assert "OfferAwarded" not in {e["eventType"] for e in client.get("/api/events", headers={"X-API-Key": "key-three"}).json()}


def test_event_reader_uses_after_id_as_cursor(client, sent, monkeypatch):
    order = ordered(client, sent)
    _login_mode(monkeypatch, KEYS)
    four = {"X-API-Key": "key-four"}
    first = client.get("/api/events?limit=1", headers=four).json()
    assert len(first) == 1
    assert client.get(f"/api/events?after_id={first[0]['id']}", headers=four).json() == []
    token = client.post("/api/auth/login", json={"username": "carla", "password": "Secret-3"}).json()["token"]
    assert client.post(f"/api/orders/{order['orderId']}/extend", json={"newEndDate": "2028-01-31"},
                       headers={"Authorization": f"Bearer {token}"}).status_code == 200
    new = client.get(f"/api/events?after_id={first[0]['id']}", headers=four).json()
    assert [e["eventType"] for e in new] == ["ExternalExpertChanged"]


def test_api_keys_can_never_extend_or_cancel(client, sent, monkeypatch):
    order = ordered(client, sent)
    _login_mode(monkeypatch, KEYS)
    for key in ("key-one", "key-two", "key-five"):
        h = {"X-API-Key": key}
        assert client.post(f"/api/orders/{order['orderId']}/extend", json={"newEndDate": "2028-01-31"}, headers=h).status_code == 403, key
        assert client.post(f"/api/orders/{order['orderId']}/cancel", json={"reason": "A long enough reason"}, headers=h).status_code == 403, key
        assert client.post("/api/events/1/redeliver", headers=h).status_code == 403, key
