import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from provider_routing_service import InfraiAccountClient, choose_preference


def test_tenant_policy_excludes_the_selected_provider():
    account = choose_preference(" acme ", "image", " vendor-a ")

    assert account.lifecycle == "onboarded"
    assert account.preference.request_body() == {"capability": "ai.image", "exclude": ["vendor-a"]}


def test_routing_boundary_uses_put_and_exact_body(monkeypatch):
    captured = {}

    def fake_request(self, method, path, body=None, query="", idempotency_key=None):
        captured.update(method=method, path=path, body=body, idempotency_key=idempotency_key)
        return {"ok": True, "data": {"updated": True}}

    monkeypatch.setattr(InfraiAccountClient, "request", fake_request)
    account = choose_preference("acme", "text", None)
    response = InfraiAccountClient("test-key").set_routing(account)

    assert response["data"]["updated"] is True
    assert captured == {
        "method": "PUT",
        "path": "/v1/account/routing/set",
        "body": {
            "capability": "text",
            "idempotency_key": "tenant:acme:routing:text",
        },
        "idempotency_key": "tenant:acme:routing:text",
    }
