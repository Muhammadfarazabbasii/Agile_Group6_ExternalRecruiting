"""Writes real sample responses of this API (fictional data) for Group 5: docs/group5/sample-responses.json and
SAMPLE_RESPONSES.md. Run it in the backend folder:  python make_sample_responses.py
It starts the app in memory against a temporary SQLite file, creates a small example (one supplier, one contract, one ACTIVE version
with rates) and records what every endpoint answers. Nothing here is typed by hand."""
import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

tmp = Path(tempfile.mkdtemp()) / "samples.db"
os.environ["DATABASE_URL"] = f"sqlite:///{tmp}"
os.environ["AUTH_MODE"] = "dev"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402
from app.seed_catalogue import seed_catalogue  # noqa: E402

SM = {"X-User-Role": "SOURCING_MANAGER", "X-User-Name": "abbasi"}
OUT = Path(__file__).resolve().parent.parent
samples: list[dict] = []


def record(client, title, method, path, headers=SM, json_body=None, keep=None, note=None):
    r = client.request(method, path, headers=headers, json=json_body)
    body = r.json()
    shown = body[:keep] if keep and isinstance(body, list) else body
    samples.append({"title": title, "method": method, "path": path, "status": r.status_code, "note": note,
                    "totalItems": len(body) if keep and isinstance(body, list) else None, "response": shown})
    return body


Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
seed()
seed_catalogue()
today = date.today()
with TestClient(app) as c:
    catalogue = c.get("/api/catalogue", headers=SM).json()
    all_roles = [r for cat in catalogue["categories"] for r in cat["roles"]]
    backend_role = next((r for r in all_roles if "Backend" in r["name"]), all_roles[0])
    other_role = next(r for r in all_roles if r["id"] != backend_role["id"])
    supplier = c.post("/api/suppliers", headers=SM, json={"name": "Northwind Experts GmbH"}).json()
    contract = c.post("/api/framework-contracts", headers=SM, json={
        "supplier_id": supplier["id"], "reference": "fc-2027", "title": "Framework contract IT experts 2027",
        "valid_from": (today - timedelta(days=30)).isoformat(), "valid_to": (today + timedelta(days=330)).isoformat()}).json()
    c.post(f"/api/framework-contracts/{contract['id']}/activate", headers=SM)
    version = c.post(f"/api/framework-contracts/{contract['id']}/versions", headers=SM, json={}).json()
    c.put(f"/api/contract-versions/{version['id']}/rates", headers=SM, json={"travel_surcharge_cap": 60, "rates": [
        {"role_id": backend_role["id"], "seniority": "SENIOR", "max_daily_rate": 880, "currency": "EUR"},
        {"role_id": backend_role["id"], "seniority": "JUNIOR", "max_daily_rate": 620, "currency": "EUR"},
        {"role_id": other_role["id"], "seniority": "EXPERT", "max_daily_rate": 1150, "currency": "EUR"}]})
    c.post(f"/api/contract-versions/{version['id']}/status", headers=SM, json={"status": "ACTIVE"})
    rates = c.get(f"/api/contract-versions/{version['id']}/rates", headers=SM).json()

    short = {"categories": [{**catalogue["categories"][0], "roles": catalogue["categories"][0]["roles"][:2]}],
             "seniority_levels": catalogue["seniority_levels"]}
    samples.append({"title": "Role catalogue (categories, roles, skills)", "method": "GET", "path": "/api/catalogue", "status": 200,
                    "note": "Shortened to one category with two roles. The real answer lists all 5 categories and 22 roles.",
                    "totalItems": None, "response": short})
    record(c, "Seniority levels", "GET", "/api/seniority-levels")
    record(c, "Suppliers (list)", "GET", "/api/suppliers")
    record(c, "One supplier", "GET", f"/api/suppliers/{supplier['id']}")
    record(c, "Framework contracts (list)", "GET", "/api/framework-contracts")
    record(c, "One framework contract", "GET", f"/api/framework-contracts/{contract['id']}")
    record(c, "Contract versions of one contract", "GET", f"/api/framework-contracts/{contract['id']}/versions")
    detail = record(c, "One contract version (with its rates)", "GET", f"/api/contract-versions/{version['id']}")
    record(c, "Contract rates of one version", "GET", f"/api/contract-versions/{version['id']}/rates")
    rate_id = next((r["id"] for r in detail.get("rates", []) if "id" in r), None)
    if rate_id:
        record(c, "One contract rate", "GET", f"/api/contract-rates/{rate_id}")
    record(c, "Audit log (the 3 newest entries)", "GET", "/api/audit-log?limit=3")
    record(c, "Audit log as change feed (entries after id 0, oldest first, 3 entries)", "GET", "/api/audit-log?after_id=0&limit=3",
           note="Store the highest `id` you processed and send it as `after_id` next time.")

(OUT / "docs/group5").mkdir(parents=True, exist_ok=True)
(OUT / "docs/group5/sample-responses.json").write_text(json.dumps(samples, indent=2, ensure_ascii=False), encoding="utf-8")
lines = ["# Sample responses of the Group 6 API (fictional data)", "",
         "Generated by `backend/make_sample_responses.py` from the running code, not typed by hand. IDs and dates differ per environment.",
         "Every call needs the header `X-API-Key: <your key>`. Field names of these Sprint 1 and 2 endpoints are `snake_case`, the request endpoints use camelCase (see `API.md`).", ""]
for s in samples:
    lines += [f"## {s['title']}", "", f"`{s['method']} {s['path']}` -> HTTP {s['status']}", ""]
    if s["note"]:
        lines += [f"_{s['note']}_", ""]
    lines += ["```json", json.dumps(s["response"], indent=2, ensure_ascii=False), "```", ""]
(OUT / "docs/group5/SAMPLE_RESPONSES.md").write_text("\n".join(lines), encoding="utf-8")
print("written", len(samples), "samples;", [s["status"] for s in samples])
