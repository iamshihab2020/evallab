"""The owner key and public-read mode.

Routes are taken from the app itself, so a route added later is covered without
anyone remembering to list it here. No database is touched: the key check is a
router dependency and rejects the request before any handler runs.
"""

from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src import deps
from src.config import settings
from src.main import app

OWNER_KEY = "owner-key-for-tests"
DUMMY_ID = "00000000-0000-0000-0000-000000000000"
OPEN_PATHS = {"/api/v1/health"}


def _routes(write: bool) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or route.path in OPEN_PATHS:
            continue
        path = re.sub(r"\{[^}]+\}", DUMMY_ID, route.path)
        for method in sorted(route.methods):
            if (method not in deps.READ_METHODS) == write:
                found.append((method, path))
    return found


@pytest.fixture
def client() -> TestClient:
    # Not used as a context manager, so the lifespan (seeding, DB) never runs.
    return TestClient(app)


@pytest.fixture
def public_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", OWNER_KEY)
    monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", True)


def test_there_are_write_routes_to_check() -> None:
    assert len(_routes(write=True)) >= 20


@pytest.mark.parametrize(("method", "path"), _routes(write=True))
def test_every_write_needs_the_owner_key_in_public_read_mode(
    client: TestClient, public_read: None, method: str, path: str
) -> None:
    assert client.request(method, path).status_code == 401
    wrong = client.request(method, path, headers={"X-API-Key": "not-the-key"})
    assert wrong.status_code == 401


@pytest.mark.parametrize(("method", "path"), _routes(write=False))
def test_reads_need_a_key_when_public_read_is_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", OWNER_KEY)
    monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", False)
    assert client.request(method, path).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(deps.READ_METHODS))
async def test_reads_pass_without_a_key_in_public_read_mode(public_read: None, method: str) -> None:
    request = type("R", (), {"method": method})()
    await deps.verify_api_key(request, None)  # type: ignore[arg-type]


def test_health_is_open_and_reports_the_mode(client: TestClient, public_read: None) -> None:
    body = client.get("/api/v1/health").json()
    assert body["auth_required"] is True
    assert body["public_read"] is True
    assert OWNER_KEY not in str(body)


def test_key_check_accepts_only_the_owner_key(client: TestClient, public_read: None) -> None:
    assert client.post("/api/v1/auth/check").status_code == 401
    ok = client.post("/api/v1/auth/check", headers={"X-API-Key": OWNER_KEY})
    assert ok.status_code == 204


def test_no_key_configured_means_no_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", "")
    monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", False)
    assert client.post("/api/v1/auth/check").status_code == 204


def test_startup_refuses_public_read_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", "")
    monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", True)
    with pytest.raises(RuntimeError, match="EVALLAB_API_KEY is empty"):
        deps.check_auth_settings()


def test_startup_allows_the_other_combinations(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, public in (("", False), (OWNER_KEY, False), (OWNER_KEY, True)):
        monkeypatch.setattr(settings, "EVALLAB_API_KEY", key)
        monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", public)
        deps.check_auth_settings()
