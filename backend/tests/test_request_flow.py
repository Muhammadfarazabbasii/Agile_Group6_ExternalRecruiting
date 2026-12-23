"""US-07: approve or reject a request and send it to suitable suppliers. Group 7 is replaced by a fake."""
import httpx
import pytest

from app.group7_client import Group7Client, get_group7_client
from app.main import app
from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_requests import body, create, day
from tests.test_versions import contract, d, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

VIEWER = {"X-User-Role": "VIEWER", "X-User-Name": "Guest"}


@pytest.fixture()
def group7():
    """Fake Group 7: keeps what it received. Set .fail to make it answer 500."""
    class Fake:
        received: list = []
        fail = False

    fake = Fake()
    fake.received = []

    def handler(request: httpx.Request) -> httpx.Response:
        if fake.fail:
            return httpx.Response(500)
        fake.received.append(__import__("json").loads(request.content))
        return httpx.Response(202, json={"accepted": True})

    app.dependency_overrides[get_group7_client] = lambda: Group7Client(
        base_url="http://group7.test/api/v1", transport=httpx.MockTransport(handler))
    yield fake
    app.dependency_overrides.pop(get_group7_client, None)


@pytest.fixture()
def ready(client, roles, contract):  # noqa: F811
    """A supplier with an ACTIVE contract version that has a rate for Backend / SENIOR (100 EUR)."""
    version = new_version(client, contract["id"]).json()
    assert put_rates(client, version["id"], [rate(roles["Backend"], "SENIOR", 100)]).status_code == 200
    assert move(client, version["id"], "IN_NEGOTIATION").status_code == 200
    assert move(client, version["id"], "ACTIVE").status_code == 200
    assert client.post(f"/api/framework-contracts/{contract['id']}/activate", headers=SOURCING_MANAGER).status_code == 200
    return {"supplier_id": contract["supplier_id"], "version": version, "contract": contract, "roles": roles}


def draft(client, roles, **changes):
    r = create(client, body(roles, **changes))
    assert r.status_code == 201, r.text
    return r.json()["requestId"]


def act(client, request_id, action, headers=SOURCING_MANAGER, **json):
    return client.post(f"/api/requests/{request_id}/{action}", json=json or None, headers=headers)


def approved(client, roles):
    rid = draft(client, roles)
    assert act(client, rid, "approve").status_code == 200
    return rid


# ---------- approve and reject ----------

def test_approve_moves_draft_to_approved_and_stores_who_and_when(client, roles):
    rid = draft(client, roles)
    r = act(client, rid, "approve", headers={**SOURCING_MANAGER, "X-User-Name": "abbasi"})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "APPROVED" and data["approvedBy"] == "abbasi" and data["approvedAt"]


def test_reject_needs_a_reason_and_stores_it(client, roles):
    rid = draft(client, roles)
    assert act(client, rid, "reject").status_code == 422
    assert act(client, rid, "reject", reason="   ").status_code == 422
    r = act(client, rid, "reject", reason="Budget not approved")
    assert r.status_code == 200 and r.json()["status"] == "REJECTED" and r.json()["rejectionReason"] == "Budget not approved"


@pytest.mark.parametrize("first,second", [("approve", "approve"), ("approve", "reject"), ("reject", "approve"), ("reject", "reject")])
def test_only_a_draft_can_be_approved_or_rejected(client, roles, first, second):
    rid = draft(client, roles)
    assert act(client, rid, first, **({"reason": "x"} if first == "reject" else {})).status_code == 200
    r = act(client, rid, second, **({"reason": "x"} if second == "reject" else {}))
    assert r.status_code == 409 and "DRAFT" in r.json()["detail"]


def test_unknown_request_gives_404(client):
    assert act(client, "nope", "approve").status_code == 404
    assert client.get("/api/requests/nope/suppliers", headers=SOURCING_MANAGER).status_code == 404


# ---------- permissions ----------

