"""Answers of Group 3 (capacity gap): teamId, one API key per group, find a request by sourceReference, event fields."""
from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_auth_login import login_mode  # noqa: F401 (fixture)
from tests.test_request_flow import act, ready, group7  # noqa: F401 (fixtures)
from tests.test_requests import body, create
from tests.test_versions import contract, roles  # noqa: F401 (fixtures)


def gap(roles, ref="gap-1", **changes):
    data = {"source": "GROUP3_CAPACITY_GAP", "sourceReference": ref, "teamId": "team-42", "fte": 0.5, **changes}
    return body(roles, **data)


def test_team_id_is_accepted_and_shown_as_teamId_and_team(client, roles):
    r = create(client, gap(roles))
    assert r.status_code == 201
    assert r.json()["teamId"] == "team-42" and r.json()["team"] == "team-42" and r.json()["fte"] == 0.5


def test_old_team_field_still_works(client, roles):
    r = create(client, body(roles, team="Payments"))
    assert r.json()["team"] == "Payments" and r.json()["teamId"] == "Payments"


def test_fte_above_one_is_refused_so_group_3_sends_one_request_per_position(client, roles):
    assert create(client, gap(roles, fte=1.5)).status_code == 422
    first = create(client, gap(roles, ref="gap-9-1", fte=1.0))
    second = create(client, gap(roles, ref="gap-9-2", fte=0.5))
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["requestId"] != second.json()["requestId"]


def test_source_reference_is_mandatory_for_group_3(client, roles):
    data = gap(roles)
    del data["sourceReference"]
    assert create(client, data).status_code == 422


def test_request_can_be_found_with_the_own_reference(client, roles):
    created = create(client, gap(roles, ref="gap-7")).json()
    create(client, gap(roles, ref="gap-8"))
    found = client.get("/api/requests", params={"source": "GROUP3_CAPACITY_GAP", "sourceReference": "gap-7"}, headers=HIRING_MANAGER).json()
    assert [r["requestId"] for r in found] == [created["requestId"]]
    assert client.get("/api/requests", params={"sourceReference": "unknown"}, headers=HIRING_MANAGER).json() == []


def test_one_api_key_per_group_and_audit_shows_the_group(client, roles, login_mode, monkeypatch):
    monkeypatch.setenv("API_KEYS", "group1:key-one;group3:key-three")
    r3 = client.post("/api/requests", json=gap(roles), headers={"X-API-Key": "key-three"})
    r1 = client.post("/api/requests", json=body(roles, source="GROUP1_VACANCY", sourceReference="v-1"), headers={"X-API-Key": "key-one"})
    assert r3.status_code == 201 and r3.json()["createdBy"] == "group3"
    assert r1.status_code == 201 and r1.json()["createdBy"] == "group1"
    assert client.post("/api/requests", json=gap(roles, ref="x"), headers={"X-API-Key": "key-two"}).status_code == 401
    # the old single key keeps working
    old = client.post("/api/requests", json=gap(roles, ref="y"), headers={"X-API-Key": "intake-key-1"})
    assert old.json()["createdBy"] == "intake-api"
    # a group key cannot change the catalogue
    assert client.post("/api/role-categories", json={"name": "X"}, headers={"X-API-Key": "key-three"}).status_code == 403


def test_status_event_for_group_3_has_the_fields_of_the_capacity_outlook(client, roles, ready, group7):
    rid = create(client, gap(roles, ref="gap-5")).json()["requestId"]
    assert act(client, rid, "approve").status_code == 200
    event = client.get("/api/events", headers=SOURCING_MANAGER).json()[0]
    assert event["eventType"] == "RequestStatusChanged" and list(event["delivery"]) == ["group3"]
    assert event["sourceReference"] == "gap-5" and event["teamId"] == "team-42" and event["fte"] == 0.5
    assert event["startDate"] and event["endDate"]
