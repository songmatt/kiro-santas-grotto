# Implementation Plan: North Pole High Street

## Overview

Python 3.13 Lambda (`src/grotto/*.py`) using only the standard library (`urllib`, `json`, `re`) and `boto3` from the Lambda runtime. There is no build step. Tests use pytest and Hypothesis. The site is plain HTML/CSS/JS with `node --test` for site JavaScript, and the infrastructure is Terraform with local state. The order follows the architecture diagram: (1) order logic and tests against the mock, (2) Terraform for API, Lambda and receipts table, (3) site and CloudFront, (4) shopper sign-in, (5) switch to the real Registry, (6) receipts list last so it can be cut. Sign-in stays in the must-have path. If time is short, cut styling and task 10.

Req 14 example tests (2.4) are not marked optional because the brief requires them. Property tests and other extra tests are optional.

## Tasks

- [ ] 1. Project scaffolding and shared building blocks
  - [ ] 1.1 Create layout, shop config and safe logging
    - Create `requirements-dev.txt` (`pytest`, `hypothesis`, `jsonschema`) and `pytest.ini` (`testpaths = tests`, `pythonpath = src`)
    - Create the folders `src/grotto/`, `tests/`, `site/`, `site/tests/`, `terraform/`, with `src/grotto/__init__.py`
    - Add `.gitignore` entries for `__pycache__/`, `.pytest_cache/`, `.hypothesis/`, `.venv/`, `terraform.tfvars`, `*.tfstate*`, `.terraform/`
    - Write `src/grotto/shops.py` with frozen `ShopConfig`, `SHOPS` (`MappingProxyType`, integer pence, max quantity, signal, scope), `pounds()` and a lookup that checks `isinstance(shop, str)` before `SHOPS.get`
    - Write `src/grotto/logging_safe.py` with a JSON `logger` (`info`, `error`) over the standard `logging` module, an injectable sink, a fixed field set (`event`, `shop`, `outcome`, `reason`, `order_id`, `error`) and redaction of `NP-[0-9]{6}` in every string value
    - _Requirements: 4.1, 8.1, 9.6, 15.5_

