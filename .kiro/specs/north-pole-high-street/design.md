# Design Document

## Overview

The North Pole High Street lets signed-in Shoppers buy mulled wine or book Grotto visits. The back end asks the North Pole Registry one yes/no question per order and stores a Receipt only when the answer allows the sale. The Registry contract is `openapi-v1.yaml`. All data is synthetic and all infrastructure is Terraform (local state, AWS provider `default_tags` with `team` and `workshop=north-pole-20261201`, single workshop region).

Key design decisions:

- One origin. CloudFront serves the static site from a private S3 bucket (origin access control) and forwards `/api/*` to an API Gateway HTTP API. No CORS is needed.
- One Python 3.13 Lambda (the Grotto Lambda) behind both routes (`POST /api/orders` and `GET /api/orders`). The handler routes on the HTTP API payload and has no web framework. Order logic is pure, dependency-injected Python, so it is tested without network or AWS. There is no build step: Terraform zips the `src/` directory, and `boto3` comes from the Lambda runtime.
- The Registry client is swappable. The Mock_Registry and the real HTTP client implement the same `Protocol`; the Registry URL environment variable selects one.
- Only the signal evidence is persisted. The Registry_ID lives only in memory for the duration of one request and is never logged.
- Build order (from the architecture diagram): (1) order logic and tests against the mock, packaged in the Grotto Lambda, (2) Grotto API (HTTP API) with Lambda and receipts table in Terraform, (3) CloudFront with the S3 site, (4) Shopper user pool and sign-in, (5) switch to the real Registry.

## Architecture

```mermaid
flowchart LR
  Browser -->|/ site| CF[CloudFront]
  CF -->|OAC| S3[(S3 site bucket<br/>HTML, CSS, JS, config.js)]
  CF -->|/api/* no cache<br/>AllViewerExceptHostHeader| APIGW[Grotto API<br/>HTTP API<br/>POST + GET /api/orders<br/>JWT authorizer]
  APIGW -->|checks token| Pool[Shopper user pool<br/>managed login, PKCE<br/>5 synthetic shoppers]
  APIGW --> Lambda[Grotto Lambda<br/>Python 3.13<br/>order logic, token cache]
  Lambda -->|put / query receipts<br/>no registry IDs| DDB[(Receipts_Table)]
  Lambda -->|read shop client credentials| SM[Secrets Manager<br/>Shop_Secrets]
  Lambda -.->|client credentials, then POST /signals| Registry[North Pole Registry<br/>other team's account]
  Lambda -.->|no Registry URL| Mock[Mock_Registry in Lambda]
  Browser -->|authorization code + PKCE| Pool
```

### Request flow for `POST /api/orders`

1. Browser sends `Authorization: Bearer <token>` with `{shop, registry_id, quantity}`.
2. CloudFront forwards the request (no caching, all viewer headers except Host).
3. API Gateway validates the JWT against the Shopper_Pool. Invalid or missing token returns 401 before the Lambda runs.
4. Lambda validates input, looks up the shop config, obtains a token for the shop, calls the Registry, validates the response, and on Allowed writes a Receipt.
5. Lambda returns a JSON outcome. The Registry_ID is not echoed.

## Components and Interfaces

### Repository layout

```
requirements-dev.txt  # pytest, hypothesis, jsonschema (tests only)
pytest.ini            # testpaths = tests, pythonpath = src
src/
  grotto/
    __init__.py
    handler.py        # lambda_handler: routing, JWT sub extraction, HTTP mapping
    orders.py         # place_order(): validation, pricing, decision
    shops.py          # ShopConfig (frozen dataclass), SHOPS in integer pence
    registry.py       # RegistryClient Protocol, HttpRegistryClient, error classes
    mock_registry.py  # MockRegistry
    tokens.py         # per-shop token cache
    receipts.py       # ReceiptStore, DynamoReceiptStore, InMemoryReceiptStore, build_receipt()
    logging_safe.py   # JSON logger with redaction
tests/                # pytest + Hypothesis
site/                 # index.html, shop pages, receipts.html, app.js, auth.js, styles.css
site/tests/           # node --test unit tests for site JavaScript
terraform/            # *.tf, terraform.tfvars (git-ignored)
```

