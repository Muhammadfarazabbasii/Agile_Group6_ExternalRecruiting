"""US-12: timesheets and invoices of Group 7 against the order (approve/reject, invoice check, budget use, events)."""
from datetime import date, timedelta
from decimal import Decimal

from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_award_order import award, prepare  # noqa: F401
from tests.test_handover import KEYS, _login_mode  # noqa: F401
from tests.test_offer_selection import CONTRACT_MANAGER  # noqa: F401
from tests.test_offers import offer, post, sent  # noqa: F401 (fixtures)
from tests.test_request_flow import VIEWER, group7  # noqa: F401 (fixtures)
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

from app.billing_rules import budget_use, check_invoice, travel_unit

RATE = 85  # the awarded offer off-1: 85 EUR per day, travel surcharge 40 per day (cap 60)


def check(**kw):
    base = dict(amount=1250, travel_amount=None, invoice_days=None, currency="EUR", order_currency="EUR", approved_days=10,
                approved_travel_days=10, daily_rate=85, unit_travel=Decimal(40))
    base.update(kw)
    return check_invoice(**base)


# ---------- rules without a database ----------

def test_invoice_matches_approved_days_times_rate_plus_travel():
    c = check()
    assert c.status == "MATCH" and c.expected_daily == 850 and c.expected_travel == 400 and c.expected_total == 1250 and c.difference == 0 and c.codes == []


def test_invoice_above_and_below_expected_are_differences():
    above = check(amount=1300)
    assert above.status == "DIFFERENCE" and above.codes == ["AMOUNT_ABOVE_EXPECTED"] and above.difference == 50
    assert "50.0 EUR above the expected 1250.0 EUR" in above.messages[0]
    below = check(amount=1200)
    assert below.codes == ["AMOUNT_BELOW_EXPECTED"] and below.difference == -50
    assert check(amount=1250.005).status == "MATCH"  # inside one cent


def test_travel_part_above_the_allowed_surcharge_is_flagged():
    c = check(amount=1250, travel_amount=600)
    assert c.codes == ["TRAVEL_ABOVE_ALLOWED"] and check(travel_amount=400).status == "MATCH"
    assert check(travel_amount=100).status == "MATCH"  # less travel than allowed is fine


def test_travel_unit_is_the_surcharge_but_never_more_than_the_cap():
    assert travel_unit(40, 60) == Decimal(40) and travel_unit(75, 60) == Decimal(60) and travel_unit(None, 60) == 0
    assert check(unit_travel=travel_unit(75, 60), amount=850 + 600).status == "MATCH"
    assert check(unit_travel=travel_unit(75, 60), amount=850 + 750).codes == ["AMOUNT_ABOVE_EXPECTED"]


def test_other_differences_currency_no_approved_days_days_mismatch():
    assert "CURRENCY_MISMATCH" in check(currency="USD").codes
    c = check(approved_days=0, approved_travel_days=0)
    assert "NO_APPROVED_TIMESHEETS" in c.codes and "AMOUNT_ABOVE_EXPECTED" in c.codes
    assert check(invoice_days=12).codes == ["DAYS_MISMATCH"] and check(invoice_days=10).status == "MATCH"


def test_budget_use_warning_from_80_percent():
    def use(days, invoiced=0):
        return budget_use(budget=10000, daily_rate=100, approved_days=days, pending_days=0, invoiced_amount=invoiced)
    assert use(79).warning is None and use(79).use_percent == 79.0
    assert use(80).warning == "WARNING_80" and use(100).warning == "WARNING_80"
    assert use(101).warning == "EXCEEDED" and use(101).remaining == -100
    assert use(10, invoiced=8000).warning == "WARNING_80" and use(10, invoiced=10100).warning == "EXCEEDED"  # the invoices count too


# ---------- helpers with the database ----------

def ordered(client, sent):
    prepare(client, sent)
    r = award(client, sent["rid"])
    assert r.status_code == 201, r.text
    return r.json()["order"]


def day(order, offset):
    return (date.fromisoformat(order["startDate"]) + timedelta(days=offset)).isoformat()


def timesheet(client, order, n=1, start=0, days=10, headers=SOURCING_MANAGER, **extra):
    body = {"id": f"ts-{n}", "orderId": order["orderId"], "periodStart": day(order, start), "periodEnd": day(order, start + days - 1),
            "days": days, "travelDays": days, **extra}
    return client.post("/api/timesheets", json=body, headers=headers)


