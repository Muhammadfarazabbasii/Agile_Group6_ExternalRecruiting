"""US-10: the Contract Manager awards the selected offer, rejects the others and creates the order."""
from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_auth_login import login_mode  # noqa: F401 (fixture)
from tests.test_offer_selection import CONTRACT_MANAGER, expert, make, select  # noqa: F401
from tests.test_offers import offer, post, sent  # noqa: F401 (fixtures)
from tests.test_request_flow import VIEWER, group7  # noqa: F401 (fixtures)
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)


def award(client, rid, headers=CONTRACT_MANAGER, **json):
    return client.post(f"/api/requests/{rid}/award", json=json or None, headers=headers)


def prepare(client, sent):
    """Three offers: off-1 (COMPLIANT, selected), off-2 (COMPLIANT), off-3 (NON_COMPLIANT)."""
    a, b = make(client, sent, 1, rate_=85, travel=40), make(client, sent, 2, rate_=70)
    c = post(client, offer(sent, n=3, rate=500, expertId="exp-3")).json()
    assert select(client, a["offerId"]).status_code == 200
    return a, b, c


# ---------- award, reject, order ----------

def test_award_creates_order_awards_selected_and_rejects_all_others(client, sent):
    a, b, c = prepare(client, sent)
    r = award(client, sent["rid"], note="Approved by budget owner")
    assert r.status_code == 201, r.text
    body = r.json()
    o = body["order"]
    assert o["status"] == "ORDERED" and o["offerId"] == a["offerId"] and o["externalOfferId"] == "off-1"
    assert o["expert"]["expertId"] == "exp-1" and o["expert"]["pseudonymId"] == "ext-7f3a9c"
    assert o["roleName"] == "Backend" and o["seniorityLevel"] == "SENIOR" and o["dailyRate"] == 85 and o["currency"] == "EUR"
    assert o["startDate"] and o["endDate"] and o["volumePersonDays"] > 0 and o["note"] == "Approved by budget owner"
    assert o["contractVersionNumber"] == a["contractVersionNumber"] and o["contractReference"] == "fc-2027"
    assert o["orderNumber"].startswith("ORD-") and o["createdBy"] == "Cora"
    assert {d["externalOfferId"]: d["decision"] for d in body["decisions"]} == {"off-1": "AWARDED", "off-2": "REJECTED", "off-3": "REJECTED"}
    status = {x["externalOfferId"]: x["status"] for x in client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()}
    assert status == {"off-1": "AWARDED", "off-2": "REJECTED", "off-3": "REJECTED"}


def test_budget_is_daily_rate_times_person_days_in_cents(client, sent):
    a, *_ = prepare(client, sent)
    days = client.get(f"/api/requests/{sent['rid']}", headers=HIRING_MANAGER).json()["volumePersonDays"]
    o = award(client, sent["rid"]).json()["order"]
    assert o["budget"] == round(85 * days, 2) and o["volumePersonDays"] == days
    assert "travel surcharge not included" in o["budgetBasis"]


def test_calc_budget_rounds_to_cents():
    from app.routers.orders import calc_budget
    assert calc_budget(85, 120) == 10200.0
    assert calc_budget(99.99, 10.5) == 1049.90  # 1049.895 rounds half up
    assert calc_budget(100.10, 0.5) == 50.05


