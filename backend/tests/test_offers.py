"""US-08: offers are checked against the price limits of the contract version that was pinned when the request was sent."""
from datetime import date, timedelta

import pytest

from app import offer_rules
from app.offer_rules import check_offer
from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_auth_login import login_mode  # noqa: F401 (fixture)
from tests.test_request_flow import VIEWER, act, draft, group7  # noqa: F401 (fixtures)
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

MAX = 100.0   # maximum daily rate of the pinned version (EUR)
CAP = 60.0    # travel surcharge cap of the pinned version


@pytest.fixture()
def sent(client, roles, contract, group7):  # noqa: F811
    """A SENT request. Its pinned version 1 has a maximum of 100 EUR for Backend/SENIOR and a travel cap of 60."""
    version = new_version(client, contract["id"]).json()
    assert put_rates(client, version["id"], [rate(roles["Backend"], "SENIOR", MAX)], cap=CAP).status_code == 200
    assert move(client, version["id"], "IN_NEGOTIATION").status_code == 200
    assert move(client, version["id"], "ACTIVE").status_code == 200
    assert client.post(f"/api/framework-contracts/{contract['id']}/activate", headers=SOURCING_MANAGER).status_code == 200
    rid = draft(client, roles)
    assert act(client, rid, "approve").status_code == 200
    assert act(client, rid, "send", supplierIds=[contract["supplier_id"]]).status_code == 200
    return {"rid": rid, "supplier": contract["supplier_id"], "contract": contract, "roles": roles, "version": version}


def offer(sent, n=1, rate=90, travel=None, currency="EUR", **changes):
    data = {"id": f"off-{n}", "requestId": sent["rid"], "supplierId": sent["supplier"], "expertId": "exp-017",
            "dailyRate": rate, "currency": currency, "status": "submitted"}
    if travel is not None:
        data["travelSurcharge"] = travel
    data.update(changes)
    return data


def post(client, data, headers=SOURCING_MANAGER):
    return client.post("/api/offers", json=data, headers=headers)


# ---------- the rules alone (no database) ----------

def rules(rate=90, currency="EUR", travel=None, maximum=MAX, rate_currency="EUR", cap=CAP):
    return check_offer(daily_rate=rate, currency=currency, travel_surcharge=travel, max_daily_rate=maximum,
                       rate_currency=rate_currency, travel_cap=cap, version_number=2)


def test_rule_below_the_limit_is_compliant():
    c = rules(rate=99.99)
    assert c.compliance == offer_rules.COMPLIANT and c.reason == "" and c.codes == ""


def test_rule_equal_to_the_limit_is_compliant():
    assert rules(rate=100, travel=60).compliance == offer_rules.COMPLIANT


def test_rule_above_the_limit_is_non_compliant_with_reason():
    c = rules(rate=100.01)
    assert c.compliance == offer_rules.NON_COMPLIANT and c.codes == offer_rules.RATE_ABOVE_MAXIMUM
    assert "100.01" in c.reason and "maximum 100.00" in c.reason and "version 2" in c.reason


def test_rule_missing_rate_is_non_compliant_because_it_cannot_be_checked():
    c = rules(maximum=None, rate_currency=None)
    assert c.compliance == offer_rules.NON_COMPLIANT and c.codes == offer_rules.RATE_MISSING and "cannot be checked" in c.reason


def test_rule_travel_above_cap_equal_cap_and_missing_cap():
    assert rules(travel=60.01).codes == offer_rules.TRAVEL_ABOVE_CAP
    assert rules(travel=60).compliance == offer_rules.COMPLIANT
    assert rules(travel=0).compliance == offer_rules.COMPLIANT
    assert rules(travel=1, cap=None).codes == offer_rules.CAP_MISSING
    assert rules(travel=None, cap=None).compliance == offer_rules.COMPLIANT  # no surcharge, no cap needed


def test_rule_other_currency_is_non_compliant_and_both_problems_are_named():
    assert rules(currency="USD").codes == offer_rules.CURRENCY_MISMATCH
    c = rules(rate=150, travel=70)
    assert c.codes == f"{offer_rules.RATE_ABOVE_MAXIMUM},{offer_rules.TRAVEL_ABOVE_CAP}" and ";" in c.reason


def test_rule_cents_do_not_cause_false_flags():
    assert rules(rate=0.1 + 0.2 + 99.7).compliance == offer_rules.COMPLIANT  # 100.00000000000001


# ---------- the endpoint ----------

