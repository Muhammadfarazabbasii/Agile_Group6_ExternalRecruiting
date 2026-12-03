"""US-06: create an external expert request (Hiring Manager screen and intake for Groups 1 and 3)."""
from datetime import date, timedelta

import pytest

from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_versions import contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)

CONTRACT_MANAGER = {"X-User-Role": "CONTRACT_MANAGER", "X-User-Name": "Carla"}


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def body(roles, **changes):
    data = {
        "source": "MANUAL",
        "roleId": roles["Backend"],
        "seniorityLevel": "SENIOR",
        "startDate": day(60),
        "endDate": day(240),
        "volumePersonDays": 120,
        "responseDeadline": day(30),
    }
    data.update(changes)
    return data


def create(client, data, headers=HIRING_MANAGER):
    return client.post("/api/requests", json=data, headers=headers)


# ---------- creating a request ----------

def test_request_is_saved_with_status_draft(client, roles):
    r = create(client, body(roles, team="Payments", hiringManager="Ben", requiredSkills=["Java", "Kafka"]))
    assert r.status_code == 201
    data = r.json()
    assert data["status"] == "DRAFT"
    assert data["source"] == "MANUAL"
    assert data["roleId"] == roles["Backend"]
    assert data["roleName"] == "Backend" and data["categoryName"] == "Development"
    assert data["seniorityLevel"] == "SENIOR"
    assert data["startDate"] == day(60) and data["endDate"] == day(240) and data["responseDeadline"] == day(30)
    assert data["volumePersonDays"] == 120
    assert data["team"] == "Payments" and data["requiredSkills"] == ["Java", "Kafka"]
    assert data["onsite"] is False and data["contractId"] is None and data["rejectionReason"] is None
    assert data["createdBy"] == "Ben"
    assert data["requestId"] and data["createdAt"]


def test_request_can_be_read_again_by_id_and_in_the_list(client, roles):
    created = create(client, body(roles)).json()
    one = client.get(f"/api/requests/{created['requestId']}", headers=HIRING_MANAGER)
    assert one.status_code == 200 and one.json() == created
    listed = client.get("/api/requests", headers=HIRING_MANAGER).json()
    assert [x["requestId"] for x in listed] == [created["requestId"]]


def test_optional_fields_have_defaults(client, roles):
    data = create(client, body(roles)).json()
    assert data["fte"] is None and data["team"] is None and data["departmentId"] is None
    assert data["requiredSkills"] == [] and data["onsite"] is False


def test_optional_fields_are_saved(client, roles):
    data = create(client, body(roles, fte=0.5, departmentId="dep-it-04", onsite=True)).json()
    assert data["fte"] == 0.5 and data["departmentId"] == "dep-it-04" and data["onsite"] is True


def test_snake_case_names_are_accepted_too(client, roles):
    r = create(client, {
        "role_id": roles["Backend"], "seniority_level": "JUNIOR", "start_date": day(60), "end_date": day(120),
        "volume_person_days": 40, "response_deadline": day(20),
    })
    assert r.status_code == 201
    assert r.json()["seniorityLevel"] == "JUNIOR"  # the answer is always camelCase


def test_skills_are_trimmed_and_duplicates_removed(client, roles):
    data = create(client, body(roles, requiredSkills=[" Java ", "java", "", "Kafka"])).json()
    assert data["requiredSkills"] == ["Java", "Kafka"]


def test_unknown_get_gives_404(client):
    assert client.get("/api/requests/does-not-exist", headers=HIRING_MANAGER).status_code == 404


# ---------- mandatory fields and rules ----------

@pytest.mark.parametrize("field", ["roleId", "seniorityLevel", "startDate", "endDate", "volumePersonDays", "responseDeadline"])
def test_mandatory_fields(client, roles, field):
    data = body(roles)
    del data[field]
    r = create(client, data)
    assert r.status_code == 422
    assert client.get("/api/requests", headers=HIRING_MANAGER).json() == []


@pytest.mark.parametrize("field,value", [("roleId", ""), ("roleId", "   "), ("seniorityLevel", None), ("startDate", None), ("volumePersonDays", None)])
def test_empty_values_are_refused(client, roles, field, value):
    assert create(client, body(roles, **{field: value})).status_code == 422


def test_end_date_must_be_after_start_date(client, roles):
    assert create(client, body(roles, startDate=day(60), endDate=day(60))).status_code == 422  # same day
    assert create(client, body(roles, startDate=day(60), endDate=day(59))).status_code == 422  # before
    assert create(client, body(roles, startDate=day(60), endDate=day(61))).status_code == 201  # one day later is fine


