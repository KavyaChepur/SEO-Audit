import pytest
from fastapi.testclient import TestClient

from conftest import FakeSite, html, page
from seo_audit import api
from seo_audit.audit import run_audit

client = TestClient(api.app)


@pytest.fixture
def fake_runner(monkeypatch):
    """Route the API's audits to a fake site (real validation, mocked network, no LLM)."""
    site = FakeSite({"/": page(html(body='<a href="/nope">x</a>'))})

    def runner(url, **kwargs):
        return run_audit(url, client=site.client(), llm=None, check_public_host=False, delay=0, **kwargs)
    monkeypatch.setattr(api, "audit_runner", runner)


def test_post_audit_returns_structured_json(fake_runner):
    res = client.post("/api/audit", json={"url": "shop.example.com", "max_pages": 5})
    assert res.status_code == 200
    body = res.json()
    assert body["site"] == "https://shop.example.com/"
    assert len(body["metrics"]) == 5
    assert isinstance(body["overall"]["score"], int)
    assert body["actions"]["source"] == "rule_based"
    assert body["actions"]["items"][0]["priority"] == 1


@pytest.mark.parametrize("payload, field", [
    ({}, "url"),
    ({"url": "https://x.com", "max_pages": 0}, "max_pages"),
    ({"url": "https://x.com", "max_pages": 5000}, "max_pages"),
    ({"url": 123}, "url"),
])
def test_invalid_request_bodies_get_422_with_envelope(payload, field):
    res = client.post("/api/audit", json=payload)
    assert res.status_code == 422
    err = res.json()["error"]
    assert err["code"] == "invalid_request"
    assert any(d["field"] == field for d in err["details"])


@pytest.mark.parametrize("url, status, code", [
    ("ftp://example.com", 422, "unsupported_scheme"),
    ("   ", 422, "empty_url"),
    ("http://localhost:8000/admin", 400, "blocked_host"),
    ("http://127.0.0.1/", 400, "blocked_host"),
])
def test_invalid_urls_get_clear_errors(url, status, code):
    res = client.post("/api/audit", json={"url": url})   # real runner: fails before any network call
    assert res.status_code == status
    assert res.json()["error"]["code"] == code


def test_unreachable_site_is_502(monkeypatch):
    site = FakeSite({"/": page("down", status=503)})
    monkeypatch.setattr(api, "audit_runner",
                        lambda url, **kw: run_audit(url, client=site.client(), llm=None, check_public_host=False, delay=0, **kw))
    res = client.post("/api/audit", json={"url": "https://shop.example.com"})
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "start_page_error"


def test_web_page_and_health():
    assert client.get("/health").json() == {"status": "ok"}
    res = client.get("/")
    assert res.status_code == 200 and "<form" in res.text
