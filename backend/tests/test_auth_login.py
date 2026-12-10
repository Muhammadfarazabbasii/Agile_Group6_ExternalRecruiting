"""Login mode (AUTH_MODE=login): Group 6 users edit, everybody else only reads. Dev mode keeps the headers."""
import pytest

from tests.conftest import SOURCING_MANAGER
from tests.test_requests import body, day  # noqa: F401
from tests.test_versions import roles  # noqa: F401 (fixture)

USERS = "abbasi:Secret-1:SOURCING_MANAGER;ben:p:w:d:HIRING_MANAGER;carla:Secret-3:CONTRACT_MANAGER;guest:Look-4:VIEWER;bad:x:NOPE"


@pytest.fixture()
def login_mode(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "login")
    monkeypatch.setenv("APP_USERS", USERS)
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("INTAKE_API_KEY", "intake-key-1")
    monkeypatch.setattr("time.sleep", lambda s: None)


def login(client, name, password):
    return client.post("/api/auth/login", json={"username": name, "password": password})


def bearer(client, name, password):
    r = login(client, name, password)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_dev_mode_has_no_login_and_reports_its_mode(client):
    assert login(client, "abbasi", "x").status_code == 400
    assert client.get("/api/auth/me", headers=SOURCING_MANAGER).json() == {"mode": "dev", "name": "Abbasi", "role": "SOURCING_MANAGER"}


def test_login_with_right_password_returns_token_name_and_role(client, login_mode):
    r = login(client, "abbasi", "Secret-1")
    assert r.status_code == 200
    data = r.json()
    assert data["role"] == "SOURCING_MANAGER" and data["name"] == "abbasi" and data["mode"] == "login" and data["token"]


def test_user_name_is_not_case_sensitive_but_password_is(client, login_mode):
    assert login(client, "ABBASI", "Secret-1").status_code == 200
    assert login(client, "abbasi", "secret-1").status_code == 401


def test_password_may_contain_colons(client, login_mode):
    r = login(client, "ben", "p:w:d")
    assert r.status_code == 200 and r.json()["role"] == "HIRING_MANAGER"


@pytest.mark.parametrize("name,password", [("abbasi", "wrong"), ("nobody", "Secret-1"), ("bad", "x"), ("", ""), ("abbasi", "")])
def test_wrong_login_is_refused(client, login_mode, name, password):
    r = login(client, name, password)
    assert r.status_code == 401 and r.json()["detail"] == "Wrong user name or password"


def test_me_needs_a_login_and_shows_the_user_with_token(client, login_mode):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["detail"] == "Please log in"
    me = client.get("/api/auth/me", headers=bearer(client, "carla", "Secret-3")).json()
    assert me["name"] == "carla" and me["role"] == "CONTRACT_MANAGER"


def test_nothing_can_be_read_without_login_but_health_is_open(client, login_mode):
    for path in ("/api/catalogue", "/api/suppliers", "/api/requests", "/api/role-categories", "/api/audit-log"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/role-categories", json={"name": "X"}).status_code == 401
    assert client.get("/health").status_code == 200


def test_guest_user_can_read_but_not_change(client, login_mode):
    guest = bearer(client, "guest", "Look-4")
    me = client.get("/api/auth/me", headers=guest).json()
    assert me["name"] == "guest" and me["role"] == "VIEWER"
    assert client.get("/api/catalogue", headers=guest).status_code == 200
    assert client.get("/api/requests", headers=guest).status_code == 200
    # suppliers, contracts and rates are not for the other groups
    for path in ("/api/suppliers", "/api/group7/suppliers", "/api/events", "/api/rate-overview?role_id=x&seniority=SENIOR"):
        r = client.get(path, headers=guest)
        assert r.status_code == 403 and r.json()["detail"] == "Not available for guests", path
    assert client.post("/api/role-categories", json={"name": "X"}, headers=guest).status_code == 403
    assert client.post("/api/suppliers", json={"name": "S"}, headers=guest).status_code == 403
    assert client.post("/api/requests", json={}, headers=guest).status_code == 403


def test_headers_of_the_dev_mode_are_ignored_in_login_mode(client, login_mode):
    r = client.post("/api/role-categories", json={"name": "X"}, headers=SOURCING_MANAGER)
    assert r.status_code == 401


def test_sourcing_manager_with_token_can_change(client, login_mode):
    h = bearer(client, "abbasi", "Secret-1")
    r = client.post("/api/role-categories", json={"name": "Legal"}, headers=h)
    assert r.status_code == 201
    audit = client.get("/api/audit-log", headers=h).json()
    assert audit[0]["actor"] == "abbasi"


def test_hiring_manager_cannot_change_catalogue_and_sourcing_manager_cannot_create_requests(client, roles, login_mode):
    ben = bearer(client, "ben", "p:w:d")
    assert client.post("/api/role-categories", json={"name": "Legal"}, headers=ben).status_code == 403
    assert client.post("/api/requests", json=body(roles), headers=bearer(client, "abbasi", "Secret-1")).status_code == 403
    r = client.post("/api/requests", json=body(roles), headers=ben)
    assert r.status_code == 201 and r.json()["createdBy"] == "ben"


def test_tampered_or_garbage_token_is_401(client, login_mode):
    token = bearer(client, "abbasi", "Secret-1")["Authorization"].split(" ", 1)[1]
    payload, sig = token.split(".")
    for bad in (f"{payload}.{sig[:-2]}xx", f"{payload}x.{sig}", "garbage", ""):
        r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad}"})
        assert r.status_code == 401, bad


def test_token_signed_with_another_secret_is_refused(client, login_mode, monkeypatch):
    token = bearer(client, "abbasi", "Secret-1")["Authorization"]
    monkeypatch.setenv("SECRET_KEY", "another-secret")
    assert client.get("/api/auth/me", headers={"Authorization": token}).status_code == 401


def test_expired_token_is_refused(client, login_mode):
    from app.auth import User, make_token

    old = make_token(User("abbasi", "SOURCING_MANAGER"), now=1_000_000)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_intake_key_lets_groups_1_and_3_create_requests_only(client, roles, login_mode):
    key = {"X-API-Key": "intake-key-1"}
    r = client.post("/api/requests", json=body(roles, source="GROUP1_VACANCY", sourceReference="vac-1"), headers=key)
    assert r.status_code == 201 and r.json()["createdBy"] == "intake-api"
    assert client.post("/api/role-categories", json={"name": "X"}, headers=key).status_code == 403
    assert client.post("/api/requests", json=body(roles), headers={"X-API-Key": "wrong"}).status_code == 401


def test_intake_key_does_nothing_when_it_is_not_configured(client, roles, login_mode, monkeypatch):
    monkeypatch.delenv("INTAKE_API_KEY")
    assert client.post("/api/requests", json=body(roles), headers={"X-API-Key": ""}).status_code == 401
    assert client.post("/api/requests", json=body(roles), headers={"X-API-Key": "intake-key-1"}).status_code == 401
