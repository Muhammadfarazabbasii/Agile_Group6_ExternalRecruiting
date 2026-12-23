import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import current_user, require_staff
from .database import Base, engine
from .routers import auth_routes, catalogue, group7, billing, offers, orders, rates, request_flow, requests, suppliers, versions
from .seed import seed
from .seed_catalogue import seed_catalogue


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once when the server starts: create tables and fill the fixed seniority levels.
    Base.metadata.create_all(engine)
    seed()
    if os.getenv("SEED_CATALOGUE", "").lower() in ("1", "true", "yes"):
        seed_catalogue()  # adds missing categories, roles and skills, changes nothing else
    yield


app = FastAPI(
    title="Group 6 External Recruiting API",
    version="0.2.0",
    description=(
        "Sprint 1 and 2: role catalogue (US-01), suppliers and framework contracts incl. take-over from Group 7 (US-02), "
        "contract versions with rates and comparison (US-03), maximum daily rates per role and level (US-04), "
        "travel surcharge cap per version (US-05), external expert requests (US-06)."
    ),
    lifespan=lifespan,
)

# Web addresses that may call this API from a browser. In the cloud set ALLOWED_ORIGINS to the frontend URL(s),
# separated by commas, for example https://my-frontend.azurestaticapps.net
DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
allowed_origins = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(catalogue.router, dependencies=[Depends(current_user)])
app.include_router(suppliers.router, dependencies=[Depends(require_staff)])
app.include_router(group7.router, dependencies=[Depends(require_staff)])
app.include_router(versions.router, dependencies=[Depends(require_staff)])
app.include_router(rates.router, dependencies=[Depends(require_staff)])
app.include_router(requests.router, dependencies=[Depends(current_user)])
app.include_router(request_flow.router, dependencies=[Depends(current_user)])
app.include_router(offers.router, dependencies=[Depends(current_user)])
app.include_router(orders.router, dependencies=[Depends(current_user)])
app.include_router(billing.router, dependencies=[Depends(current_user)])


@app.get("/health", tags=["Operations"])
def health():
    """Health endpoint (course requirement: observability)."""
    return {"status": "ok"}


# Optional stand-in for Group 7 while their real server is not available (see group7_suppliers.py).
# Off by default: the real Group 7 must be used as soon as we have their address.
if os.getenv("ENABLE_GROUP7_SUPPLIERS", "").lower() in ("1", "true", "yes"):
    from .group7_suppliers import app as group7_suppliers_app

    app.mount("/group7-suppliers", group7_suppliers_app)

# The address of the app itself (/) shows the API page for the other groups (/docs), like the API of the other groups.
@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")


# Cloud: the deploy workflow copies the built React app into backend/static. If that folder exists, the API
# also serves the web pages, under /app (so the login page is not what the other groups see on the main address).
FRONTEND_PATH = "/app"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if (STATIC_DIR / "index.html").is_file():
    app.mount(FRONTEND_PATH, StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