def invoice(client, order, n=1, amount=1250, headers=SOURCING_MANAGER, **extra):
    body = {"id": f"inv-{n}", "orderId": order["orderId"], "invoiceNumber": f"RE-{n}", "invoiceDate": day(order, 40), "amount": amount,
            "currency": "EUR", **extra}
    return client.post("/api/invoices", json=body, headers=headers)


def decide(client, tid, what="approve", headers=CONTRACT_MANAGER, **json):
    return client.post(f"/api/timesheets/{tid}/{what}", json=json, headers=headers)


def events(client, kind):
    return client.get(f"/api/events?event_type={kind}", headers=SOURCING_MANAGER).json()


# ---------- timesheet intake ----------

def test_timesheet_is_stored_for_the_order_with_the_amount_of_the_days(client, sent):
    order = ordered(client, sent)
    r = timesheet(client, order, days=10, travelDays=4, note="March")
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["status"] == "SUBMITTED" and t["days"] == 10 and t["travelDays"] == 4 and t["amount"] == 850 and t["currency"] == "EUR"
    assert t["externalTimesheetId"] == "ts-1" and t["orderId"] == order["orderId"] and t["expertId"] == "exp-1" and t["supplierId"] == order["supplierId"]
    b = client.get(f"/api/orders/{order['orderId']}/billing", headers=CONTRACT_MANAGER).json()
    assert [x["externalTimesheetId"] for x in b["timesheets"]] == ["ts-1"] and b["budget"]["pendingDays"] == 10 and b["budget"]["approvedDays"] == 0


def test_timesheet_can_be_sent_with_the_request_id_and_the_same_id_again_is_safe(client, sent):
    order = ordered(client, sent)
    body = {"id": "ts-9", "requestId": sent["rid"], "periodStart": day(order, 0), "periodEnd": day(order, 9), "days": 8}
    first = client.post("/api/timesheets", json=body, headers=SOURCING_MANAGER)
    assert first.status_code == 201 and first.json()["orderId"] == order["orderId"]
    again = client.post("/api/timesheets", json=body, headers=SOURCING_MANAGER)
    assert again.status_code == 200 and again.json()["timesheetId"] == first.json()["timesheetId"]
    assert len(client.get("/api/timesheets", headers=CONTRACT_MANAGER).json()) == 1
    default_travel = first.json()["travelDays"]
    assert default_travel in (0, 8)  # all days if the request is onsite, else none


def test_timesheet_errors(client, sent):
    order = ordered(client, sent)
    err = lambda r, code, status=422: (r.status_code == status and r.json()["detail"]["code"] == code, r.text)
    assert err(timesheet(client, order, n=2, start=-5), "PERIOD_OUTSIDE_ORDER")[0]
    assert timesheet(client, order, n=3, days=400).status_code == 422
    assert client.post("/api/timesheets", json={"id": "ts-4", "orderId": order["orderId"], "periodStart": day(order, 5), "periodEnd": day(order, 2), "days": 1},
                       headers=SOURCING_MANAGER).json()["detail"]["code"] == "INVALID_PERIOD"
    assert err(timesheet(client, order, n=5, days=5, travelDays=6), "TRAVEL_DAYS_TOO_HIGH")[0]
    assert err(timesheet(client, order, n=6, expertId="exp-other"), "EXPERT_MISMATCH")[0]
    assert err(timesheet(client, order, n=7, supplierId="sup-other"), "SUPPLIER_MISMATCH")[0]
    assert err(timesheet(client, order, n=8, status="draft"), "TIMESHEET_NOT_SUBMITTED")[0]
    r = client.post("/api/timesheets", json={"id": "ts-10", "orderId": "unknown", "periodStart": day(order, 0), "periodEnd": day(order, 1), "days": 1}, headers=SOURCING_MANAGER)
    assert err(r, "ORDER_NOT_FOUND", 404)[0]
    assert client.post("/api/timesheets", json={"id": "ts-11", "periodStart": day(order, 0), "periodEnd": day(order, 1), "days": 1}, headers=SOURCING_MANAGER).status_code == 422
    assert client.get("/api/timesheets", headers=CONTRACT_MANAGER).json() == []


