"""Stand-in for Group 7 (Expert Supplier), for development and tests of Group 6 only.

It answers like Group 7's API description (docs/group7/openapi.yaml, draft 0.1.0), but only the parts Group 6 uses:
  GET  /api/v1/suppliers
  GET  /api/v1/framework-contracts
  GET  /api/v1/framework-contracts/{id}
  POST /api/v1/sourcing-requests   (US-07: accepted and kept in memory)
  GET  /api/v1/sourcing-requests   (to see what we sent)
Data comes from group7_suppliers_data.json. Edit the file (or use PUT /data) to play through cases, for example a withdrawn supplier.
NOT the real Group 7. Do not present it as theirs; switch GROUP7_BASE_URL to their URL when they give it.

Run on its own:  python -m uvicorn app.group7_suppliers:app --port 8080   (then GROUP7_BASE_URL=http://localhost:8080/api/v1)
Inside the cloud app: set ENABLE_GROUP7_SUPPLIERS=true, then it is served at /group7-suppliers and
GROUP7_BASE_URL=https://<your-app>/group7-suppliers/api/v1 (or http://localhost:8000/group7-suppliers/api/v1 locally).
"""
import json
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException

DATA_FILE = Path(__file__).parent / "group7_suppliers_data.json"
app = FastAPI(title="Group 7 Suppliers", version="0.1.0")
state = {"data": json.loads(DATA_FILE.read_text(encoding="utf-8")), "requests": []}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/suppliers")
def suppliers():
    return state["data"]["suppliers"]


@app.get("/api/v1/framework-contracts")
def contracts():
    return state["data"]["frameworkContracts"]


@app.get("/api/v1/framework-contracts/{contract_id}")
def contract(contract_id: str):
    for c in state["data"]["frameworkContracts"]:
        if c["id"] == contract_id:
            return c
    raise HTTPException(404, "Framework contract not found")


@app.post("/api/v1/sourcing-requests", status_code=202)
def receive_request(body: dict = Body(...)):
    state["requests"].append(body)
    return {"accepted": True, "count": len(state["requests"])}


@app.get("/api/v1/sourcing-requests")
def received_requests():
    return state["requests"]


@app.put("/data")
def replace_data(body: dict = Body(...)):
    """Replace the sample data while running (keys: suppliers, frameworkContracts)."""
    if "suppliers" not in body or "frameworkContracts" not in body:
        raise HTTPException(422, "Need keys suppliers and frameworkContracts")
    state["data"] = body
    return {"ok": True}


@app.post("/reset")
def reset():
    state["data"] = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    state["requests"] = []
    return {"ok": True}