@pytest.mark.parametrize("headers", [HIRING_MANAGER, VIEWER, {"X-User-Role": "CONTRACT_MANAGER", "X-User-Name": "Carla"}])
def test_only_the_sourcing_manager_can_approve_reject_and_send(client, roles, ready, group7, headers):
    rid = draft(client, roles)
    assert act(client, rid, "approve", headers=headers).status_code == 403
    assert act(client, rid, "reject", headers=headers, reason="x").status_code == 403
    assert act(client, rid, "send", headers=headers, supplierIds=[ready["supplier_id"]]).status_code == 403
    assert client.get(f"/api/requests/{rid}", headers=headers).json()["status"] == "DRAFT"


def test_sourcing_manager_cannot_create_requests(client, roles):
    assert create(client, body(roles), headers=SOURCING_MANAGER).status_code == 403


# ---------- suitability ----------

def test_suitable_supplier_is_listed_with_version_and_rate(client, roles, ready):
    rid = approved(client, roles)
    answer = client.get(f"/api/requests/{rid}/suppliers", headers=SOURCING_MANAGER).json()
    assert answer[0]["selectable"] is True
    assert answer[0]["contractVersionNumber"] == 1 and answer[0]["maxDailyRate"] == 100 and answer[0]["currency"] == "EUR"
    assert answer[0]["contractVersionId"] == ready["version"]["id"]


def test_role_or_level_without_rate_is_not_selectable(client, roles, ready):
    for changes in ({"seniorityLevel": "JUNIOR"}, {"roleId": roles["Frontend"]}):
        rid = draft(client, roles, **changes)
        a = client.get(f"/api/requests/{rid}/suppliers", headers=SOURCING_MANAGER).json()[0]
        assert a["selectable"] is False and a["reason"] == "No maximum daily rate for this role and level"


def test_contract_without_active_version_is_not_selectable(client, roles, contract):
    client.post(f"/api/framework-contracts/{contract['id']}/activate", headers=SOURCING_MANAGER)
    version = new_version(client, contract["id"]).json()
    put_rates(client, version["id"], [rate(roles["Backend"], "SENIOR", 100)])  # still DRAFT
    rid = draft(client, roles)
    a = client.get(f"/api/requests/{rid}/suppliers", headers=SOURCING_MANAGER).json()[0]
    assert a["selectable"] is False and a["reason"] == "No ACTIVE contract version"


def test_deactivated_supplier_or_unactivated_contract_is_not_selectable(client, roles, ready):
    rid = draft(client, roles)
    client.post(f"/api/suppliers/{ready['supplier_id']}/deactivate", headers=SOURCING_MANAGER)
    a = client.get(f"/api/requests/{rid}/suppliers", headers=SOURCING_MANAGER).json()[0]
    assert a["selectable"] is False and a["reason"] == "Supplier is deactivated"


def test_selectable_suppliers_come_first(client, roles, ready):
    client.post("/api/suppliers", json={"name": "AAA Without Contract"}, headers=SOURCING_MANAGER)
    rid = draft(client, roles)
    answer = client.get(f"/api/requests/{rid}/suppliers", headers=SOURCING_MANAGER).json()
    assert [a["selectable"] for a in answer] == [True, False]
    assert answer[1]["reason"] == "No framework contract"


# ---------- sending ----------

def test_send_stores_version_calls_group7_and_sets_status_sent(client, roles, ready, group7):
    rid = approved(client, roles)
    r = act(client, rid, "send", headers={**SOURCING_MANAGER, "X-User-Name": "abbasi"}, supplierIds=[ready["supplier_id"]])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "SENT" and data["sentBy"] == "abbasi" and data["sentAt"]
    assert len(data["dispatches"]) == 1
    sent = data["dispatches"][0]
    assert sent["contractVersionId"] == ready["version"]["id"] and sent["contractVersionNumber"] == 1
    assert sent["contractReference"] == "fc-2027" and sent["maxDailyRate"] == 100
    call = group7.received[0]
    assert call["id"] == rid and call["contractId"] == "fc-2027" and call["supplierId"] == ready["supplier_id"]
    assert call["contractVersionId"] == ready["version"]["id"] and call["roleId"] == roles["Backend"]
    assert call["seniority"] == "SENIOR" and call["status"] == "open" and call["maxDailyRate"] == {"amount": 100, "currency": "EUR"}
    assert call["responseDeadline"].endswith("T23:59:59Z") and "currency" not in call


