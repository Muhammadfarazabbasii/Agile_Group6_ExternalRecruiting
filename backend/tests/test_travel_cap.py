"""US-05: one travel surcharge cap per contract version (amount in EUR, applies to all roles and levels)."""
import pytest

from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_versions import audit, contract, move, new_version, put_rates, rate, roles  # noqa: F401 (fixtures)


def put_cap(client, version_id, cap, headers=SOURCING_MANAGER):
    return client.put(f"/api/contract-versions/{version_id}/travel-cap", json={"travel_surcharge_cap": cap}, headers=headers)


def read(client, version_id):
    return client.get(f"/api/contract-versions/{version_id}").json()


@pytest.fixture()
def version(client, contract):
    return new_version(client, contract["id"]).json()


# ---------- exactly one cap per version ----------

def test_a_new_version_has_no_cap(version):
    assert version["travel_surcharge_cap"] is None


def test_cap_can_be_set_and_is_returned_with_the_version(client, version):
    r = put_cap(client, version["id"], 250.5)
    assert r.status_code == 200
    assert r.json()["travel_surcharge_cap"] == 250.5
    assert read(client, version["id"])["travel_surcharge_cap"] == 250.5


def test_setting_the_cap_again_replaces_it_there_is_only_one(client, version):
    put_cap(client, version["id"], 100)
    put_cap(client, version["id"], 150)
    assert read(client, version["id"])["travel_surcharge_cap"] == 150


def test_cap_can_be_removed_with_null_and_zero_is_a_real_cap(client, version):
    put_cap(client, version["id"], 0)
    assert read(client, version["id"])["travel_surcharge_cap"] == 0
    put_cap(client, version["id"], None)
    assert read(client, version["id"])["travel_surcharge_cap"] is None


def test_each_version_has_its_own_cap(client, contract):
    v1 = new_version(client, contract["id"]).json()
    v2 = new_version(client, contract["id"]).json()
    put_cap(client, v1["id"], 100)
    put_cap(client, v2["id"], 300)
    assert read(client, v1["id"])["travel_surcharge_cap"] == 100
    assert read(client, v2["id"])["travel_surcharge_cap"] == 300


# ---------- applies to all roles and levels ----------

def test_cap_belongs_to_the_version_not_to_a_role_and_rates_are_untouched(client, version, roles):
    rates = [rate(roles["Backend"], "SENIOR", 900), rate(roles["Frontend"], "JUNIOR", 600)]
    put_rates(client, version["id"], rates)
    put_cap(client, version["id"], 200)
    saved = read(client, version["id"])
    assert saved["travel_surcharge_cap"] == 200
    assert sorted(r["max_daily_rate"] for r in saved["rates"]) == [600, 900]
    assert "travel_surcharge_cap" not in saved["rates"][0]  # no cap per role or level


def test_saving_rates_without_the_cap_field_keeps_the_cap(client, version, roles):
    put_cap(client, version["id"], 200)
    r = client.put(
        f"/api/contract-versions/{version['id']}/rates",
        json={"rates": [rate(roles["Backend"], "SENIOR", 900)]},
        headers=SOURCING_MANAGER,
    )
    assert r.status_code == 200
    assert r.json()["travel_surcharge_cap"] == 200


def test_saving_rates_with_null_cap_still_removes_it(client, version, roles):
    put_cap(client, version["id"], 200)
    put_rates(client, version["id"], [rate(roles["Backend"], "SENIOR", 900)], cap=None)
    assert read(client, version["id"])["travel_surcharge_cap"] is None


def test_next_version_copies_the_cap(client, contract):
    v1 = new_version(client, contract["id"]).json()
    put_cap(client, v1["id"], 175)
    v2 = new_version(client, contract["id"], copy_previous=True).json()
    assert v2["travel_surcharge_cap"] == 175


# ---------- validation ----------

@pytest.mark.parametrize("bad", [-1, -0.01, 100000.01, 1e9, "abc", [], {}, 12.345])
def test_invalid_caps_are_refused(client, version, bad):
    assert put_cap(client, version["id"], bad).status_code == 422
    assert read(client, version["id"])["travel_surcharge_cap"] is None


def test_the_cap_field_is_mandatory_so_an_empty_request_cannot_remove_the_cap(client, version):
    put_cap(client, version["id"], 80)
    r = client.put(f"/api/contract-versions/{version['id']}/travel-cap", json={}, headers=SOURCING_MANAGER)
    assert r.status_code == 422
    assert read(client, version["id"])["travel_surcharge_cap"] == 80


def test_limits_are_accepted(client, version):
    assert put_cap(client, version["id"], 100000).status_code == 200
    assert put_cap(client, version["id"], 0.01).status_code == 200


def test_unknown_version_gives_404(client):
    assert put_cap(client, "does-not-exist", 10).status_code == 404


# ---------- locked versions ----------

def test_cap_can_be_changed_while_draft_and_in_negotiation(client, version):
    assert put_cap(client, version["id"], 100).status_code == 200
    move(client, version["id"], "IN_NEGOTIATION")
    assert put_cap(client, version["id"], 120).status_code == 200


def test_cap_of_an_active_or_superseded_version_cannot_be_changed(client, contract):
    v1 = new_version(client, contract["id"]).json()
    put_cap(client, v1["id"], 100)
    move(client, v1["id"], "ACTIVE")
    assert put_cap(client, v1["id"], 999).status_code == 409
    assert put_cap(client, v1["id"], None).status_code == 409
    v2 = new_version(client, contract["id"]).json()
    move(client, v2["id"], "ACTIVE")  # version 1 is SUPERSEDED now
    assert put_cap(client, v1["id"], 999).status_code == 409
    assert read(client, v1["id"])["travel_surcharge_cap"] == 100  # unchanged and still readable


# ---------- permissions and audit ----------

def test_only_the_sourcing_manager_can_change_the_cap(client, version):
    assert put_cap(client, version["id"], 100, headers=HIRING_MANAGER).status_code == 403
    contract_manager = {"X-User-Role": "CONTRACT_MANAGER", "X-User-Name": "Carla"}
    assert put_cap(client, version["id"], 100, headers=contract_manager).status_code == 403
    assert read(client, version["id"])["travel_surcharge_cap"] is None


def test_everyone_can_read_the_cap(client, version):
    put_cap(client, version["id"], 100)
    r = client.get(f"/api/contract-versions/{version['id']}", headers=HIRING_MANAGER)
    assert r.status_code == 200 and r.json()["travel_surcharge_cap"] == 100


def test_every_cap_change_is_in_the_audit_trail_and_unchanged_values_are_not(client, version):
    put_cap(client, version["id"], 100)
    put_cap(client, version["id"], 100)  # same value, nothing happened
    put_cap(client, version["id"], None)
    details = [e["detail"] for e in audit(client) if "travel cap" in e["detail"]]
    assert len(details) == 2
    assert "version 1: travel cap none -> 100 EUR" in details
    assert "version 1: travel cap 100 EUR -> none" in details
    assert all(e["actor"] == "Abbasi" for e in audit(client))
