import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .database import Base, engine
from .routers import catalogue, group7, rates, requests, suppliers, versions
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once when the server starts: create tables and fill the fixed seniority levels.
    Base.metadata.create_all(engine)
    seed()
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

app.include_router(catalogue.router)
app.include_router(suppliers.router)
app.include_router(group7.router)
app.include_router(versions.router)
app.include_router(rates.router)
app.include_router(requests.router)


@app.get("/health", tags=["Operations"])
def health():
    """Health endpoint (course requirement: observability)."""
    return {"status": "ok"}


# Cloud: the deploy workflow copies the built React app into backend/static. If that folder exists, the API
# also serves the web pages, so frontend and API share one address. Must stay the last route (it matches "/").
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if (STATIC_DIR / "index.html").is_file():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