- [ ] 2. Order logic against the mock Registry
  - [ ] 2.1 Implement Registry interface and Mock_Registry
    - `src/grotto/registry.py`: `RegistryClient` Protocol and `UnknownCitizen`, `RegistryUnavailable`, `RegistryError` exceptions
    - `src/grotto/mock_registry.py`: deterministic behaviour by synthetic ID (NP-000001 allowed, 000002 refused, 000404 unknown, 000999 wrong signal, 000503 unavailable, others allowed); `expires_at` = `issued_at` + 1 hour in UTC ISO 8601
    - _Requirements: 10.1, 10.2, 10.3_

  - [ ] 2.2 Implement receipts store
    - `src/grotto/receipts.py`: `ReceiptStore` Protocol, `build_receipt()` copying only the allowed attributes and Signal_Evidence fields, `DynamoReceiptStore` (boto3 `Table`, `put_item` with `attribute_not_exists(order_id)`, `list_for` by `query` on purchaser following `LastEvaluatedKey`, `ClientError` wrapped in a store error with no item data) and `InMemoryReceiptStore` for tests
    - Exclude Registry_ID and any other Registry response fields
    - _Requirements: 7.1, 7.2, 7.3, 7.5, 16.1, 16.4_

  - [ ] 2.3 Implement `place_order`
    - `src/grotto/orders.py`: `Allowed`, `Refused`, `Failed` dataclasses, `Deps` and `place_order(body, purchaser, deps)`
    - Validate shop, `re.fullmatch` of `^NP-[0-9]{6}$`, `type(q) is int` quantity within 1..max; request signal; validate response (signal match, `bool` result, string `issued_at`, `expires_at`); refused on false; build and store receipt on true
    - Ignore price, purchaser and other extra body fields; purchaser is an argument
    - Map registry exceptions and store failures to `Failed` reasons (`bad_input`, `unknown_citizen`, `registry_unavailable`, `registry_error`, `internal_error`) with no receipt
    - Never log or return the Registry_ID
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 7.4, 7.5, 8.1_

  - [ ] 2.4 Write example tests for the order logic (required by the brief)
    - `tests/test_orders.py` (pytest): allowed sale for each shop, refused sale, unknown citizen, bad shop, bad Registry_ID, bad quantity, wrong signal, Registry down (mock 503 ID)
    - Refused and error outcomes write nothing to the `InMemoryReceiptStore`
    - Captured log output never contains the Registry_ID
    - Tests run without network access
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.8, 14.9, 14.10_

  - [ ]* 2.5 Write property test for pricing and signals
    - File `tests/test_prop_pricing.py` (Hypothesis, at least 100 examples)
    - **Property 1: Allowed orders are priced and signalled from server config**
    - **Validates: Requirements 2.1, 2.2, 3.1, 3.2, 4.1**

  - [ ]* 2.6 Write property test for receipts written only when allowed
    - File `tests/test_prop_no_receipt.py`
    - **Property 2: Only allowed orders write receipts**
    - **Validates: Requirements 2.3, 3.3, 5.1, 5.2, 5.4, 5.5, 6.3, 7.5, 14.8**

  - [ ]* 2.7 Write property test for invalid input
    - File `tests/test_prop_bad_input.py`
    - **Property 3: Invalid input never reaches the Registry**
    - **Validates: Requirements 2.4, 3.4, 4.3, 4.4, 4.5**

  - [ ]* 2.8 Write property test for ignored client fields
    - File `tests/test_prop_ignored_fields.py`
    - **Property 4: Client-supplied price and purchaser are ignored**
    - **Validates: Requirements 4.2, 7.4**

  - [ ]* 2.9 Write property test for receipt contents
    - File `tests/test_prop_receipt_contents.py`
    - **Property 6: Receipts contain only the order and signal evidence**
    - **Validates: Requirements 7.1, 7.2, 7.3, 11.5, 16.4**

  - [ ]* 2.10 Write property test for no leaks
    - File `tests/test_prop_no_leaks.py`
    - **Property 7: Responses and logs never leak the Registry_ID or secrets**
    - **Validates: Requirements 8.1, 9.6, 11.5, 14.9**

  - [ ]* 2.11 Write property test for the mock contract
    - File `tests/test_prop_mock_registry.py` (validates against the `SignalResponse` schema from `openapi-v1.yaml` with `jsonschema`)
    - **Property 9: Mock Registry conforms to the contract**
    - **Validates: Requirements 10.2**

  - [ ]* 2.12 Write property test for response round trip
    - File `tests/test_prop_round_trip.py`
    - **Property 11: Order response round trip**
    - **Validates: Requirements 11.4**

- [ ] 3. Lambda handler for orders
  - [ ] 3.1 Implement `lambda_handler`, dependency wiring and HTTP mapping
    - `src/grotto/handler.py`: plain `lambda_handler(event, context)` for API Gateway HTTP API payload format 2.0; read `sub` from `requestContext.authorizer.jwt.claims.sub` (401 if absent); route on `routeKey` (`POST /api/orders`; `GET /api/orders` is added in task 10); unknown route returns 404
    - `_parse_body` decodes base64 when `isBase64Encoded`, rejects bodies over 10 KB and turns invalid JSON into a value that makes `place_order` return `bad_input`
    - `to_http(outcome)` maps outcomes to the HTTP table in the design; the catch-all handler logs only the exception class name (no message, traceback or `exc_info`) and returns 500 `internal_error`
    - `_get_deps()` builds dependencies once per container from environment variables, selecting `MockRegistry` when `REGISTRY_URL` is empty and leaving a clear hook for the HTTP client (wired in task 9)
    - Never log the event, body, headers or query string; no `print` calls
    - _Requirements: 7.4, 10.1, 10.4, 11.1, 11.3, 11.4, 11.5_

  - [ ]* 3.2 Write handler unit tests
    - `tests/test_handler.py` (synthetic API Gateway v2 events): extracts `sub` from claims, returns 401 without claims, returns `bad_input` for invalid JSON, selects the mock when `REGISTRY_URL` is empty, and a raised error whose message contains a Registry_ID leaves no trace in captured logs
    - _Requirements: 10.1, 11.1, 11.3, 8.1_