Runtime dependencies: the standard library and `boto3` (provided by the Lambda Python 3.13 runtime, so nothing is vendored). Test dependencies are in `requirements-dev.txt`. Terraform zips `src/` directly; the Lambda handler setting is `grotto.handler.lambda_handler`.

### shops.py (server-side configuration, Requirement 4)

```python
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

SignalName = Literal["over_18", "on_nice_list"]


@dataclass(frozen=True)
class ShopConfig:
    shop: str
    item: str
    unit_price_pence: int
    max_quantity: int
    signal: SignalName
    scope: str  # signals/over_18 | signals/on_nice_list


SHOPS = MappingProxyType({
    "mulled-wine-stall": ShopConfig("mulled-wine-stall", "Mulled wine", 450, 6, "over_18", "signals/over_18"),
    "santas-grotto": ShopConfig("santas-grotto", "Grotto visit", 1200, 4, "on_nice_list", "signals/on_nice_list"),
})


def pounds(pence: int) -> str:
    return f"{pence // 100}.{pence % 100:02d}"
```

Lookups use `SHOPS.get(shop)` after checking `isinstance(shop, str)`, so unhashable or non-string shop values are rejected as unknown shops. Money is held as integer pence internally and formatted as pounds (`"4.50"`) in responses and receipts.

### orders.py

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Literal

Reason = Literal["bad_input", "unknown_citizen", "registry_unavailable", "registry_error", "internal_error"]


@dataclass(frozen=True)
class Allowed:
    receipt: dict  # public receipt fields only


@dataclass(frozen=True)
class Refused:
    reason: str = "not_eligible"


@dataclass(frozen=True)
class Failed:
    reason: Reason


OrderOutcome = Allowed | Refused | Failed


@dataclass(frozen=True)
class Deps:
    registry: "RegistryClient"
    store: "ReceiptStore"
    now: Callable[[], datetime]
    new_id: Callable[[], str]


def place_order(body: object, purchaser: str, deps: Deps) -> OrderOutcome: ...
```

Steps: validate shop, `registry_id` (regex `^NP-[0-9]{6}$` with `re.fullmatch`), quantity (`type(q) is int`, so `bool` and floats are rejected, within 1..max) → request signal → validate response (`signal` equals requested, `result` is a `bool`, `issued_at` and `expires_at` are strings) → if false return `Refused` → build and store Receipt → return `Allowed`. Fields other than `shop`, `registry_id` and `quantity` in the body are ignored. `purchaser` is a parameter taken from the JWT `sub` by the handler, never from the body. `place_order` catches `UnknownCitizen`, `RegistryUnavailable`, `RegistryError` and store failures and maps them to `Failed`, so it does not raise for expected failures.

The stored Receipt has these keys: `purchaser`, `order_id`, `shop`, `item`, `quantity`, `unit_price`, `total`, `created_at`, `signal`, `result`, `issued_at`, `expires_at`.

### registry.py

```python
import json
import socket
import urllib.error
import urllib.request
from typing import Protocol


class RegistryClient(Protocol):
    def request_signal(self, shop: ShopConfig, registry_id: str) -> dict: ...