def test_overlapping_periods_are_not_allowed_until_the_first_one_is_rejected(client, sent):
    order = ordered(client, sent)
    first = timesheet(client, order, n=1, start=0, days=10).json()
    r = timesheet(client, order, n=2, start=5, days=10)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PERIOD_OVERLAP"
    assert timesheet(client, order, n=3, start=10, days=5).status_code == 201  # directly after: fine
    decide(client, first["timesheetId"], "reject", comment="Wrong days, please send again")
    assert timesheet(client, order, n=4, start=8, days=5).status_code == 409  # ts-3 holds days 10..14
    assert timesheet(client, order, n=5, start=0, days=10).status_code == 201  # days 0..9 are free again (ts-1 rejected)


# ---------- approve / reject ----------

def test_approve_sets_the_status_and_sends_timesheet_approved_to_group_7_and_5(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order, days=10, travelDays=6).json()
    r = decide(client, t["timesheetId"], comment="Checked with the team lead")
    assert r.status_code == 200 and r.json()["status"] == "APPROVED" and r.json()["decidedBy"] == "Cora" and r.json()["decisionComment"] == "Checked with the team lead"
    ev = events(client, "TimesheetApproved")
    assert len(ev) == 1 and sorted(ev[0]["delivery"]) == ["group5", "group7"]
    e = ev[0]
    assert e["externalTimesheetId"] == "ts-1" and e["orderId"] == order["orderId"] and e["days"] == 10 and e["travelDays"] == 6
    assert e["approvedAmount"] == 850 and e["currency"] == "EUR" and e["supplierId"] == order["supplierId"] and e["expertId"] == "exp-1"
    assert e["periodStart"] == day(order, 0) and e["comment"] == "Checked with the team lead" and e["approvedAt"]
    assert "displayName" not in e and "expertName" not in e
    again = decide(client, t["timesheetId"])
    assert again.status_code == 200 and len(events(client, "TimesheetApproved")) == 1  # nothing is sent twice


def test_reject_needs_a_comment_and_goes_to_group_7(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order).json()
    for comment in (None, "", "short"):
        r = decide(client, t["timesheetId"], "reject", comment=comment)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "COMMENT_REQUIRED", comment
    assert client.get("/api/timesheets?status=SUBMITTED", headers=CONTRACT_MANAGER).json()[0]["status"] == "SUBMITTED"
    assert events(client, "TimesheetRejected") == []
    r = decide(client, t["timesheetId"], "reject", comment="The days do not match the attendance list")
    assert r.status_code == 200 and r.json()["status"] == "REJECTED" and r.json()["decisionComment"].startswith("The days")
    ev = events(client, "TimesheetRejected")
    assert len(ev) == 1 and list(ev[0]["delivery"]) == ["group7"] and ev[0]["comment"].startswith("The days") and ev[0]["externalTimesheetId"] == "ts-1"
    assert decide(client, t["timesheetId"], "reject", comment="Rejected one more time, please").status_code == 200
    assert len(events(client, "TimesheetRejected")) == 1


def test_a_decided_timesheet_cannot_be_decided_the_other_way(client, sent):
    order = ordered(client, sent)
    a = timesheet(client, order, n=1, start=0).json()
    b = timesheet(client, order, n=2, start=20).json()
    decide(client, a["timesheetId"])
    decide(client, b["timesheetId"], "reject", comment="Rejected because of the hours")
    r1 = decide(client, a["timesheetId"], "reject", comment="Changed my mind about this one")
    r2 = decide(client, b["timesheetId"])
    assert r1.status_code == 409 and r1.json()["detail"]["code"] == "ALREADY_DECIDED" and r2.status_code == 409
    assert decide(client, "unknown").status_code == 404


def test_audit_trail_has_timesheet_entries(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order).json()
    decide(client, t["timesheetId"])
    actions = sorted(e["action"] for e in client.get("/api/audit-log?entity=timesheet", headers=SOURCING_MANAGER).json())
    assert actions == ["APPROVE", "CREATE"]


# ---------- invoices ----------

def test_invoice_is_checked_against_approved_days_rate_and_travel(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order, days=10, travelDays=10).json()
    decide(client, t["timesheetId"])
    ok = invoice(client, order, n=1, amount=1250)
    assert ok.status_code == 201, ok.text
    c = ok.json()["check"]
    assert c["status"] == "MATCH" and c["approvedDays"] == 10 and c["expectedDaily"] == 850 and c["expectedTravel"] == 400 and c["expectedTotal"] == 1250 and c["difference"] == 0
    bad = invoice(client, order, n=2, amount=1400, travelAmount=550, days=11).json()["check"]
    assert bad["status"] == "DIFFERENCE" and bad["difference"] == 150
    assert set(bad["codes"]) == {"AMOUNT_ABOVE_EXPECTED", "TRAVEL_ABOVE_ALLOWED", "DAYS_MISMATCH"} and len(bad["messages"]) == 3


