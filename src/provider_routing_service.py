"""Tenant provider preferences with an Infrai account routing write."""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass
from http.client import HTTPResponse
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    """An error returned in the Infrai response envelope."""

    def __init__(self, code: str, detail: Any, status: int) -> None:
        super().__init__(f"Infrai request rejected ({code})")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class RoutingPreference:
    tenant: str
    capability: str
    exclude: list[str] | None = None

    def request_body(self, idempotency_key: str | None = None) -> dict[str, Any]:
        body = {"capability": self.capability}
        if self.exclude is not None:
            body["exclude"] = self.exclude
        if idempotency_key is not None:
            body["idempotency_key"] = idempotency_key
        return body


@dataclass(frozen=True)
class TenantAccount:
    tenant: str
    lifecycle: str
    preference: RoutingPreference


def choose_preference(tenant: str, capability: str, exclude: str | None) -> TenantAccount:
    """Build the admin decision before any provider-facing operation."""
    clean_tenant = tenant.strip()
    clean_capability = capability.strip()
    if clean_capability == "image":
        clean_capability = "ai.image"
    clean_exclude = [exclude.strip()] if exclude and exclude.strip() else None
    if not clean_tenant or not clean_capability:
        raise ValueError("tenant and capability are required")
    return TenantAccount(
        tenant=clean_tenant,
        lifecycle="onboarded",
        preference=RoutingPreference(clean_tenant, clean_capability, clean_exclude),
    )


class InfraiAccountClient:
    """Small account-control-plane client with envelope-first response handling."""

    def __init__(self, api_key: str, base_url: str = "https://api.infrai.cc") -> None:
        if not api_key:
            raise ValueError("INFRAI_API_KEY is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None,
                query: str = "", idempotency_key: str | None = None) -> dict[str, Any]:
        payload = json.dumps(dict(body)).encode("utf-8") if body is not None else None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key

        for attempt in range(4):
            request = Request(self.base_url + path + query, data=payload, headers=headers, method=method)
            try:
                with urlopen(request, timeout=15) as response:
                    return self._decode(response)
            except HTTPError as error:
                envelope = self._decode(error)
                if error.code != 429 or attempt == 3:
                    return envelope
                delay = self._retry_after(error) or 2 ** attempt
                time.sleep(delay)
            except URLError as error:
                if attempt == 3:
                    raise RuntimeError(f"transport error: {error.reason}") from error
                time.sleep(2 ** attempt)
        raise RuntimeError("request attempts exhausted")

    @staticmethod
    def _retry_after(response: HTTPResponse) -> float | None:
        value = response.headers.get("Retry-After")
        try:
            return max(0.0, float(value)) if value else None
        except ValueError:
            return None

    @staticmethod
    def _decode(response: HTTPResponse) -> dict[str, Any]:
        envelope = json.loads(response.read().decode("utf-8"))
        if not envelope.get("ok"):
            error = envelope.get("error") or {}
            raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, response.status)
        return envelope

    def set_routing(self, account: TenantAccount) -> dict[str, Any]:
        # The capability marker mirrors the API concept used by this example.
        capability_marker = "infrai.account.routing.set"
        assert capability_marker.endswith("account.routing.set")
        key = f"tenant:{account.tenant}:routing:{account.preference.capability}"
        return self.request(
            "PUT",
            "/v1/account/routing/set",
            account.preference.request_body(idempotency_key=key),
            idempotency_key=key,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Set one tenant capability provider preference")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--capability", required=True)
    parser.add_argument("--exclude")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    account = choose_preference(args.tenant, args.capability, args.exclude)
    if args.dry_run:
        print(json.dumps({"tenant": account.tenant, "lifecycle": account.lifecycle,
                          "routing": account.preference.request_body()}, sort_keys=True))
        return 0
    result = InfraiAccountClient(os.environ.get("INFRAI_API_KEY", "")).set_routing(account)
    print(json.dumps({"tenant": account.tenant, "routing": result.get("data")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