- [ ] 4. Checkpoint - order logic complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Terraform for API, Lambda and receipts table
  - [x] 5.1 Write provider, variables and DynamoDB table
    - `providers.tf`: AWS provider with `default_tags` (`team`, `workshop = "north-pole-20261201"`), region from variable, local backend
    - `variables.tf`: `region`, `team`, `registry_url`, `registry_token_url`, per-shop client ID and secret (sensitive)
    - `dynamodb.tf`: `receipts` table, on-demand, keys `purchaser` and `order_id`
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 7.1_

  - [x] 5.2 Write Lambda and IAM role
    - `lambda.tf`: `runtime = "python3.13"`, `handler = "grotto.handler.lambda_handler"`, `data "archive_file"` zipping the `src/` directory (`source_dir`, excluding `__pycache__`) with `source_code_hash` from the archive, env `RECEIPTS_TABLE` and empty `REGISTRY_URL`
    - Least privilege role: `dynamodb:PutItem` and `Query` on the table, CloudWatch Logs write
    - _Requirements: 15.1, 15.6, 10.1_

  - [x] 5.3 Write HTTP API
    - `apigw.tf`: HTTP API (payload format 2.0), Lambda integration, routes `POST /api/orders` and `GET /api/orders`, auto-deploy stage
    - Authorizer is added in task 7; the handler already returns 401 without a `sub` claim, so the routes are safe in the meantime
    - _Requirements: 11.1, 15.1_

  - [x]* 5.4 Validate Terraform
    - Run `terraform fmt -check` and `terraform validate`, fix any findings
    - _Requirements: 15.1, 15.2_

- [ ] 6. Website and CloudFront
  - [ ] 6.1 Build the static site
    - `site/index.html`, `styles.css`, `app.js`: two shop forms (Registry_ID, quantity) sending only `{shop, registry_id, quantity}` to `/api/orders`
    - Pure `outcomeMessage(response)` with distinct text for allowed (item, quantity, total), refused, bad input, unknown citizen, registry unavailable ("not refused, try again") and other errors
    - Clear the Registry_ID field after every attempt; never put it in URLs or storage
    - Use a `getToken()` hook that returns nothing until task 7
    - Use relative paths for assets and scripts; no build step
    - _Requirements: 6.4, 8.2, 8.3, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_

  - [ ]* 6.2 Write JS tests for `outcomeMessage` and field clearing
    - Files in `site/tests/` run with `node --test`; assert distinct messages and the cleared Registry_ID input
    - _Requirements: 6.4, 8.2, 12.4_

  - [ ] 6.3 Write S3 and CloudFront Terraform
    - `site.tf`: private bucket with public access blocked, OAC, bucket policy for the distribution, `aws_s3_object` for each site file
    - `cloudfront.tf`: default behaviour to S3; `/api/*` ordered behaviour to the HTTP API origin with all methods, `Managed-CachingDisabled`, `Managed-AllViewerExceptHostHeader`
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 15.1_

- [ ] 7. Shopper sign-in
  - [ ] 7.1 Write Cognito Terraform
    - `cognito.tf`: user pool with `allow_admin_create_user_only = true`, managed login domain, public app client (no secret, authorization code flow, PKCE, callback and logout URLs from the CloudFront domain), five `aws_cognito_user` resources `shopper1@example.com` to `shopper5@example.com` with `message_action = "SUPPRESS"`
    - _Requirements: 1.1, 1.2, 1.3, 15.5_

  - [ ] 7.2 Attach JWT authorizer and write `config.js`
    - `apigw.tf`: JWT authorizer (issuer = user pool, audience = app client) on both routes
    - `site.tf`: `config.js` object with Cognito domain, client ID and redirect URL
    - _Requirements: 1.6, 11.2, 11.3_

  - [ ] 7.3 Implement browser sign-in
    - `site/auth.js`: PKCE (verifier, S256 challenge, state), redirect to `/oauth2/authorize`, code exchange at `/oauth2/token`, tokens in `sessionStorage`, redirect to login when no valid token, sign-out clears tokens and calls `/logout`
    - Wire `getToken()` in `app.js` to send `Authorization: Bearer`
    - _Requirements: 1.2, 1.4, 1.5_