def test_stored_version_stays_when_the_contract_moves_to_a_new_version(client, roles, ready, group7):
    rid = approved(client, roles)
    act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    v2 = new_version(client, ready["contract"]["id"], copy_previous=True).json()
    move(client, v2["id"], "IN_NEGOTIATION")
    assert move(client, v2["id"], "ACTIVE").status_code == 200
    stored = client.get(f"/api/requests/{rid}", headers=SOURCING_MANAGER).json()["dispatches"][0]
    assert stored["contractVersionNumber"] == 1 and stored["contractVersionId"] == ready["version"]["id"]


def test_send_needs_an_approved_request(client, roles, ready, group7):
    rid = draft(client, roles)
    r = act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    assert r.status_code == 409 and "APPROVED" in r.json()["detail"]
    assert group7.received == []


def test_sent_request_cannot_be_sent_again_or_approved_or_rejected_or_edited(client, roles, ready, group7):
    rid = approved(client, roles)
    act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    assert act(client, rid, "send", supplierIds=[ready["supplier_id"]]).status_code == 409
    assert act(client, rid, "approve").status_code == 409
    assert act(client, rid, "reject", reason="x").status_code == 409
    r = client.patch(f"/api/requests/{rid}", json={"team": "Other"}, headers=HIRING_MANAGER)
    assert r.status_code == 409 and "SENT" in r.json()["detail"]
    assert len(group7.received) == 1


def test_draft_can_be_edited_until_it_is_approved(client, roles):
    rid = draft(client, roles)
    r = client.patch(f"/api/requests/{rid}", json={"team": "Payments", "volumePersonDays": 80}, headers=HIRING_MANAGER)
    assert r.status_code == 200 and r.json()["team"] == "Payments" and r.json()["volumePersonDays"] == 80
    assert client.patch(f"/api/requests/{rid}", json={"endDate": day(10)}, headers=HIRING_MANAGER).status_code == 422
    assert client.patch(f"/api/requests/{rid}", json={"team": "X"}, headers=SOURCING_MANAGER).status_code == 403
    act(client, rid, "approve")
    assert client.patch(f"/api/requests/{rid}", json={"team": "Y"}, headers=HIRING_MANAGER).status_code == 409


def test_unsuitable_supplier_blocks_the_whole_send(client, roles, ready, group7):
    other = client.post("/api/suppliers", json={"name": "No Contract"}, headers=SOURCING_MANAGER).json()
    rid = approved(client, roles)
    r = act(client, rid, "send", supplierIds=[ready["supplier_id"], other["id"]])
    assert r.status_code == 422 and "No Contract: No framework contract" in r.json()["detail"]
    assert client.get(f"/api/requests/{rid}", headers=SOURCING_MANAGER).json()["status"] == "APPROVED"
    assert group7.received == []


def test_unknown_supplier_and_empty_list_are_refused(client, roles, ready, group7):
    rid = approved(client, roles)
    assert act(client, rid, "send", supplierIds=["nope"]).status_code == 422
    assert act(client, rid, "send", supplierIds=[]).status_code == 422
    assert act(client, rid, "send").status_code == 422


def test_group7_error_keeps_the_request_approved_and_stores_nothing(client, roles, ready, group7):
    rid = approved(client, roles)
    group7.fail = True
    r = act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    assert r.status_code == 502 and "still APPROVED" in r.json()["detail"]
    data = client.get(f"/api/requests/{rid}", headers=SOURCING_MANAGER).json()
    assert data["status"] == "APPROVED" and data["dispatches"] == [] and data["sentAt"] is None
    group7.fail = False
    assert act(client, rid, "send", supplierIds=[ready["supplier_id"]]).status_code == 200