def test_offer_below_limit_is_compliant_and_awardable(client, sent):
    r = post(client, offer(sent, rate=90, travel=40))
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["compliance"] == "COMPLIANT" and data["awardable"] is True and data["reason"] == "" and data["reasonCodes"] == []
    assert data["maxDailyRate"] == MAX and data["travelSurchargeCap"] == CAP and data["contractVersionNumber"] == 1
    assert data["externalOfferId"] == "off-1" and data["supplierName"] and data["receivedBy"]


def test_offer_equal_to_the_limits_is_compliant(client, sent):
    assert post(client, offer(sent, rate=MAX, travel=CAP)).json()["compliance"] == "COMPLIANT"


def test_offer_above_daily_limit_is_non_compliant_with_reason_and_not_awardable(client, sent):
    data = post(client, offer(sent, rate=100.5)).json()
    assert data["compliance"] == "NON_COMPLIANT" and data["awardable"] is False
    assert data["reasonCodes"] == ["RATE_ABOVE_MAXIMUM"] and "above the maximum 100.00" in data["reason"]


def test_offer_above_travel_cap_is_non_compliant(client, sent):
    data = post(client, offer(sent, rate=80, travel=60.01)).json()
    assert data["compliance"] == "NON_COMPLIANT" and data["reasonCodes"] == ["TRAVEL_ABOVE_CAP"] and "cap 60.00" in data["reason"]


def test_group_7_style_money_objects_are_accepted(client, sent):
    data = offer(sent, dailyRate={"amount": 90, "currency": "EUR"}, travelSurcharge={"amount": 50, "currency": "EUR"})
    del data["currency"]
    r = post(client, data)
    assert r.status_code == 201 and r.json()["dailyRate"] == 90 and r.json()["travelSurcharge"] == 50 and r.json()["currency"] == "EUR"


def test_check_uses_the_pinned_version_not_the_newer_one(client, sent, roles):  # noqa: F811
    newer = new_version(client, sent["contract"]["id"]).json()
    assert put_rates(client, newer["id"], [rate(roles["Backend"], "SENIOR", 50)], cap=10).status_code == 200
    assert move(client, newer["id"], "IN_NEGOTIATION").status_code == 200
    assert move(client, newer["id"], "ACTIVE").status_code == 200
    data = post(client, offer(sent, rate=90, travel=40)).json()
    assert data["compliance"] == "COMPLIANT" and data["contractVersionNumber"] == 1 and data["maxDailyRate"] == MAX


def test_offer_after_the_response_deadline_is_rejected_and_not_stored(client, sent, monkeypatch):
    deadline = client.get(f"/api/requests/{sent['rid']}", headers=SOURCING_MANAGER).json()["responseDeadline"]
    after = date.fromisoformat(deadline) + timedelta(days=1)
    monkeypatch.setattr("app.routers.offers.local_today", lambda: after)
    r = post(client, offer(sent))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "AFTER_RESPONSE_DEADLINE" and deadline in r.json()["detail"]["message"]
    assert client.get("/api/offers", headers=SOURCING_MANAGER).json() == []
    entries = client.get("/api/audit-log?entity=offer", headers=SOURCING_MANAGER).json()
    assert [e["action"] for e in entries] == ["REJECT"] and "response deadline" in entries[0]["detail"]


def test_offer_on_the_day_of_the_deadline_is_still_taken(client, sent, monkeypatch):
    deadline = client.get(f"/api/requests/{sent['rid']}", headers=SOURCING_MANAGER).json()["responseDeadline"]
    monkeypatch.setattr("app.routers.offers.local_today", lambda: date.fromisoformat(deadline))
    assert post(client, offer(sent)).status_code == 201