def test_awarding_twice_is_not_possible(client, sent):
    prepare(client, sent)
    assert award(client, sent["rid"]).status_code == 201
    r = award(client, sent["rid"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALREADY_AWARDED"
    assert len(client.get("/api/orders", headers=CONTRACT_MANAGER).json()) == 1
    assert len(client.get("/api/events?event_type=OfferAwarded", headers=SOURCING_MANAGER).json()) == 1


def test_award_needs_a_selected_offer(client, sent):
    make(client, sent, 1)
    r = award(client, sent["rid"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_SELECTED_OFFER"
    assert client.get("/api/orders", headers=CONTRACT_MANAGER).json() == []
    assert award(client, "does-not-exist").status_code == 404


def test_no_new_offers_after_the_award_but_a_repeated_known_offer_is_fine(client, sent):
    prepare(client, sent)
    award(client, sent["rid"])
    r = post(client, offer(sent, n=9, rate=60))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REQUEST_ALREADY_ORDERED"
    assert post(client, offer(sent, n=1, rate=85, expertId="exp-1")).status_code == 200


def test_select_is_not_possible_after_the_award(client, sent):
    a, b, _ = prepare(client, sent)
    award(client, sent["rid"])
    assert select(client, b["offerId"]).status_code == 409


# ---------- events ----------

def test_events_one_awarded_and_one_rejected_per_other_offer(client, sent):
    prepare(client, sent)
    award(client, sent["rid"])
    awarded = client.get("/api/events?event_type=OfferAwarded", headers=SOURCING_MANAGER).json()
    rejected = client.get("/api/events?event_type=OfferRejected", headers=SOURCING_MANAGER).json()
    assert len(awarded) == 1 and sorted(awarded[0]["delivery"]) == ["group5", "group7"]
    e = awarded[0]
    assert e["externalOfferId"] == "off-1" and e["requestId"] == sent["rid"] and e["supplierId"] == sent["supplier"]
    assert e["dailyRate"] == 85 and e["currency"] == "EUR" and e["budget"] > 0 and e["orderStatus"] == "ORDERED"
    assert e["contractId"] == "fc-2027" and e["contractVersionNumber"] == 1 and e["orderId"] and e["startDate"] and e["endDate"]
    assert "displayName" not in e and "expertName" not in e
    assert len(rejected) == 2 and all(sorted(x["delivery"]) == ["group7"] for x in rejected)
    assert {x["externalOfferId"] for x in rejected} == {"off-2", "off-3"}
    assert all(x["reasonCode"] == "ANOTHER_OFFER_AWARDED" and x["awardedExternalOfferId"] == "off-1" for x in rejected)
    assert all("dailyRate" not in x for x in rejected)


def test_no_events_and_no_order_when_the_award_is_blocked(client, sent):
    make(client, sent, 1)
    award(client, sent["rid"])
    for t in ("OfferAwarded", "OfferRejected"):
        assert client.get(f"/api/events?event_type={t}", headers=SOURCING_MANAGER).json() == []


def test_audit_trail_has_order_award_and_reject_entries(client, sent):
    prepare(client, sent)
    award(client, sent["rid"])
    assert [e["action"] for e in client.get("/api/audit-log?entity=order", headers=SOURCING_MANAGER).json()] == ["CREATE"]
    actions = sorted(e["action"] for e in client.get("/api/audit-log?entity=offer", headers=SOURCING_MANAGER).json() if e["action"] in ("AWARD", "REJECT_OFFER"))
    assert actions == ["AWARD", "REJECT_OFFER", "REJECT_OFFER"]


# ---------- preview, orders, overview ----------

def test_preview_shows_what_will_happen_and_afterwards_the_order(client, sent):
    a, b, c = prepare(client, sent)
    p = client.get(f"/api/requests/{sent['rid']}/award-preview", headers=CONTRACT_MANAGER).json()
    assert p["canAward"] is True and p["selectedOffer"]["offerId"] == a["offerId"] and len(p["otherOffers"]) == 2
    assert p["budget"] == round(85 * p["volumePersonDays"], 2) and p["order"] is None
    award(client, sent["rid"])
    p = client.get(f"/api/requests/{sent['rid']}/award-preview", headers=CONTRACT_MANAGER).json()
    assert p["canAward"] is False and p["blockedCode"] == "ALREADY_AWARDED" and p["order"]["status"] == "ORDERED"


def test_preview_without_selection(client, sent):
    make(client, sent, 1)
    p = client.get(f"/api/requests/{sent['rid']}/award-preview", headers=CONTRACT_MANAGER).json()
    assert p["canAward"] is False and p["blockedCode"] == "NO_SELECTED_OFFER" and p["selectedOffer"] is None


def test_orders_list_and_get(client, sent):
    prepare(client, sent)
    oid = award(client, sent["rid"]).json()["order"]["orderId"]
    assert [o["orderId"] for o in client.get(f"/api/orders?requestId={sent['rid']}", headers=HIRING_MANAGER).json()] == [oid]
    assert client.get(f"/api/orders/{oid}", headers=SOURCING_MANAGER).json()["status"] == "ORDERED"
    assert client.get("/api/orders/unknown", headers=SOURCING_MANAGER).status_code == 404


def test_overview_for_the_contract_manager_dashboard(client, sent):
    make(client, sent, 1)  # offers, nobody selected yet
    o = client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()
    assert len(o["awaitingSelection"]) == 1 and o["awaitingAward"] == [] and o["orderCount"] == 0
    select(client, client.get(f"/api/offers?requestId={sent['rid']}", headers=HIRING_MANAGER).json()[0]["offerId"])
    o = client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()
    assert o["awaitingSelection"] == [] and len(o["awaitingAward"]) == 1
    item = o["awaitingAward"][0]
    assert item["expertLabel"] == "Alex Example" and item["budget"] > 0 and item["dailyRate"] == 90
    award(client, sent["rid"])
    o = client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()
    assert o["awaitingAward"] == [] and o["orderCount"] == 1 and len(o["orders"]) == 1
    assert o["totalBudget"]["EUR"] == o["orders"][0]["budget"]


# ---------- roles and permissions ----------

def test_only_the_contract_manager_can_award(client, sent):
    prepare(client, sent)
    for headers in (SOURCING_MANAGER, HIRING_MANAGER, VIEWER):
        assert award(client, sent["rid"], headers=headers).status_code == 403
    assert client.get("/api/orders", headers=CONTRACT_MANAGER).json() == []
    assert award(client, sent["rid"]).status_code == 201


def _login_mode(monkeypatch, keys=""):
    monkeypatch.setenv("AUTH_MODE", "login")
    monkeypatch.setenv("APP_USERS", "abbasi:Secret-1:SOURCING_MANAGER;ben:Pw-2:HIRING_MANAGER;carla:Secret-3:CONTRACT_MANAGER;guest:Look-4:VIEWER")
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("API_KEYS", keys)
    monkeypatch.setattr("time.sleep", lambda s: None)


def test_api_keys_can_never_award_and_guests_see_no_orders(client, sent, monkeypatch):
    prepare(client, sent)  # prepared in dev mode, then login mode
    _login_mode(monkeypatch, "group1:key-one;group3:key-three;group5:key-five:READER;group7:key-seven:OFFER_INTAKE")
    for key in ("key-one", "key-three", "key-five", "key-seven"):
        assert award(client, sent["rid"], headers={"X-API-Key": key}).status_code == 403, key
    assert award(client, sent["rid"], headers={}).status_code == 401
    assert client.get("/api/orders", headers={"X-API-Key": "key-seven"}).status_code == 403
    guest = client.post("/api/auth/login", json={"username": "guest", "password": "Look-4"}).json()["token"]
    assert client.get("/api/orders", headers={"Authorization": f"Bearer {guest}"}).status_code == 403
    assert client.get("/api/orders", headers={"X-API-Key": "key-five"}).status_code == 200


def test_logged_in_contract_manager_can_award_and_group5_key_sees_no_expert_name(client, sent, monkeypatch):
    prepare(client, sent)
    _login_mode(monkeypatch, "group5:key-five:READER")
    token = client.post("/api/auth/login", json={"username": "carla", "password": "Secret-3"}).json()["token"]
    r = award(client, sent["rid"], headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201 and r.json()["order"]["createdBy"] == "carla" and r.json()["order"]["expert"]["displayName"] == "Alex Example"
    seen = client.get("/api/orders", headers={"X-API-Key": "key-five"}).json()[0]
    assert seen["expert"]["displayName"] is None and seen["expert"]["pseudonymId"] == "ext-7f3a9c"
    ben = client.post("/api/auth/login", json={"username": "ben", "password": "Pw-2"}).json()["token"]
    assert client.get("/api/orders", headers={"Authorization": f"Bearer {ben}"}).status_code == 200