class UnknownCitizen(Exception): ...
class RegistryUnavailable(Exception): ...  # timeout or 5xx after one retry
class RegistryError(Exception): ...        # 400, 401, 403, other non-5xx, malformed body
```

`HttpRegistryClient`:

- `POST {registry_url}/signals` with JSON `{"registry_id", "signal"}` and the bearer token for the shop, using `urllib.request.urlopen(request, timeout=5)`. The 5 second timeout applies to each attempt.
- Timeout (`TimeoutError`, `socket.timeout`), `urllib.error.URLError` without an HTTP status, or an `HTTPError` with a 5xx status: retry once, then raise `RegistryUnavailable`.
- 404: `UnknownCitizen`. 400, 403 and other non-5xx statuses: `RegistryError`.
- 401: `RegistryError("auth")`. The body is never read or parsed with the Error schema (API Gateway returns `{"message": "Unauthorized"}`). The cached token for that shop is discarded.
- A 200 body that is not valid JSON or not a JSON object raises `RegistryError`.
- Exceptions are raised with fixed messages and `from None`, so they never include the Registry_ID, token or secret, and the original exception text is not chained into logs.
- The `opener` (default `urllib.request.urlopen`) is injected so tests run with a fake and no network.

### tokens.py

`TokenCache` holds a module-level `dict` keyed by shop name, so warm invocations reuse it. `get(shop, now)` returns the cached token when `expires_at - now > 60` seconds, otherwise requests a new token from the token URL with `grant_type=client_credentials` and `scope=<shop scope>`, using HTTP Basic client authentication (`Authorization: Basic base64(client_id:client_secret)`) and `urllib.request.urlopen(..., timeout=5)`. The expiry is `now + expires_in` from the token response. Shop_Secrets (`client_id`, `client_secret`) are read once per container with boto3 `secretsmanager.get_secret_value` (one secret per shop, ARNs in environment variables) and kept in the module-level cache. The secret reader, HTTP opener and clock are injected so the cache is testable without network. `discard(shop)` removes a cached token (used after a Registry 401).

### mock_registry.py

Implements `RegistryClient` with deterministic behaviour keyed on synthetic IDs:

| Registry_ID | Behaviour |
|---|---|
| `NP-000001` | result true |
| `NP-000002` | result false |
| `NP-000404` | raises `UnknownCitizen` |
| `NP-000999` | returns the wrong signal |
| `NP-000503` | raises `RegistryUnavailable` |
| any other valid ID | result true |

Responses conform to `SignalResponse` with `expires_at = issued_at + 1 hour` (UTC ISO 8601).

### receipts.py

```python
from typing import Protocol


class ReceiptStore(Protocol):
    def put(self, receipt: dict) -> None: ...
    def list_for(self, purchaser: str) -> list[dict]: ...
```

`DynamoReceiptStore` uses a boto3 DynamoDB `Table` resource. DynamoDB table `receipts`: partition key `purchaser` (S), sort key `order_id` (S, time-ordered such as a UUIDv7-style or ULID value). `list_for` runs `table.query(KeyConditionExpression=Key("purchaser").eq(purchaser))` and follows `LastEvaluatedKey`, so a caller can only ever read their own items. `put` calls `put_item` with `ConditionExpression="attribute_not_exists(order_id)"` to guard against overwrite; `ClientError` is wrapped in a store error that carries no item data. `build_receipt()` copies only the named Signal_Evidence fields from the Registry response, so extra response fields are dropped. `InMemoryReceiptStore` implements the same interface for tests. Quantity is stored as a number and read back as `int`; other values are strings or a boolean.

### handler.py

```python
import base64
import json


def lambda_handler(event: dict, context: object) -> dict:
    try:
        route = event.get("routeKey", "")
        sub = event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
    except (KeyError, TypeError):
        return _response(401, {"message": "Unauthorized"})  # defence in depth

    deps = _get_deps()  # built once per container from environment variables
    try:
        if route == "POST /api/orders":
            body = _parse_body(event)  # None on invalid JSON
            outcome = place_order(body, sub, deps)
            status, payload = to_http(outcome)
            return _response(status, payload)
        if route == "GET /api/orders":
            receipts = [to_public_receipt(r) for r in deps.store.list_for(sub)]
            return _response(200, {"receipts": receipts})
        return _response(404, {"status": "error", "reason": "bad_input"})
    except Exception as exc:  # last resort: log the class name only
        logger.error({"event": "unhandled_error", "error": type(exc).__name__})
        return _response(500, {"status": "error", "reason": "internal_error"})