def test_unknown_request_unsent_request_unknown_supplier_and_draft_offer_are_refused(client, sent, roles):  # noqa: F811
    r = post(client, offer(sent, requestId="nope"))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "REQUEST_NOT_FOUND"
    other = draft(client, roles)
    r = post(client, offer(sent, n=2, requestId=other))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REQUEST_NOT_SENT"
    r = post(client, offer(sent, n=3, supplierId="sup-99"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SUPPLIER_NOT_ADDRESSED"
    r = post(client, offer(sent, n=4, status="draft"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OFFER_NOT_SUBMITTED"
    assert client.get("/api/offers", headers=SOURCING_MANAGER).json() == []


def test_validation_of_the_payload(client, sent):
    assert post(client, offer(sent, rate=0)).status_code == 422
    assert post(client, offer(sent, rate=-5)).status_code == 422
    assert post(client, offer(sent, currency="EURO")).status_code == 422
    assert post(client, offer(sent, travel=-1)).status_code == 422
    assert post(client, offer(sent, expertId=" ")).status_code == 422
    assert post(client, {"id": "x"}).status_code == 422


def test_same_offer_id_again_returns_the_stored_offer_and_changes_nothing(client, sent):
    first = post(client, offer(sent, rate=90)).json()
    again = post(client, offer(sent, rate=999))  # a retry with other content must not change the stored result
    assert again.status_code == 200 and again.json()["offerId"] == first["offerId"] and again.json()["dailyRate"] == 90
    assert len(client.get("/api/offers", headers=SOURCING_MANAGER).json()) == 1
    clash = post(client, offer(sent, supplierId="sup-99"))
    assert clash.status_code == 409 and clash.json()["detail"]["code"] == "DUPLICATE_OFFER_ID"


def test_list_filters_by_request_and_compliance(client, sent):
    post(client, offer(sent, n=1, rate=90))
    post(client, offer(sent, n=2, rate=500))
    everything = client.get("/api/offers", headers=SOURCING_MANAGER).json()
    assert {o["externalOfferId"] for o in everything} == {"off-1", "off-2"}
    bad = client.get("/api/offers?compliance=NON_COMPLIANT", headers=HIRING_MANAGER).json()
    assert [o["externalOfferId"] for o in bad] == ["off-2"]
    assert len(client.get(f"/api/offers?requestId={sent['rid']}", headers=SOURCING_MANAGER).json()) == 2
    assert client.get("/api/offers?requestId=other", headers=SOURCING_MANAGER).json() == []
    assert client.get("/api/offers?compliance=MAYBE", headers=SOURCING_MANAGER).status_code == 422


def test_audit_trail_and_event_for_group_5(client, sent):
    post(client, offer(sent, n=1, rate=500, travel=70), headers={**SOURCING_MANAGER, "X-User-Name": "abbasi"})
    entry = client.get("/api/audit-log?entity=offer", headers=SOURCING_MANAGER).json()[0]
    assert entry["actor"] == "abbasi" and entry["action"] == "CREATE" and entry["detail"].startswith("NON_COMPLIANT")
    events = [e for e in client.get("/api/events?event_type=OfferChecked", headers=SOURCING_MANAGER).json()]
    assert len(events) == 1 and list(events[0]["delivery"]) == ["group5"]
    e = events[0]
    assert e["compliance"] == "NON_COMPLIANT" and e["reasonCodes"] == ["RATE_ABOVE_MAXIMUM", "TRAVEL_ABOVE_CAP"]
    assert e["requestId"] == sent["rid"] and e["supplierId"] == sent["supplier"] and e["roleId"] == sent["roles"]["Backend"]
    assert e["seniorityLevel"] == "SENIOR" and e["dailyRate"] == 500 and e["maxDailyRate"] == MAX and e["travelSurchargeCap"] == CAP
    assert e["version"] == 1 and e["eventId"] and e["occurredAt"] and "expertName" not in e


# ---------- roles and permissions ----------

def test_only_sourcing_manager_may_record_offers_in_dev_mode(client, sent):
    assert post(client, offer(sent), headers=HIRING_MANAGER).status_code == 403
    assert post(client, offer(sent), headers=VIEWER).status_code == 403
    assert post(client, offer(sent), headers=SOURCING_MANAGER).status_code == 201


def test_guests_do_not_see_offers_but_hiring_manager_does(client, sent):
    post(client, offer(sent))
    assert client.get("/api/offers", headers=VIEWER).status_code == 403
    assert client.get("/api/offers", headers=HIRING_MANAGER).status_code == 200


def test_group_7_key_sends_offers_but_reads_nothing_else(client, sent, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group7:key-seven:OFFER_INTAKE;group5:key-five:READER;group1:key-one")
    seven, five, one = {"X-API-Key": "key-seven"}, {"X-API-Key": "key-five"}, {"X-API-Key": "key-one"}
    r = post(client, offer(sent), headers=seven)
    assert r.status_code == 201 and r.json()["receivedBy"] == "group7"
    assert client.get("/api/suppliers", headers=seven).status_code == 403
    assert client.get("/api/offers", headers=seven).status_code == 403
    assert client.get("/api/audit-log", headers=seven).status_code == 403
    # other keys cannot send offers; the read-only key can read them
    assert post(client, offer(sent, n=2), headers=one).status_code == 403
    assert post(client, offer(sent, n=3), headers=five).status_code == 403
    assert client.get("/api/offers", headers=five).status_code == 200
    # no key, no login
    assert post(client, offer(sent, n=4), headers={}).status_code == 401
    assert post(client, offer(sent, n=5), headers={"X-API-Key": "wrong"}).status_code == 401
