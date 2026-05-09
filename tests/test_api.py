"""API tests — verify endpoint shapes, error handling (RFC 7807), and validation."""

import httpx
import pytest


@pytest.fixture
async def client(app_with_seeded_db):  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app_with_seeded_db)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_healthz_returns_ok(client: httpx.AsyncClient):
    r = await client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"


async def test_readyz_passes_with_seeded_db(client: httpx.AsyncClient):
    r = await client.get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["data_loaded"] is True


async def test_q1_endpoint_returns_decimal_as_string(client: httpx.AsyncClient):
    r = await client.get("/api/v1/stats/total-aum")
    assert r.status_code == 200
    body = r.json()
    assert "total_aum" in body
    # Decimal precision preserved through JSON as string
    assert isinstance(body["total_aum"], str)
    assert float(body["total_aum"]) > 5_000_000_000


async def test_q2_endpoint_respects_limit(client: httpx.AsyncClient):
    r = await client.get("/api/v1/stats/top-securities?limit=5")
    assert r.status_code == 200
    body = r.json()
    assert len(body["securities"]) == 5
    assert body["limit"] == 5


async def test_q3_endpoint_returns_all_custodians(client: httpx.AsyncClient):
    r = await client.get("/api/v1/stats/custodians/leaderboard")
    assert r.status_code == 200
    body = r.json()
    custodians = {c["custodian"] for c in body["custodians"]}
    assert custodians == {"Schwab", "Fidelity", "Pershing", "BNY Mellon"}


async def test_advisor_not_found_returns_problem_details(client: httpx.AsyncClient):
    r = await client.get("/api/v1/advisors/does-not-exist")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"] == "/errors/advisor-not-found"
    assert body["status"] == 404
    assert body["title"] == "Advisor not found"
    assert body["instance"] == "/api/v1/advisors/does-not-exist"


async def test_security_not_found_returns_problem_details(client: httpx.AsyncClient):
    r = await client.get("/api/v1/securities/UNKNOWN_TICKER_XYZ")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"] == "/errors/security-not-found"


async def test_validation_error_on_invalid_risk_level(client: httpx.AsyncClient):
    r = await client.get("/api/v1/securities?risk_max=99")
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"] == "/errors/validation-error"


async def test_data_quality_surfaces_injected_edge_cases(client: httpx.AsyncClient):
    r = await client.get("/api/v1/insights/data-quality")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["orphan_tickers"] >= 3
    assert body["summary"]["unassigned_accounts"] >= 1
    assert body["summary"]["empty_advisors"] >= 1


async def test_account_detail_resolves_holdings(client: httpx.AsyncClient):
    # Pick an account from the list
    r = await client.get("/api/v1/accounts?limit=1")
    assert r.status_code == 200
    accounts = r.json()["accounts"]
    assert accounts
    number = accounts[0]["number"]
    detail = await client.get(f"/api/v1/accounts/{number}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["number"] == number
    assert "holdings" in body
    assert "total_value" in body


async def test_request_id_header_round_trips(client: httpx.AsyncClient):
    r = await client.get("/healthz", headers={"x-request-id": "test-trace-123"})
    assert r.headers["x-request-id"] == "test-trace-123"
