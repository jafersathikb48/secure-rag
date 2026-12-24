"""API routes need the session token of an approved account that matches the request."""
import os

import pytest
from fastapi.testclient import TestClient

from config.settings import get_settings
from main import app

client = TestClient(app)
ADMIN_ROUTES = [
    ("GET", "/api/v1/admin/pending-users"),
    ("GET", "/api/v1/admin/users"),
    ("GET", "/api/v1/admin/pending"),
    ("POST", "/api/v1/admin/approve-all"),
]


@pytest.fixture(autouse=True)
def tokens_required(monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_UNAUTHENTICATED_DEV", False)


def sign_in(username, password=None):
    body = {"username": username, "password": password or os.environ["DEMO_PASSWORD"]}
    return {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json=body).json()['token']}"}


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_admin_id_alone_is_rejected(method, path):
    assert client.request(method, path, params={"admin_id": "admin"}).status_code == 401


@pytest.mark.parametrize("token", ["YOUR_ADMIN_TOKEN", "admin_secret", os.environ["ADMIN_PASSWORD"]])
@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_fixed_strings_are_not_tokens(method, path, token):
    res = client.request(method, path, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401


def test_admin_token_works():
    headers = sign_in("admin", os.environ["ADMIN_PASSWORD"])
    assert client.get("/api/v1/admin/pending-users", params={"admin_id": "admin"}, headers=headers).status_code == 200
    assert client.get("/api/v1/auth/users", headers=headers).status_code == 200


def test_member_and_organization_admin_cannot_list_users():
    for username in ("usr_admin_01", "admin_finance"):
        assert client.get("/api/v1/admin/users", headers=sign_in(username)).status_code == 403


def test_documents_of_another_organization_are_blocked():
    headers = sign_in("usr_admin_01")
    assert client.get("/api/v1/documents/org_enterprise_01", headers=headers).status_code == 200
    assert client.get("/api/v1/documents/org_finance_corp", headers=headers).status_code == 403
    assert client.get("/api/v1/documents/org_finance_corp").status_code == 401


def test_query_as_another_user_is_blocked():
    body = {"query_text": "x", "user_id": "usr_finance_director", "org_id": "org_finance_corp"}
    assert client.post("/api/v1/query-verify", json=body, headers=sign_in("usr_admin_01")).status_code == 403