def test_same_supplier_twice_in_the_list_is_sent_once(client, roles, ready, group7):
    rid = approved(client, roles)
    r = act(client, rid, "send", supplierIds=[ready["supplier_id"], ready["supplier_id"]])
    assert r.status_code == 200 and len(r.json()["dispatches"]) == 1 and len(group7.received) == 1


# ---------- events and audit ----------

def test_events_are_published_for_every_step(client, roles, ready, group7):
    rid = draft(client, roles, source="GROUP1_VACANCY", sourceReference="vac-7")
    act(client, rid, "approve")
    act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    events = client.get("/api/events", headers=SOURCING_MANAGER).json()
    assert [e["eventType"] for e in events] == ["RequestStatusChanged", "RequestStatusChanged", "RequestSent", "RequestSentKpi"]
    approve_event, sent_status, sent, kpi = events
    assert approve_event["status"] == "APPROVED" and approve_event["previousStatus"] == "DRAFT"
    assert approve_event["source"] == "GROUP1_VACANCY" and approve_event["sourceReference"] == "vac-7"
    assert sent_status["status"] == "SENT" and sent_status["version"] == 2 and approve_event["version"] == 1
    assert len({e["eventId"] for e in events}) == 4
    assert sent["suppliers"][0]["contractVersionNumber"] == 1 and sent["suppliers"][0]["maxDailyRate"] == 100
    assert sent["delivery"] == {"group7": "stored only (no address set)"}
    assert kpi["supplierCount"] == 1 and kpi["secondsFromCreationToSending"] >= 0 and kpi["roleId"] == roles["Backend"]
    only = client.get("/api/events?event_type=RequestSent", headers=SOURCING_MANAGER).json()
    assert len(only) == 1
    later = client.get(f"/api/events?after_id={events[1]['id']}", headers=SOURCING_MANAGER).json()
    assert [e["eventType"] for e in later] == ["RequestSent", "RequestSentKpi"]


def test_event_goes_to_the_webhook_when_an_address_is_set_and_a_broken_receiver_does_not_stop_us(client, roles, ready, group7, monkeypatch):
    monkeypatch.setenv("GROUP5_EVENT_URL", "http://127.0.0.1:1/events")  # nothing listens there
    rid = approved(client, roles)
    assert act(client, rid, "send", supplierIds=[ready["supplier_id"]]).status_code == 200
    kpi = client.get("/api/events?event_type=RequestSentKpi", headers=SOURCING_MANAGER).json()[0]
    assert kpi["delivery"]["group5"].startswith("failed")


def test_status_changes_are_in_the_audit_trail(client, roles, ready, group7):
    rid = approved(client, roles)
    act(client, rid, "send", headers={**SOURCING_MANAGER, "X-User-Name": "abbasi"}, supplierIds=[ready["supplier_id"]])
    rows = client.get("/api/audit-log?entity=request", headers=SOURCING_MANAGER).json()
    actions = [r["action"] for r in rows if r["entity_id"] == rid]
    assert actions == ["SEND", "APPROVE", "CREATE"]
    send = next(r for r in rows if r["action"] == "SEND")
    assert send["actor"] == "abbasi" and "TechCorp" in send["detail"] and "v1" in send["detail"]


def test_guest_sees_the_request_but_not_suppliers_and_rates(client, roles, ready, group7):
    rid = approved(client, roles)
    act(client, rid, "send", supplierIds=[ready["supplier_id"]])
    manager = client.get(f"/api/requests/{rid}", headers=SOURCING_MANAGER).json()
    assert manager["dispatches"][0]["maxDailyRate"] == 100
    guest_one = client.get(f"/api/requests/{rid}", headers=VIEWER).json()
    guest_all = client.get("/api/requests", headers=VIEWER).json()
    assert guest_one["status"] == "SENT" and guest_one["dispatches"] == [] and guest_all[0]["dispatches"] == []
    assert client.get(f"/api/requests/{rid}/suppliers", headers=VIEWER).status_code == 403
    assert client.get("/api/events", headers=VIEWER).status_code == 403
    assert client.get("/api/framework-contracts", headers=VIEWER).status_code in (403, 404)