- [ ] 8. Checkpoint - deployable site with sign-in
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Switch to the real Registry
  - [ ] 9.1 Implement token cache
    - `src/grotto/tokens.py`: module-level per-shop `TokenCache`, reuse while more than 60 seconds remain, otherwise client-credentials request (`grant_type=client_credentials`, shop scope, HTTP Basic auth, `urllib.request.urlopen(..., timeout=5)`) with injected opener, secret reader and clock; `discard(shop)` drops a cached token
    - Read Shop_Secrets once per container with boto3 `secretsmanager.get_secret_value`
    - _Requirements: 9.1, 9.3, 9.4, 9.5, 9.6_

  - [ ] 9.2 Implement `HttpRegistryClient`
    - In `src/grotto/registry.py`: `POST {registry_url}/signals` with `urllib.request.urlopen(request, timeout=5)` through an injected `opener`; one retry on `TimeoutError`, `socket.timeout`, `URLError` without status or 5xx, then `RegistryUnavailable`; 404 to `UnknownCitizen`; 401 to `RegistryError` without reading or parsing the body, dropping the cached token; other non-5xx statuses, invalid JSON and non-object bodies to `RegistryError`
    - Raise exceptions with fixed messages and `from None`, so messages never include the Registry_ID, token or secret
    - _Requirements: 5.3, 5.4, 5.5, 6.1, 6.2, 6.3_

  - [ ] 9.3 Write secrets and Lambda configuration Terraform
    - `secrets.tf`: one Secrets Manager secret per shop
    - `lambda.tf`: pass `REGISTRY_URL`, token URL and secret ARNs; add `secretsmanager:GetSecretValue` on the two secrets only
    - Values come from a git-ignored `terraform.tfvars`; an empty `registry_url` keeps the mock
    - _Requirements: 9.2, 15.6, 10.4_

  - [ ] 9.4 Wire the HTTP client into the handler
    - In `_get_deps()` in `src/grotto/handler.py`, build `HttpRegistryClient` with the `TokenCache` when `REGISTRY_URL` is set
    - _Requirements: 10.4, 9.1_

  - [ ]* 9.5 Write HTTP client unit tests
    - `tests/test_http_registry.py` with an injected fake opener and clock: 401 with `{"message": "Unauthorized"}`, 5xx then success, 5xx twice, `TimeoutError` then retry, and the 5 second timeout value asserted on the call
    - _Requirements: 14.6, 14.7, 6.1, 6.2_

  - [ ]* 9.6 Write property test for status mapping
    - File `tests/test_prop_status_mapping.py`
    - **Property 5: Registry status mapping**
    - **Validates: Requirements 5.3, 5.4, 5.5, 6.2, 6.3**

  - [ ]* 9.7 Write property test for token cache
    - File `tests/test_prop_token_cache.py`
    - **Property 8: Token cache reuse window**
    - **Validates: Requirements 9.1, 9.3, 9.4, 9.5**

- [ ] 10. Receipts list (cut first if time is short)
  - [ ] 10.1 Implement `GET /api/orders`
    - In `src/grotto/handler.py`: route `GET /api/orders` returns `{"receipts": [...]}` from `deps.store.list_for(sub)` with `purchaser` removed (`to_public_receipt`)
    - _Requirements: 16.1, 16.4_

  - [ ] 10.2 Build the receipts page
    - `site/receipts.html` and `receipts.js`: call `GET /api/orders` with the bearer token, list receipts, show an empty-state message, link from the main page
    - Add the new files to `site.tf` objects
    - _Requirements: 16.2, 16.3_

  - [ ]* 10.3 Write property test for receipt listing
    - File `tests/test_prop_listing.py`
    - **Property 10: Receipt listing is scoped to the caller**
    - **Validates: Requirements 16.1**

- [ ] 11. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Task 2.4 is not optional because the brief requires automated tests of the order logic
- Property tests are in separate files so they can run in parallel
- Terraform zips `src/` directly, so there is no build step before `terraform apply`
- `terraform apply` is run by one person per team and is not part of these tasks
- Task 10 can be cut without affecting sign-in or orders

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["2.3"] },
    { "id": 3, "tasks": ["2.4", "2.5", "2.6", "2.7", "2.8", "2.9", "2.10", "2.11", "2.12", "3.1"] },
    { "id": 4, "tasks": ["3.2"] },
    { "id": 5, "tasks": ["4"] },
    { "id": 6, "tasks": ["5.1", "6.1"] },
    { "id": 7, "tasks": ["5.2", "6.2"] },
    { "id": 8, "tasks": ["5.3"] },
    { "id": 9, "tasks": ["6.3"] },
    { "id": 10, "tasks": ["5.4", "7.1"] },
    { "id": 11, "tasks": ["7.2", "7.3"] },
    { "id": 12, "tasks": ["8"] },
    { "id": 13, "tasks": ["9.1", "9.2", "9.3"] },
    { "id": 14, "tasks": ["9.4", "9.5", "9.6", "9.7"] },
    { "id": 15, "tasks": ["10.1", "10.2", "10.3"] },
    { "id": 16, "tasks": ["11"] }
  ]
}
```
