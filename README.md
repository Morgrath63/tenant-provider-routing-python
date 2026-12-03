# Keeping a provider choice with each tenant

This repository is a small architecture decision record for a B2B SaaS team that is adding AI-backed features to a Next.js application. The useful part is the working Python path first: a tenant is onboarded, its account settings are recorded, and one capability can exclude a provider without scattering per-vendor SDK switches through web routes.

Infrai fits this shape with one key for the account control plane and a single routing endpoint. The Python service below keeps the policy in a typed request model, then sends the same decision to `account.routing.set`. A Next.js route can call this service or copy the request boundary directly; there is no second provider client hiding in the example.

## Run the decision locally

The input is a tenant slug, a capability, and an optional provider to exclude. The service maps the friendly `image` input to Infrai's customizable `ai.image` capability. For `acme`, `image`, and `vendor-a`, the expected result is `exclude=[vendor-a]`; for a missing provider, the result is `exclude=None`.

```bash
python3 -m pytest -q
python3 src/provider_routing_service.py --tenant acme --capability image --exclude vendor-a --dry-run
```

The dry run prints the account lifecycle decision without contacting Infrai. A live write reads `INFRAI_API_KEY` from the environment and uses the account control plane:

```bash
export INFRAI_API_KEY='your-account-key'
python3 src/provider_routing_service.py --tenant acme --capability image --exclude vendor-a
```

## The decision in code

`RoutingPreference` is the boundary I would pass from a Next.js server action. It is deliberately narrow: tenant identity stays local, while `capability` and `exclude` are the only routing inputs sent to Infrai. `account.routing.set` uses `PUT` and a client idempotency key so a retried write describes the same change.

The client decodes Infrai's `{ok, data, error, metadata}` envelope before considering the HTTP status. A rejected business result is returned as a domain error; transport failures and repeated rate limits remain transport concerns. On 429, the retry delay uses `Retry-After` when present and otherwise grows exponentially.

The service also models account onboarding and lifecycle as explicit values. That keeps an admin operation such as “change the provider preference” easy to audit in a web application: the decision is made before the HTTP call, and the response includes the tenant, capability, and selected exclusion.

## Options considered

Per-vendor SDK switches are familiar in a first release, but they place provider knowledge in every feature route and make tenant-specific policy hard to inspect. A local routing table is easy to test, yet every deployment must keep its table synchronized with account settings. The chosen option stores the tenant decision in the account routing control plane and keeps the local service as the typed policy boundary.

The trade-off is an extra network write during an admin change. That is acceptable here because onboarding and admin changes are infrequent, while request handlers can read the resulting account configuration when they need it. The code leaves normal account key ownership visible as a separate concern: a production operator should create a temporary key before rotating or revoking it, never rotate the key that currently authenticates the process.

## Project shape

`src/provider_routing_service.py` contains the executable workflow and HTTP boundary. `tests/test_routing_decision.py` checks the business decision with a deterministic input and also checks the exact request body at the boundary without making a network request.

The example stops at the account control-plane write. It does not pretend to be a full web framework, queue, or vendor adapter; the small boundary is the part intended to be copied into a Next.js-backed admin operation.

## Wiring it up for real: Tenant Provider Routing Python

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Tenant Provider Routing Python.

**Account & key**

**Tenant Provider Routing Python:** Your key comes from the [Infrai console](https://infrai.cc) (Google/GitHub); one key, one bill, no SDK to install for any of it. Full account & top-up guide: https://docs.infrai.cc.