def _response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }
```

- The Lambda uses API Gateway HTTP API payload format 2.0. `sub` is read from `event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]`. A missing claim returns 401.
- `_parse_body` decodes base64 when `isBase64Encoded` is true, rejects bodies over 10 KB, and returns a value that makes `place_order` return `bad_input` when the JSON is invalid.
- No code logs the event, body, headers or query string.
- `GET /api/orders` returns receipts with `purchaser` removed.
- Registry selection happens in `_get_deps()`: if env `REGISTRY_URL` is empty, use `MockRegistry`, otherwise `HttpRegistryClient` with a `TokenCache`.

### HTTP responses

| Outcome | HTTP | Body |
|---|---|---|
| allowed | 200 | `{"status":"allowed","receipt":{order_id, shop, item, quantity, unit_price, total, created_at}}` |
| refused | 200 | `{"status":"refused","reason":"not_eligible"}` |
| error bad_input | 400 | `{"status":"error","reason":"bad_input"}` |
| error unknown_citizen | 404 | `{"status":"error","reason":"unknown_citizen"}` |
| error registry_unavailable | 503 | `{"status":"error","reason":"registry_unavailable"}` |
| error registry_error / receipt write failure | 502 / 500 | `{"status":"error","reason":"registry_error"}` or `"internal_error"` |
| no valid JWT | 401 | API Gateway default |
| `GET /api/orders` | 200 | `{"receipts":[...]}` |

Refused and error bodies never contain the Registry_ID or citizen data.

### Safe logging

`logging_safe.py` exports a `logger` with `info` and `error` that write one JSON line per call (through the standard `logging` module to the Lambda log stream), with a fixed set of fields (`event`, `shop`, `outcome`, `reason`, `order_id`, `error`). The serializer replaces any `NP-[0-9]{6}` match in every string value with `NP-******`, and the code never passes bodies, tokens or secrets to the logger. The handler's catch-all logs only the exception class name, never its message or traceback (`logger.exception` and `exc_info` are not used). Nothing in the code calls `print` directly. The logger writes through an injectable sink so tests can capture the output.

### Website (plain HTML, CSS, JS)

- `config.js` (written by Terraform): `window.CONFIG = {cognitoDomain, clientId, redirectUri}`.
- `auth.js`: PKCE (random verifier, S256 challenge, `state`), redirect to the managed login `/oauth2/authorize`, code exchange at `/oauth2/token` with `redirect_uri` and `code_verifier`, tokens held in `sessionStorage`, sign-out clears them and calls the Cognito `/logout` endpoint. A visitor with no valid token is redirected to the login page.
- `app.js`: two shop forms (Registry_ID, quantity) sending only `{shop, registry_id, quantity}`. After every attempt, whatever the outcome, the Registry_ID field is cleared. The ID is never put in the URL or in storage.
- `outcomeMessage(response)`: pure function mapping outcome to text. Distinct messages for allowed (item, quantity, total), refused, bad input, unknown citizen, registry unavailable (clearly "not refused, try again"), and other errors.
- `receipts.html`: calls `GET /api/orders`, lists receipts, shows an empty-state message when none exist.

### Terraform

| File | Resources |
|---|---|
| `providers.tf` | AWS provider with `default_tags {team, workshop = "north-pole-20261201"}`, region from variable, local backend |
| `variables.tf` | `region`, `team`, `registry_url`, `registry_token_url`, per-shop client id and secret (sensitive) |
| `dynamodb.tf` | `receipts` table, on-demand billing, keys `purchaser` and `order_id` |
| `secrets.tf` | One Secrets Manager secret per shop |
| `lambda.tf` | Lambda (`runtime = "python3.13"`, `handler = "grotto.handler.lambda_handler"`, no `architectures` override), `data "archive_file"` zipping the `src/` directory (`source_dir`, excluding `__pycache__`) with `source_code_hash` from the archive, execution role with least privilege: `dynamodb:PutItem`, `Query` on the table; `secretsmanager:GetSecretValue` on the two secrets; CloudWatch Logs write |
| `apigw.tf` | HTTP API (payload format 2.0), JWT authorizer (issuer = user pool, audience = app client), routes `POST /api/orders` and `GET /api/orders`, Lambda integration, stage with auto deploy |
| `cognito.tf` | User pool (`allow_admin_create_user_only = true`), domain, public app client (no secret, code flow, PKCE, callback and logout URLs from the distribution), five `aws_cognito_user` resources with `message_action = "SUPPRESS"` |
| `site.tf` | Private S3 bucket (public access blocked), CloudFront OAC, bucket policy for the distribution, site file objects, `config.js` object |
| `cloudfront.tf` | Default behaviour to S3; ordered behaviour `/api/*` to the HTTP API origin with all methods allowed, cache policy `Managed-CachingDisabled`, origin request policy `Managed-AllViewerExceptHostHeader` |

Registry URL, token URL, client IDs and secrets come from a git-ignored `terraform.tfvars`. An empty `registry_url` leaves the Lambda on the Mock_Registry. Because the distribution domain is needed in the Cognito callback URL and `config.js`, Cognito client URLs reference `aws_cloudfront_distribution.site.domain_name`.

## Data Models

### Receipt (DynamoDB item)

| Attribute | Type | Notes |
|---|---|---|
| `purchaser` | S | JWT `sub`, partition key |
| `order_id` | S | sort key |
| `shop` | S | `mulled-wine-stall` or `santas-grotto` |
| `item` | S | from server config |
| `quantity` | N | integer |
| `unit_price` | S | decimal pounds, e.g. `"4.50"` |
| `total` | S | decimal pounds |
| `created_at` | S | ISO 8601 UTC |
| `signal` | S | evidence |
| `result` | BOOL | evidence, always true for stored receipts |
| `issued_at` | S | evidence |
| `expires_at` | S | evidence |

There is no `registry_id` attribute and no other Registry response field.

### Order request

```json
{"shop": "santas-grotto", "registry_id": "NP-000123", "quantity": 2}
```

### Registry request and response

As in `openapi-v1.yaml`: request `{registry_id, signal}`; response `{signal, result, issued_at, expires_at}`.

## Error Handling

| Condition | Result |
|---|---|
| Invalid JSON, unknown shop, bad Registry_ID, non-integer or out-of-range quantity | `bad_input`, no Registry call |
| Registry 404 | `unknown_citizen`, no receipt |
| Registry 400, 403, other non-5xx | `registry_error`, no receipt |
| Registry 401 | `registry_error`, body not parsed with Error schema, token cache entry dropped |
| Timeout or 5xx, retried once, still failing | `registry_unavailable`, no receipt |
| Wrong `signal`, missing or non-boolean `result`, missing `issued_at` or `expires_at` | `registry_error`, no receipt |
| `result` false | `refused`, no receipt |
| DynamoDB write fails | `internal_error`, never reported as allowed |
| Missing or invalid JWT | 401 from API Gateway |
| Unexpected exception | 500 `internal_error`, class name logged, no request data |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Hypothesis generates at least 100 examples per property (`@settings(max_examples=100)` or more), run by pytest, using a fake `RegistryClient`, an `InMemoryReceiptStore` and a capturing log sink. Terraform, CloudFront, Cognito and API Gateway configuration are covered by smoke checks (`terraform validate`, `terraform plan` review) and a deployed integration check, not property tests.

### Property 1: Allowed orders are priced and signalled from server config

For any shop in the configured set, any valid Registry_ID and any quantity within that shop's limit, when the Registry returns the correct signal with `result` true, the Registry is asked for exactly that shop's signal, the outcome is allowed, and the stored Receipt has the shop's configured item and unit price and `total = quantity × unit price`.

**Validates: Requirements 2.1, 2.2, 3.1, 3.2, 4.1**

### Property 2: Only allowed orders write receipts

For any valid order and any Registry behaviour (result false, wrong signal, missing or mistyped fields, 400, 401, 403, 404, 5xx or timeout after retry, or a receipt-store failure), the Receipts_Table is unchanged and the outcome is refused or error, never allowed. When `result` is false the outcome is refused; in every other failure the outcome is error.

**Validates: Requirements 2.3, 3.3, 5.1, 5.2, 5.4, 5.5, 6.3, 7.5, 14.8**

### Property 3: Invalid input never reaches the Registry

For any request body whose shop is not configured, whose Registry_ID does not match `^NP-[0-9]{6}$`, or whose quantity is not an integer or is outside 1..max for the shop, the outcome is a `bad_input` error, the Registry client receives zero calls, and nothing is stored.

**Validates: Requirements 2.4, 3.4, 4.3, 4.4, 4.5**

### Property 4: Client-supplied price and purchaser are ignored

For any valid order body with additional arbitrary `price`, `unit_price`, `total`, or `purchaser` fields, the outcome and stored Receipt are identical to those for the body without them, and the Receipt purchaser equals the `purchaser` argument taken from the JWT `sub`.

**Validates: Requirements 4.2, 7.4**

### Property 5: Registry status mapping

For any Registry HTTP status, the client and order logic map 404 to `unknown_citizen`, 401 (with any body, including `{"message": "Unauthorized"}`) to an error without parsing the body as the Error schema, other 4xx to an error, and 5xx or timeouts to `registry_unavailable` after exactly two attempts in total.

**Validates: Requirements 5.3, 5.4, 5.5, 6.2, 6.3**

### Property 6: Receipts contain only the order and signal evidence

For any allowed order and any Registry response containing extra arbitrary fields, the stored Receipt's attribute set is exactly {purchaser, order_id, shop, item, quantity, unit_price, total, created_at, signal, result, issued_at, expires_at}, and no attribute value contains the Registry_ID.

**Validates: Requirements 7.1, 7.2, 7.3, 11.5, 16.4**

### Property 7: Responses and logs never leak the Registry_ID or secrets

For any order (allowed, refused or error) with any valid Registry_ID, shop secret and access token, the serialized HTTP response body contains no Registry_ID for refused or error outcomes, and all captured log output, including logs from exceptions, contains none of the Registry_ID, client secret or access token.

**Validates: Requirements 8.1, 9.6, 11.5, 14.9**

### Property 8: Token cache reuse window

For any sequence of requests at arbitrary times with any token lifetime, a cached token for a shop is reused exactly when it has more than 60 seconds before expiry; otherwise a new token is requested. Each token request uses that shop's client credentials and the scope matching the shop's signal, and tokens are never shared across shops.

**Validates: Requirements 9.1, 9.3, 9.4, 9.5**

### Property 9: Mock Registry conforms to the contract

For any valid Registry_ID and either signal, the Mock_Registry response validates against the `SignalResponse` schema, echoes the requested signal (except for the designated wrong-signal ID), and has `expires_at` exactly one hour after `issued_at`.

**Validates: Requirements 10.2**

### Property 10: Receipt listing is scoped to the caller

For any set of stored Receipts across multiple purchasers and any caller `sub`, listing returns exactly the Receipts whose purchaser equals that `sub` and no others.

**Validates: Requirements 16.1**

### Property 11: Order response round trip

For any order outcome, serializing the response body to JSON and parsing it back yields an equal value, and the status and reason fields are drawn only from the documented sets.

**Validates: Requirements 11.4**

## Testing Strategy

**Property tests (Hypothesis with pytest, at least 100 examples each).** Each test carries the tag `Feature: north-pole-high-street, Property N: <title>` in its docstring. Properties 1 to 11 above, all running against fakes and the Mock_Registry with no network (Requirement 14.10). Registry HTTP behaviour (Properties 5 and 8) runs `HttpRegistryClient` and `TokenCache` against an injected fake `opener` and clock, and a fake that raises `TimeoutError` for timeouts. The Lambda is exercised in-process by calling `lambda_handler` with synthetic API Gateway v2 events. Property 9 validates mock responses with `jsonschema` against the `SignalResponse` schema from `openapi-v1.yaml`. Tests run with `pytest`.

**Unit and example tests** (`pytest`):

- Allowed sale for each shop; refused sale; unknown citizen; wrong signal; Registry 401 with `{"message": "Unauthorized"}`; Registry down with one retry and a 5 second timeout value asserted on the HTTP call.
- Mock selection: empty `REGISTRY_URL` uses the Mock_Registry, set value uses the HTTP client.
- Each mock behaviour by synthetic ID.
- Handler: extracts `sub` from the event claims, routes `GET` and `POST`, returns 401 without a `sub`, returns `bad_input` for invalid JSON, and the catch-all logs only the exception class name (a raised error whose message contains a Registry_ID leaves no trace in captured logs).
- Site JavaScript (`node --test` in `site/tests/`): `outcomeMessage` returns distinct text for refused, registry_unavailable, unknown_citizen, bad_input and generic error; the Registry_ID field is cleared after each outcome.
- Packaging: `terraform plan` shows the archive built from `src/` with handler `grotto.handler.lambda_handler`.

**Smoke and integration checks (no property tests).**

- `terraform fmt -check`, `terraform validate`, review of `terraform plan` for tags, region and absence of console-only resources.
- After apply: unauthenticated `GET /api/orders` returns 401; an authenticated `POST` against the mock returns allowed; the site bucket rejects direct public access; CloudFront `/api/*` forwards the `Authorization` header.
- After the Registry details arrive, one allowed and one refused order against the real Registry.
