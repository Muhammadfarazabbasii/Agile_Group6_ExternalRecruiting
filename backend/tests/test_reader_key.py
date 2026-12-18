"""Read-only API key for another group (Group 5): `API_KEYS=group5:key:READER` reads everything incl. the audit trail, changes nothing."""
from tests.test_auth_login import login_mode  # noqa: F401 (fixture)
from tests.test_requests import body
from tests.test_versions import contract, roles  # noqa: F401 (fixtures)

KEY = {"X-API-Key": "key-five"}


def test_reader_key_reads_catalogue_suppliers_contracts_versions_rates_audit_and_events(client, roles, contract, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group1:key-one;group5:key-five:READER")
    for path in ("/api/catalogue", "/api/seniority-levels", "/api/suppliers", "/api/framework-contracts",
                 f"/api/framework-contracts/{contract['id']}/versions", "/api/audit-log", "/api/audit-log?after_id=0&limit=5",
                 "/api/events", "/api/requests"):
        assert client.get(path, headers=KEY).status_code == 200, path


def test_reader_key_changes_nothing(client, roles, contract, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group5:key-five:READER")
    assert client.post("/api/requests", json=body(roles), headers=KEY).status_code == 403
    assert client.post("/api/role-categories", json={"name": "X"}, headers=KEY).status_code == 403
    assert client.post("/api/suppliers", json={"name": "Y"}, headers=KEY).status_code == 403
    assert client.put(f"/api/contract-versions/none/rates", json={"rates": []}, headers=KEY).status_code in (403, 404)


def test_other_group_keys_cannot_read_the_audit_trail(client, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group1:key-one;group5:key-five:READER")
    assert client.get("/api/audit-log", headers={"X-API-Key": "key-one"}).status_code == 403
    assert client.get("/api/audit-log", headers=KEY).status_code == 200


def test_unknown_key_role_gives_no_access_and_wrong_key_is_401(client, login_mode, monkeypatch):  # noqa: F811
    monkeypatch.setenv("API_KEYS", "group9:key-nine:SOURCING_MANAGER;group5:key-five:READER")
    assert client.get("/api/catalogue", headers={"X-API-Key": "key-nine"}).status_code == 401
    assert client.get("/api/catalogue", headers={"X-API-Key": "nope"}).status_code == 401