def test_deadline_must_be_before_start_date(client, roles):
    assert create(client, body(roles, startDate=day(60), responseDeadline=day(60))).status_code == 422  # same day
    assert create(client, body(roles, startDate=day(60), responseDeadline=day(90))).status_code == 422  # after
    assert create(client, body(roles, startDate=day(60), responseDeadline=day(59))).status_code == 201  # day before is fine


def test_rule_errors_say_what_is_wrong(client, roles):
    detail = create(client, body(roles, endDate=day(10))).json()["detail"]
    assert "endDate must be after startDate" in str(detail)
    detail = create(client, body(roles, responseDeadline=day(70))).json()["detail"]
    assert "responseDeadline must be before startDate" in str(detail)


@pytest.mark.parametrize("volume", [0, -1, -0.5, 100001, "abc"])
def test_volume_must_be_above_zero(client, roles, volume):
    assert create(client, body(roles, volumePersonDays=volume)).status_code == 422


@pytest.mark.parametrize("level", ["MANAGER", "senior", "", "Expert "])
def test_level_must_be_one_of_the_catalogue(client, roles, level):
    assert create(client, body(roles, seniorityLevel=level)).status_code == 422


@pytest.mark.parametrize("fte", [0, -1, 1.5])
def test_fte_must_be_between_zero_and_one(client, roles, fte):
    assert create(client, body(roles, fte=fte)).status_code == 422


def test_invalid_dates_and_source_are_refused(client, roles):
    assert create(client, body(roles, startDate="31.12.2027")).status_code == 422
    assert create(client, body(roles, source="GROUP9")).status_code == 422


def test_unknown_role_gives_404(client, roles):
    r = create(client, body(roles, roleId="role-does-not-exist"))
    assert r.status_code == 404
    assert client.get("/api/requests", headers=HIRING_MANAGER).json() == []


def test_deactivated_role_gives_404(client, roles):
    client.post(f"/api/roles/{roles['Backend']}/deactivate", headers=SOURCING_MANAGER)
    assert create(client, body(roles)).status_code == 404


def test_role_of_a_deactivated_category_gives_404(client, roles):
    category = client.get("/api/roles", headers=SOURCING_MANAGER).json()[0]["category_id"]
    client.post(f"/api/role-categories/{category}/deactivate", headers=SOURCING_MANAGER)
    assert create(client, body(roles)).status_code == 404


def test_long_text_is_refused(client, roles):
    assert create(client, body(roles, team="x" * 101)).status_code == 422
    assert create(client, body(roles, hiringManager="x" * 101)).status_code == 422


# ---------- intake for Group 1 and Group 3 ----------

def test_group3_capacity_gap_is_created_with_its_reference(client, roles):
    r = create(client, body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="gap-2027-0042", team="Payments"))
    assert r.status_code == 201
    assert r.json()["source"] == "GROUP3_CAPACITY_GAP" and r.json()["sourceReference"] == "gap-2027-0042"
    assert r.json()["status"] == "DRAFT"


def test_group1_vacancy_is_created_with_its_reference(client, roles):
    r = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="vac-8841", hiringManager="Maria Keller"))
    assert r.status_code == 201 and r.json()["source"] == "GROUP1_VACANCY"


@pytest.mark.parametrize("source", ["GROUP1_VACANCY", "GROUP3_CAPACITY_GAP"])
@pytest.mark.parametrize("reference", [None, "", "   "])
def test_reference_is_mandatory_for_group_sources(client, roles, source, reference):
    data = body(roles, source=source)
    if reference is not None:
        data["sourceReference"] = reference
    r = create(client, data)
    assert r.status_code == 422
    assert "sourceReference" in str(r.json()["detail"])


def test_manual_request_needs_no_reference_and_several_can_exist(client, roles):
    assert create(client, body(roles)).status_code == 201
    assert create(client, body(roles)).status_code == 201
    assert len(client.get("/api/requests", headers=HIRING_MANAGER).json()) == 2


def test_same_source_and_reference_returns_the_existing_request(client, roles):
    data = body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="gap-1")
    first = create(client, data)
    second = create(client, data)
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["requestId"] == first.json()["requestId"]
    assert len(client.get("/api/requests", headers=HIRING_MANAGER).json()) == 1


def test_repeated_call_with_other_values_does_not_change_the_first_request(client, roles):
    first = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="vac-1", volumePersonDays=100)).json()
    again = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="vac-1", volumePersonDays=999))
    assert again.status_code == 200
    assert again.json()["volumePersonDays"] == 100 and again.json()["requestId"] == first["requestId"]


def test_same_reference_from_two_different_sources_are_two_requests(client, roles):
    a = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="123"))
    b = create(client, body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="123"))
    assert a.status_code == 201 and b.status_code == 201
    assert a.json()["requestId"] != b.json()["requestId"]