def test_invoice_check_follows_later_approvals(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order, days=10, travelDays=10).json()
    inv = invoice(client, order, amount=1250).json()
    assert inv["check"]["status"] == "DIFFERENCE" and "NO_APPROVED_TIMESHEETS" in inv["check"]["codes"]
    decide(client, t["timesheetId"])
    shown = client.get(f"/api/invoices?orderId={order['orderId']}", headers=CONTRACT_MANAGER).json()[0]
    assert shown["check"]["status"] == "MATCH"


def test_invoice_period_counts_only_timesheets_inside_it(client, sent):
    order = ordered(client, sent)
    for n, start in ((1, 0), (2, 20)):
        decide(client, timesheet(client, order, n=n, start=start, days=5, travelDays=0).json()["timesheetId"])
    body = invoice(client, order, amount=425, periodStart=day(order, 0), periodEnd=day(order, 9)).json()
    assert body["check"]["approvedDays"] == 5 and body["check"]["status"] == "MATCH"
    whole = invoice(client, order, n=2, amount=850).json()
    assert whole["check"]["approvedDays"] == 10 and whole["check"]["status"] == "MATCH"


def test_invoice_in_group7_money_style_and_errors(client, sent):
    order = ordered(client, sent)
    r = invoice(client, order, amount={"amount": 500, "currency": "EUR"}, travelAmount={"amount": 100, "currency": "EUR"})
    assert r.status_code == 201 and r.json()["amount"] == 500 and r.json()["travelAmount"] == 100
    assert invoice(client, order, n=2, amount=100, travelAmount=200).status_code == 422
    assert invoice(client, order, n=3, amount=100, periodStart=day(order, 0)).status_code == 422
    assert invoice(client, order, n=4, amount=0).status_code == 422
    assert invoice(client, order, n=5, supplierId="sup-other").json()["detail"]["code"] == "SUPPLIER_MISMATCH"
    usd = invoice(client, order, n=6, amount=100, currency="usd").json()
    assert usd["currency"] == "USD" and "CURRENCY_MISMATCH" in usd["check"]["codes"]


def test_same_invoice_again_is_safe_and_sends_one_event(client, sent):
    order = ordered(client, sent)
    first = invoice(client, order, amount=1000)
    again = invoice(client, order, amount=1000)
    assert first.status_code == 201 and again.status_code == 200 and again.json()["invoiceId"] == first.json()["invoiceId"]
    assert len(events(client, "InvoiceChecked")) == 1


def test_invoice_checked_event_goes_to_group_5_with_the_difference(client, sent):
    order = ordered(client, sent)
    invoice(client, order, amount=900)
    ev = events(client, "InvoiceChecked")
    assert len(ev) == 1 and list(ev[0]["delivery"]) == ["group5"]
    e = ev[0]
    assert e["status"] == "DIFFERENCE" and e["invoicedAmount"] == 900 and e["expectedAmount"] == 0 and e["difference"] == 900
    assert "NO_APPROVED_TIMESHEETS" in e["reasonCodes"] and e["orderId"] == order["orderId"] and e["currency"] == "EUR"
    assert e["supplierId"] == order["supplierId"] and e["roleId"] == order["roleId"] and "displayName" not in e


# ---------- budget use and warning ----------

def test_budget_use_is_shown_per_order_and_warns_from_80_percent(client, sent):
    order = ordered(client, sent)
    volume = order["volumePersonDays"]  # budget = 85 x volume
    oid = order["orderId"]
    budget = lambda: client.get(f"/api/orders/{oid}/billing", headers=CONTRACT_MANAGER).json()["budget"]
    first = int(volume * 0.5)
    decide(client, timesheet(client, order, n=1, start=0, days=first, travelDays=0).json()["timesheetId"])
    b = budget()
    assert b["budget"] == order["budget"] and b["approvedDays"] == first and b["approvedAmount"] == first * RATE
    assert b["usePercent"] == round(first / volume * 100, 1) and b["warning"] is None and b["warningText"] is None
    assert events(client, "OrderBudgetWarning") == []

    second = int(volume * 0.31)  # 81 % together
    decide(client, timesheet(client, order, n=2, start=first, days=second, travelDays=0).json()["timesheetId"])
    b = budget()
    assert b["usePercent"] >= 80 and b["warning"] == "WARNING_80" and "Warning from 80" in b["warningText"]
    warn = events(client, "OrderBudgetWarning")
    assert len(warn) == 1 and warn[0]["level"] == "WARNING_80" and list(warn[0]["delivery"]) == ["group5"] and warn[0]["usePercent"] >= 80

    third = 3  # still inside the warning level: no second event
    decide(client, timesheet(client, order, n=3, start=first + second, days=third, travelDays=0).json()["timesheetId"])
    assert len(events(client, "OrderBudgetWarning")) == 1

    over = int(volume * 0.3)
    decide(client, timesheet(client, order, n=4, start=first + second + third, days=over, travelDays=0).json()["timesheetId"])
    b = budget()
    assert b["warning"] == "EXCEEDED" and b["usePercent"] > 100 and b["remaining"] < 0
    assert [e["level"] for e in events(client, "OrderBudgetWarning")] == ["WARNING_80", "EXCEEDED"]


