"""Cloud settings: database URL and allowed origins."""
import pytest

from app.database import normalize_database_url


@pytest.mark.parametrize(
    "given,expected",
    [
        ("postgres://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
        ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///./group6.db", "sqlite:///./group6.db"),
    ],
)
def test_database_url_is_normalised(given, expected):
    assert normalize_database_url(given) == expected


def test_cors_allows_the_configured_origin_only(client):
    ok = client.options("/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_static_folder_is_next_to_app_package():
    """main.py looks for the built React app in backend/static (the deploy workflow copies it there)."""
    from pathlib import Path

    import app.main as main_module

    assert main_module.STATIC_DIR == Path(main_module.__file__).resolve().parent.parent / "static"


def test_main_address_shows_the_api_page_and_the_web_app_lives_under_app(client):
    """Other groups open the main address and get the API page, not our login page."""
    from app import main as main_module

    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/docs"
    assert main_module.FRONTEND_PATH == "/app"
    assert client.get("/docs").status_code == 200