def test_repeated_call_is_answered_even_if_the_role_was_deactivated_since(client, roles):
    data = body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="gap-9")
    create(client, data)
    client.post(f"/api/roles/{roles['Backend']}/deactivate", headers=SOURCING_MANAGER)
    assert create(client, data).status_code == 200  # the retry of an earlier success is not an error


# ---------- list filters ----------

def test_list_is_newest_first_and_can_be_filtered(client, roles):
    a = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="v-1")).json()
    b = create(client, body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="g-1")).json()
    c = create(client, body(roles)).json()
    everything = [x["requestId"] for x in client.get("/api/requests", headers=HIRING_MANAGER).json()]
    assert set(everything) == {a["requestId"], b["requestId"], c["requestId"]}
    only_g3 = client.get("/api/requests?source=GROUP3_CAPACITY_GAP", headers=HIRING_MANAGER).json()
    assert [x["requestId"] for x in only_g3] == [b["requestId"]]
    assert len(client.get("/api/requests?status=DRAFT", headers=HIRING_MANAGER).json()) == 3
    assert client.get("/api/requests?status=SENT", headers=HIRING_MANAGER).json() == []
    assert client.get("/api/requests?status=NONSENSE", headers=HIRING_MANAGER).status_code == 422
    assert client.get("/api/requests?source=NONSENSE", headers=HIRING_MANAGER).status_code == 422


# ---------- permissions ----------

def test_only_a_hiring_manager_can_create_requests(client, roles):
    assert create(client, body(roles), headers=SOURCING_MANAGER).status_code == 403
    assert create(client, body(roles), headers=CONTRACT_MANAGER).status_code == 403
    assert create(client, body(roles), headers={"X-User-Role": "NOBODY", "X-User-Name": "x"}).status_code == 401
    assert client.get("/api/requests", headers=HIRING_MANAGER).json() == []


def test_everyone_can_read_requests(client, roles):
    created = create(client, body(roles)).json()
    for headers in (HIRING_MANAGER, SOURCING_MANAGER, CONTRACT_MANAGER):
        assert client.get("/api/requests", headers=headers).status_code == 200
        assert client.get(f"/api/requests/{created['requestId']}", headers=headers).status_code == 200


# ---------- audit trail ----------

def test_creating_a_request_is_in_the_audit_trail(client, roles):
    created = create(client, body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="gap-5")).json()
    entries = client.get("/api/audit-log?entity=request", headers=SOURCING_MANAGER).json()
    assert len(entries) == 1
    entry = entries[0]
    assert entry["entity_id"] == created["requestId"] and entry["action"] == "CREATE" and entry["actor"] == "Ben"
    assert "GROUP3_CAPACITY_GAP (gap-5)" in entry["detail"] and "Development / Backend / SENIOR" in entry["detail"]
    assert "status DRAFT" in entry["detail"]


def test_a_repeated_intake_call_writes_no_second_audit_entry(client, roles):
    data = body(roles, source="GROUP1_VACANCY", sourceReference="vac-2")
    create(client, data)
    create(client, data)
    assert len(client.get("/api/audit-log?entity=request", headers=SOURCING_MANAGER).json()) == 1


# ---------- maximum daily rate shown in the form ----------

def supplier_with_active_rates(client, roles, name, reference, rates):
    """A supplier with an ACTIVE contract (valid today) and an ACTIVE version with these rates."""
    s = client.post("/api/suppliers", json={"name": name}, headers=SOURCING_MANAGER).json()
    c = client.post(
        "/api/framework-contracts",
        json={"supplier_id": s["id"], "reference": reference, "valid_from": day(-30), "valid_to": day(300)},
        headers=SOURCING_MANAGER,
    ).json()
    client.post(f"/api/framework-contracts/{c['id']}/activate", headers=SOURCING_MANAGER)
    v = new_version(client, c["id"]).json()
    put_rates(client, v["id"], rates)
    move(client, v["id"], "ACTIVE")
    return s, c, v


def overview(client, role_id, seniority="SENIOR", headers=HIRING_MANAGER):
    return client.get(f"/api/rate-overview?role_id={role_id}&seniority={seniority}", headers=headers)


def test_overview_without_suppliers_is_empty(client, roles):
    data = overview(client, roles["Backend"]).json()
    assert data["rates"] == [] and data["not_allowed"] == []
    assert data["lowest"] is None and data["highest"] is None and data["currency"] == "EUR"


def test_overview_shows_the_rate_of_the_active_version(client, contract, roles):
    supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    data = overview(client, roles["Backend"]).json()
    assert [r["max_daily_rate"] for r in data["rates"]] == [900]
    assert data["rates"][0]["supplier_name"] == "Alpha" and data["rates"][0]["contract_reference"] == "fc-a"
    assert data["rates"][0]["version_number"] == 1 and data["rates"][0]["currency"] == "EUR"
    assert data["lowest"] == 900 and data["highest"] == 900