def test_invoices_count_for_the_warning_too(client, sent):
    order = ordered(client, sent)
    invoice(client, order, amount=round(order["budget"] * 0.85, 2))
    b = client.get(f"/api/orders/{order['orderId']}/billing", headers=CONTRACT_MANAGER).json()["budget"]
    assert b["invoicedPercent"] == 85.0 and b["warning"] == "WARNING_80" and b["usePercent"] == 0


def test_dashboard_overview_counts(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order).json()
    invoice(client, order, amount=5000)
    o = client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()
    assert o["timesheetsPending"] == 1 and o["invoiceDifferences"] == 1 and o["budgetWarnings"] == 0
    decide(client, t["timesheetId"])
    assert client.get("/api/orders/overview", headers=CONTRACT_MANAGER).json()["timesheetsPending"] == 0


# ---------- roles and keys ----------

def test_only_the_contract_manager_approves_or_rejects(client, sent):
    order = ordered(client, sent)
    t = timesheet(client, order).json()
    for headers in (SOURCING_MANAGER, HIRING_MANAGER, VIEWER):
        assert decide(client, t["timesheetId"], headers=headers).status_code == 403
        assert decide(client, t["timesheetId"], "reject", headers=headers, comment="A long enough comment").status_code == 403
    assert client.get("/api/timesheets?status=SUBMITTED", headers=CONTRACT_MANAGER).json()[0]["status"] == "SUBMITTED"
    assert events(client, "TimesheetApproved") == []


def test_intake_only_for_the_sourcing_manager_and_the_group_7_key(client, sent):
    order = ordered(client, sent)
    for headers in (HIRING_MANAGER, CONTRACT_MANAGER, VIEWER):
        assert timesheet(client, order, headers=headers).status_code == 403
        assert invoice(client, order, headers=headers).status_code == 403
    assert client.get("/api/timesheets", headers=CONTRACT_MANAGER).json() == []


def test_api_keys_group_7_sends_everybody_else_cannot_decide(client, sent, monkeypatch):
    order = ordered(client, sent)
    t = timesheet(client, order).json()
    _login_mode(monkeypatch, KEYS + ";group7:key-seven:OFFER_INTAKE")
    seven = {"X-API-Key": "key-seven"}
    assert timesheet(client, order, n=2, start=20, headers=seven).status_code == 201
    assert invoice(client, order, n=2, headers=seven).status_code == 201
    for key in ("key-seven", "key-one", "key-two", "key-five"):
        h = {"X-API-Key": key}
        assert decide(client, t["timesheetId"], headers=h).status_code == 403, key
        assert decide(client, t["timesheetId"], "reject", headers=h, comment="A long enough comment").status_code == 403, key
    for key in ("key-one", "key-two", "key-five"):
        assert timesheet(client, order, n=9, start=40, headers={"X-API-Key": key}).status_code == 403, key
    # Group 7 sends but reads nothing back; the read-only key reads the billing view without the expert name
    assert client.get("/api/timesheets", headers=seven).status_code == 403 and client.get("/api/invoices", headers=seven).status_code == 403
    five = client.get(f"/api/orders/{order['orderId']}/billing", headers={"X-API-Key": "key-five"})
    assert five.status_code == 200 and five.json()["order"]["expert"]["displayName"] is None and len(five.json()["timesheets"]) == 2
    assert client.get(f"/api/orders/{order['orderId']}/billing", headers={"X-API-Key": "key-two"}).status_code == 403  # EVENT_READER
