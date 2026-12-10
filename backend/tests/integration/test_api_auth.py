import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.postgres


@pytest.fixture
def client():
    return APIClient()


def test_health_needs_no_auth(client, db):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json()["checks"]["database"] == "up"


def test_missing_token_is_401_with_challenge(client, db):
    resp = client.get("/api/v1/me")
    assert resp.status_code == 401
    assert resp["WWW-Authenticate"].startswith("Bearer")
    assert resp["Content-Type"] == "application/problem+json"
    assert resp["X-Request-ID"]


def test_me_returns_granted_companies(client, tenant, token_validator, make_token):
    resp = client.get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {make_token()}")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert [c["code"] for c in body["companies"]] == ["FX"]
    assert body["active_company_id"] == str(tenant["fx"].id)
    tenant["user"].refresh_from_db()
    assert tenant["user"].entra_object_id is not None  # bound at first sign-in


def test_selecting_ungranted_company_is_403(client, tenant, token_validator, make_token):
    resp = client.get(
        "/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {make_token()}", HTTP_X_COMPANY_ID=str(tenant["ig"].id)
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "company_not_accessible"


def test_unprovisioned_user_is_403(client, db, token_validator, make_token):
    resp = client.get(
        "/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {make_token(preferred_username='stranger@x.example')}"
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "user_not_provisioned"


def test_invalid_token_is_401(client, db, token_validator, make_token):
    resp = client.get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {make_token(aud='api://other')}")
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_token"


def test_companies_endpoint_lists_only_granted(client, tenant, token_validator, make_token):
    resp = client.get("/api/v1/tenancy/companies", HTTP_AUTHORIZATION=f"Bearer {make_token()}")
    assert resp.status_code == 200
    assert [c["code"] for c in resp.json()["results"]] == ["FX"]
