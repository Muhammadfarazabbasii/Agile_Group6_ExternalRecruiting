"""The Group 7 stand-in answers in the shape that group7_client.py and the take-over expect."""
from datetime import date

from fastapi.testclient import TestClient

from app.group7_client import build_overview
from app.group7_suppliers import app as suppliers_app, state


def test_suppliers_api_serves_suppliers_and_contracts_in_group7_shape():
    c = TestClient(suppliers_app)
    suppliers = c.get("/api/v1/suppliers").json()
    contracts = c.get("/api/v1/framework-contracts").json()
    assert {"id", "name", "status"} <= set(suppliers[0])
    assert {"id", "title", "startDate", "endDate", "status", "participations"} <= set(contracts[0])
    assert c.get("/api/v1/framework-contracts/fc-2027").json()["id"] == "fc-2027"
    assert c.get("/api/v1/framework-contracts/nope").status_code == 404


def test_suppliers_api_data_maps_to_our_statuses():
    c = TestClient(suppliers_app)
    overview = build_overview(c.get("/api/v1/suppliers").json(), c.get("/api/v1/framework-contracts").json(), date(2026, 12, 6))
    by_id = {o["supplier_id"]: o for o in overview}
    assert by_id["sup-01"]["contracts"][0]["mapped_status"] == "ACTIVE"
    assert by_id["sup-03"]["contracts"][0]["mapped_status"] == "DRAFT"
    assert by_id["sup-04"]["contracts"][0]["mapped_status"] == "TERMINATED"
    assert all(ct["problem"] is None for o in overview for ct in o["contracts"])


def test_suppliers_api_keeps_sourcing_requests_and_can_be_reset():
    c = TestClient(suppliers_app)
    assert c.post("/api/v1/sourcing-requests", json={"id": "req-1"}).status_code == 202
    assert c.get("/api/v1/sourcing-requests").json() == [{"id": "req-1"}]
    c.post("/reset")
    assert c.get("/api/v1/sourcing-requests").json() == []
    assert c.put("/data", json={"suppliers": []}).status_code == 422


def test_default_address_points_to_the_stand_in_when_enabled(monkeypatch):
    from app.group7_client import DEFAULT_BASE_URL, Group7Client

    monkeypatch.delenv("GROUP7_BASE_URL", raising=False)
    monkeypatch.delenv("ENABLE_GROUP7_SUPPLIERS", raising=False)
    assert Group7Client().base_url == DEFAULT_BASE_URL
    monkeypatch.setenv("ENABLE_GROUP7_SUPPLIERS", "true")
    monkeypatch.setenv("PORT", "8000")
    assert Group7Client().base_url == "http://127.0.0.1:8000/group7-suppliers/api/v1"
    monkeypatch.setenv("GROUP7_BASE_URL", "https://real.example/api/v1")
    assert Group7Client().base_url == "https://real.example/api/v1"