def test_overview_gives_lowest_and_highest_over_all_suppliers(client, contract, roles):
    supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    supplier_with_active_rates(client, roles, "Beta", "fc-b", [rate(roles["Backend"], "SENIOR", 750)])
    supplier_with_active_rates(client, roles, "Gamma", "fc-c", [rate(roles["Backend"], "SENIOR", 820.5)])
    data = overview(client, roles["Backend"]).json()
    assert data["lowest"] == 750 and data["highest"] == 900
    assert [r["supplier_name"] for r in data["rates"]] == ["Beta", "Gamma", "Alpha"]  # cheapest first


def test_overview_depends_on_role_and_level(client, contract, roles):
    supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    assert overview(client, roles["Backend"], "JUNIOR").json()["rates"] == []
    assert overview(client, roles["Frontend"], "SENIOR").json()["rates"] == []
    assert len(overview(client, roles["Backend"], "SENIOR").json()["rates"]) == 1


def test_supplier_without_a_rate_for_this_role_is_listed_as_not_allowed(client, contract, roles):
    supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    supplier_with_active_rates(client, roles, "Beta", "fc-b", [rate(roles["Frontend"], "SENIOR", 700)])
    data = overview(client, roles["Backend"]).json()
    assert [r["supplier_name"] for r in data["rates"]] == ["Alpha"]
    assert [r["supplier_name"] for r in data["not_allowed"]] == ["Beta"]
    assert "No maximum daily rate" in data["not_allowed"][0]["reason"]


def test_only_the_active_version_counts_not_draft_or_superseded(client, contract, roles):
    s, c, v1 = supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    v2 = new_version(client, c["id"]).json()
    put_rates(client, v2["id"], [rate(roles["Backend"], "SENIOR", 100)])  # draft: must not show
    assert overview(client, roles["Backend"]).json()["highest"] == 900
    move(client, v2["id"], "ACTIVE")  # now v2 is in force and v1 is superseded
    data = overview(client, roles["Backend"]).json()
    assert data["highest"] == 100 and data["rates"][0]["version_number"] == 2


def test_supplier_without_an_active_version_is_not_allowed(client, contract, roles):
    s = client.post("/api/suppliers", json={"name": "Delta"}, headers=SOURCING_MANAGER).json()
    c = client.post(
        "/api/framework-contracts",
        json={"supplier_id": s["id"], "reference": "fc-d", "valid_from": day(-30), "valid_to": day(300)},
        headers=SOURCING_MANAGER,
    ).json()
    client.post(f"/api/framework-contracts/{c['id']}/activate", headers=SOURCING_MANAGER)
    new_version(client, c["id"])  # only a draft version
    data = overview(client, roles["Backend"]).json()
    assert data["rates"] == [] and data["not_allowed"][0]["reason"].startswith("No active contract version")


def test_suppliers_that_cannot_receive_requests_are_left_out(client, contract, roles):
    s, c, v = supplier_with_active_rates(client, roles, "Alpha", "fc-a", [rate(roles["Backend"], "SENIOR", 900)])
    client.post(f"/api/suppliers/{s['id']}/deactivate", headers=SOURCING_MANAGER)
    data = overview(client, roles["Backend"]).json()
    assert data["rates"] == [] and data["not_allowed"] == []
    client.post(f"/api/suppliers/{s['id']}/activate", headers=SOURCING_MANAGER)
    assert len(overview(client, roles["Backend"]).json()["rates"]) == 1
    client.post(f"/api/framework-contracts/{c['id']}/terminate", headers=SOURCING_MANAGER)
    assert overview(client, roles["Backend"]).json()["rates"] == []


def test_overview_for_unknown_role_is_404_and_bad_level_is_422(client, roles):
    assert overview(client, "nope").status_code == 404
    assert overview(client, roles["Backend"], "BOSS").status_code == 422


def test_everyone_can_read_the_overview(client, roles):
    for headers in (HIRING_MANAGER, SOURCING_MANAGER, CONTRACT_MANAGER):
        assert overview(client, roles["Backend"], headers=headers).status_code == 200


def test_two_calls_at_the_same_time_create_only_one_request(client, roles, monkeypatch):
    """The unique constraint is the safety net: if the check misses the first request, the database refuses
    the second one and the caller still gets the first request (status 200)."""
    import app.routers.requests as module

    data = body(roles, source="GROUP3_CAPACITY_GAP", sourceReference="gap-race")
    first = create(client, data)
    real = module.find_by_source
    calls = {"n": 0}

    def blind_once(db, source, reference):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(db, source, reference)

    monkeypatch.setattr(module, "find_by_source", blind_once)
    second = create(client, data)
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["requestId"] == first.json()["requestId"]
    assert len(client.get("/api/requests", headers=HIRING_MANAGER).json()) == 1
