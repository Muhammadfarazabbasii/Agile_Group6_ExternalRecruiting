"""US-09: compare offers (filters, sorting, distance to the cap) and select one (reason mandatory, only COMPLIANT)."""
from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_auth_login import login_mode  # noqa: F401 (fixture)
from tests.test_offers import CAP, MAX, offer, post, sent  # noqa: F401 (fixtures)
from tests.test_request_flow import VIEWER, group7  # noqa: F401 (fixtures)
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

CONTRACT_MANAGER = {"X-User-Role": "CONTRACT_MANAGER", "X-User-Name": "Cora"}
REASON = "Best match of skills and the lowest rate"


def expert(**changes):
    data = {"pseudonymId": "ext-7f3a9c", "displayName": "Alex Example", "roleId": "r", "seniority": "SENIOR",
            "skills": ["Python", "Azure"], "availability": "available", "availableFrom": "2027-02-01"}
    data.update(changes)
    return data


def make(client, sent, n, rate_=90, travel=None, headers=SOURCING_MANAGER, **expert_changes):
    data = offer(sent, n=n, rate=rate_, travel=travel, expertId=f"exp-{n}", expert=expert(**expert_changes))
    r = post(client, data, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def select(client, offer_id, reason=REASON, headers=HIRING_MANAGER):
    return client.post(f"/api/offers/{offer_id}/select", json={"reason": reason} if reason is not None else {}, headers=headers)


# ---------- expert profile and distance to the cap ----------

def test_offer_carries_expert_profile_role_level_and_distance_to_the_cap(client, sent):
    o = make(client, sent, 1, rate_=80, travel=45)
    assert o["expert"]["pseudonymId"] == "ext-7f3a9c" and o["expert"]["displayName"] == "Alex Example"
    assert o["expert"]["skills"] == ["Python", "Azure"] and o["expert"]["availability"] == "available"
    assert o["expert"]["availableFrom"] == "2027-02-01" and o["roleName"] == "Backend" and o["seniorityLevel"] == "SENIOR"
    assert o["distanceToMaxRate"] == 20 and o["distanceToMaxRatePercent"] == 20.0 and o["distanceToTravelCap"] == CAP - 45
    assert o["status"] == "SUBMITTED" and o["selectable"] is True and o["selection"] is None


def test_offer_without_profile_still_works(client, sent):
    r = post(client, offer(sent, rate=95))
    assert r.status_code == 201 and r.json()["expert"] is None and r.json()["distanceToTravelCap"] == CAP


def test_group5_reader_key_does_not_see_the_expert_name(client, sent, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group5:key-five:READER;group7:key-seven:OFFER_INTAKE")
    make(client, sent, 1, headers={"X-API-Key": "key-seven"})
    e = client.get("/api/offers", headers={"X-API-Key": "key-five"}).json()[0]["expert"]
    assert e["displayName"] is None and e["pseudonymId"] == "ext-7f3a9c"


# ---------- filters and sorting ----------

def test_sort_by_rate_and_distance(client, sent):
    for n, r in ((1, 95), (2, 70), (3, 85)):
        make(client, sent, n, rate_=r)
    rid = sent["rid"]
    asc = [o["dailyRate"] for o in client.get(f"/api/offers?requestId={rid}&sortBy=dailyRate", headers=HIRING_MANAGER).json()]
    desc = [o["dailyRate"] for o in client.get(f"/api/offers?requestId={rid}&sortBy=dailyRate&order=desc", headers=HIRING_MANAGER).json()]
    dist = [o["distanceToMaxRate"] for o in client.get(f"/api/offers?requestId={rid}&sortBy=distanceToMaxRate&order=desc", headers=HIRING_MANAGER).json()]
    assert asc == [70, 85, 95] and desc == [95, 85, 70] and dist == [30, 15, 5]


def test_sort_by_availability_date_puts_missing_dates_last(client, sent):
    make(client, sent, 1, availableFrom="2027-03-01")
    make(client, sent, 2, availableFrom="2027-01-15")
    post(client, offer(sent, n=3))  # no profile
    got = client.get(f"/api/offers?requestId={sent['rid']}&sortBy=availableFrom", headers=HIRING_MANAGER).json()
    assert [o["externalOfferId"] for o in got] == ["off-2", "off-1", "off-3"]


def test_filters_rate_availability_date_compliance_status(client, sent):
    make(client, sent, 1, rate_=70, availability="available", availableFrom="2027-01-10")
    make(client, sent, 2, rate_=90, availability="proposed", availableFrom="2027-03-01")
    make(client, sent, 3, rate_=500, availability="available", availableFrom="2027-01-10")  # NON_COMPLIANT
    q = lambda s: [o["externalOfferId"] for o in client.get(f"/api/offers?requestId={sent['rid']}&{s}&sortBy=dailyRate", headers=HIRING_MANAGER).json()]
    assert q("maxRate=80") == ["off-1"]
    assert q("availability=proposed") == ["off-2"]
    assert q("availability=available") == ["off-1", "off-3"]
    assert q("availableBy=2027-02-01") == ["off-1", "off-3"]
    assert q("compliance=COMPLIANT") == ["off-1", "off-2"]
    assert q("compliance=COMPLIANT&availability=available&maxRate=100") == ["off-1"]
    assert q("status=SELECTED") == []
    assert client.get("/api/offers?sortBy=nonsense", headers=HIRING_MANAGER).status_code == 422
    assert client.get("/api/offers?availability=busy", headers=HIRING_MANAGER).status_code == 422


# ---------- selecting ----------

def test_select_compliant_offer_gets_status_selected_and_stores_reason(client, sent):
    o = make(client, sent, 1)
    r = select(client, o["offerId"])
    assert r.status_code == 200
    b = r.json()
    assert b["status"] == "SELECTED" and b["selectable"] is False
    assert b["selection"]["reason"] == REASON and b["selection"]["selectedBy"] == "Ben" and b["selection"]["selectedAt"]
    again = client.get(f"/api/offers?requestId={sent['rid']}&status=SELECTED", headers=HIRING_MANAGER).json()
    assert [x["offerId"] for x in again] == [o["offerId"]] and again[0]["selection"]["reason"] == REASON


def test_non_compliant_offer_cannot_be_selected(client, sent):
    bad = post(client, offer(sent, n=1, rate=500, expertId="exp-1")).json()
    r = select(client, bad["offerId"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "OFFER_NOT_COMPLIANT"
    assert "above the maximum" in r.json()["detail"]["message"]
    after = client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()[0]
    assert after["status"] == "SUBMITTED" and after["selectable"] is False and after["selection"] is None


def test_reason_is_mandatory(client, sent):
    o = make(client, sent, 1)
    for reason in (None, "", "   ", "too short"):
        r = select(client, o["offerId"], reason=reason)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "REASON_REQUIRED", reason
    assert client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()[0]["status"] == "SUBMITTED"


def test_only_one_offer_per_request_and_selecting_again_is_safe(client, sent):
    a, b = make(client, sent, 1), make(client, sent, 2)
    assert select(client, a["offerId"]).status_code == 200
    again = select(client, a["offerId"], reason="A different reason that is ignored")
    assert again.status_code == 200 and again.json()["selection"]["reason"] == REASON  # nothing changed
    r = select(client, b["offerId"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALREADY_SELECTED"
    listed = {o["externalOfferId"]: o for o in client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()}
    assert listed["off-2"]["selectable"] is False and listed["off-1"]["status"] == "SELECTED"


def test_unknown_offer_is_404(client, sent):
    assert select(client, "does-not-exist").status_code == 404


def test_selection_is_in_the_audit_trail_and_creates_an_event_without_rates_or_names(client, sent):
    o = make(client, sent, 1)
    select(client, o["offerId"])
    log = client.get("/api/audit-log?entity=offer", headers=SOURCING_MANAGER).json()
    entry = next(e for e in log if e["action"] == "SELECT")
    assert entry["actor"] == "Ben" and REASON in entry["detail"] and o["offerId"] == entry["entity_id"]
    ev = client.get("/api/events?event_type=ExternalExpertSelected", headers=SOURCING_MANAGER).json()
    assert len(ev) == 1 and sorted(ev[0]["delivery"]) == ["group2", "group3", "group4", "group5"]
    e = ev[0]
    assert e["expertId"] == "exp-1" and e["requestId"] == sent["rid"] and e["supplierId"] == sent["supplier"]
    assert e["roleId"] == sent["roles"]["Backend"] and e["seniorityLevel"] == "SENIOR" and e["contractId"]
    assert e["startDate"] and e["endDate"] and e["expertPseudonymId"] == "ext-7f3a9c" and e["offerId"] == o["offerId"]
    assert not {"dailyRate", "maxDailyRate", "displayName", "reason", "expertName"} & set(e)


def test_no_event_when_the_selection_is_blocked(client, sent):
    bad = post(client, offer(sent, n=1, rate=500)).json()
    select(client, bad["offerId"])
    select(client, bad["offerId"], reason="x")
    assert client.get("/api/events?event_type=ExternalExpertSelected", headers=SOURCING_MANAGER).json() == []


# ---------- roles and permissions ----------

def test_only_the_hiring_manager_can_select(client, sent):
    o = make(client, sent, 1)
    for headers in (SOURCING_MANAGER, CONTRACT_MANAGER, VIEWER):
        assert select(client, o["offerId"], headers=headers).status_code == 403
    assert client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()[0]["status"] == "SUBMITTED"
    assert select(client, o["offerId"], headers=HIRING_MANAGER).status_code == 200


def test_api_keys_of_other_groups_can_never_select(client, sent, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group1:key-one;group3:key-three;group5:key-five:READER;group7:key-seven:OFFER_INTAKE")
    o = make(client, sent, 1, headers={"X-API-Key": "key-seven"})
    for key in ("key-one", "key-three", "key-five", "key-seven"):
        r = select(client, o["offerId"], headers={"X-API-Key": key})
        assert r.status_code == 403, key
    assert select(client, o["offerId"], headers={}).status_code == 401
    assert select(client, o["offerId"], headers={"X-API-Key": "wrong"}).status_code == 401


def test_sourcing_manager_and_hiring_manager_can_compare_guests_cannot(client, sent):
    make(client, sent, 1)
    assert client.get("/api/offers", headers=SOURCING_MANAGER).status_code == 200
    assert client.get("/api/offers", headers=HIRING_MANAGER).status_code == 200
    assert client.get("/api/offers", headers=VIEWER).status_code == 403
