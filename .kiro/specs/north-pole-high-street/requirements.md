# Requirements Document

## Introduction

The North Pole High Street has two shops: The Mulled Wine Stall (£4.50 per cup, up to 6 cups per order, over-18 customers only) and Santa's Grotto (£12 per visit, up to 4 visitors per booking, Nice List citizens only). Shoppers sign in, enter a registry ID, and buy or book. The High Street back end asks the North Pole Registry Signals API (contract: `openapi-v1.yaml`) a single yes/no question and acts on the answer. It stores a receipt only for allowed orders, and keeps only the signal evidence, never citizen data. All data is synthetic. All infrastructure is defined in Terraform.

## Glossary

- **High_Street**: The whole system built by this spec: website, Orders_API, Receipts_Table, Shopper_Pool and supporting infrastructure.
- **Website**: The static HTML, CSS and JavaScript site served from a private S3 bucket through CloudFront.
- **Orders_API**: The API Gateway HTTP API and Python 3.13 Lambda function served on `/api/*`.
- **Order_Handler**: The Lambda code that validates orders, calls the Registry and stores receipts.
- **Registry**: The North Pole Registry Signals API run by another team, as described in `openapi-v1.yaml`.
- **Mock_Registry**: An in-Lambda implementation of the Registry contract used when no Registry URL is configured.
- **Registry_Client**: The Order_Handler component that obtains access tokens and calls `POST /signals`.
- **Shopper**: A person who signs in to the Website.
- **Shopper_Pool**: The Amazon Cognito user pool for Shoppers.
- **Shop**: Either `mulled-wine-stall` or `santas-grotto`.
- **Registry_ID**: A citizen identifier matching `^NP-[0-9]{6}$`.
- **Signal**: The Registry question: `over_18` for the Mulled Wine Stall, `on_nice_list` for Santa's Grotto.
- **Signal_Evidence**: The Registry response fields `signal`, `result`, `issued_at` and `expires_at`.
- **Receipt**: A DynamoDB item for an allowed order containing order ID, purchaser, shop, item, quantity, unit price, total, time and Signal_Evidence.
- **Receipts_Table**: The DynamoDB table holding Receipts.
- **Purchaser**: The `sub` claim of the Shopper's JWT.
- **Allowed**: Outcome where the Registry returned `result` true for the correct Signal.
- **Refused**: Outcome where the Registry returned `result` false for the correct Signal.
- **Error_State**: Outcome where the order could not be decided (Registry unavailable, unknown citizen, invalid input or unexpected response), distinct from Refused.
- **Shop_Secret**: A per-shop OAuth client ID and secret held in AWS Secrets Manager.

## Requirements

### Requirement 1: Shopper Sign-In

**User Story:** As a Shopper, I want to sign in securely, so that only invited shoppers can use the High Street.

#### Acceptance Criteria

1. THE Shopper_Pool SHALL disable self sign-up.
2. THE Shopper_Pool SHALL provide the Cognito managed login page using the authorization code flow with PKCE and no client secret.
3. THE High_Street Terraform SHALL create five synthetic Shoppers, `shopper1@example.com` to `shopper5@example.com`, with invitation emails suppressed.
4. WHEN an unauthenticated visitor opens the Website, THE Website SHALL redirect the visitor to the Cognito managed login page.
5. WHEN a Shopper signs out, THE Website SHALL discard the stored tokens.
6. WHEN Terraform is applied, THE High_Street Terraform SHALL write a `config.js` file to the Website bucket containing the Cognito domain, app client ID and redirect URL.

### Requirement 2: Mulled Wine Orders

**User Story:** As a Shopper, I want to buy mulled wine, so that I can order a drink when I am over 18.

#### Acceptance Criteria

1. WHEN a Shopper submits an order with shop `mulled-wine-stall`, a Registry_ID and a quantity from 1 to 6, THE Order_Handler SHALL request the `over_18` Signal from the Registry.
2. WHEN the Registry returns `over_18` with `result` true, THE Order_Handler SHALL store a Receipt with unit price £4.50 and total equal to quantity multiplied by £4.50, and return an Allowed response.
3. WHEN the Registry returns `over_18` with `result` false, THE Order_Handler SHALL return a Refused response with a reason and store no Receipt.
4. IF the quantity is below 1 or above 6, THEN THE Order_Handler SHALL return a bad-input Error_State and make no Registry call.

### Requirement 3: Grotto Bookings

**User Story:** As a Shopper, I want to book a Grotto visit, so that I can see Santa when I am on the Nice List.

#### Acceptance Criteria

1. WHEN a Shopper submits an order with shop `santas-grotto`, a Registry_ID and a quantity from 1 to 4, THE Order_Handler SHALL request the `on_nice_list` Signal from the Registry.
2. WHEN the Registry returns `on_nice_list` with `result` true, THE Order_Handler SHALL store a Receipt with unit price £12.00 and total equal to quantity multiplied by £12.00, and return an Allowed response.
3. WHEN the Registry returns `on_nice_list` with `result` false, THE Order_Handler SHALL return a Refused response with a reason and store no Receipt.
4. IF the quantity is below 1 or above 4, THEN THE Order_Handler SHALL return a bad-input Error_State and make no Registry call.

### Requirement 4: Server-Side Prices and Limits

**User Story:** As a shop owner, I want prices, limits and signals decided on the server, so that shoppers cannot alter them.

#### Acceptance Criteria

1. THE Order_Handler SHALL determine item, unit price, maximum quantity and Signal from the Shop value using server-side configuration.
2. WHEN a request body contains a price field, THE Order_Handler SHALL ignore the price field.
3. IF the Shop value is not `mulled-wine-stall` or `santas-grotto`, THEN THE Order_Handler SHALL return a bad-input Error_State and make no Registry call.
4. IF the Registry_ID does not match `^NP-[0-9]{6}$`, THEN THE Order_Handler SHALL return a bad-input Error_State and make no Registry call.
5. IF the quantity is not an integer, THEN THE Order_Handler SHALL return a bad-input Error_State and make no Registry call.

### Requirement 5: Registry Response Validation

**User Story:** As a shop owner, I want responses from the Registry checked, so that a wrong answer never causes a sale.

#### Acceptance Criteria

1. IF the Registry response `signal` differs from the requested Signal, THEN THE Order_Handler SHALL return an Error_State and store no Receipt.
2. IF the Registry response lacks a boolean `result`, an `issued_at` or an `expires_at`, THEN THE Order_Handler SHALL return an Error_State and store no Receipt.
3. IF the Registry returns 404, THEN THE Order_Handler SHALL return an unknown-citizen Error_State and store no Receipt.
4. IF the Registry returns 400, 403 or a non-401 error status that is not 5xx, THEN THE Order_Handler SHALL return an Error_State and store no Receipt.
5. WHEN the Registry returns 401, THE Registry_Client SHALL treat the response as an authentication failure without parsing the body with the contract Error schema, and THE Order_Handler SHALL return an Error_State.

### Requirement 6: Registry Unavailability

**User Story:** As a Shopper, I want a clear message when the Registry is unavailable, so that I know the order was not refused.

#### Acceptance Criteria

1. THE Registry_Client SHALL apply a 5 second timeout to each Registry request.
2. IF a Registry request times out or returns a 5xx status, THEN THE Registry_Client SHALL retry the request once.
3. IF the retry also times out or returns a 5xx status, THEN THE Order_Handler SHALL return a registry-unavailable Error_State and store no Receipt.
4. WHEN the Order_Handler returns a registry-unavailable Error_State, THE Website SHALL show a message that is distinct from the Refused message.

### Requirement 7: Receipt Storage

**User Story:** As a shop owner, I want receipts stored for allowed orders only, so that records hold evidence and nothing about the citizen.

#### Acceptance Criteria

1. WHEN an order is Allowed, THE Order_Handler SHALL store one Receipt containing order ID, Purchaser, Shop, item, quantity, unit price, total, time and Signal_Evidence.
2. THE Order_Handler SHALL exclude the Registry_ID and any other citizen information from the Receipt.
3. THE Order_Handler SHALL store only the Signal_Evidence fields from the Registry response and discard other response fields.
4. THE Order_Handler SHALL take the Purchaser from the verified JWT `sub` claim and ignore any purchaser value in the request body.
5. IF the Receipt cannot be written, THEN THE Order_Handler SHALL return an Error_State and not report the order as Allowed.

### Requirement 8: Registry ID Privacy

**User Story:** As a privacy owner, I want the Registry_ID kept out of logs and screens, so that citizen identifiers are not retained.

#### Acceptance Criteria

1. THE Order_Handler SHALL exclude the Registry_ID from all log output, including error logs and exception messages.
2. WHEN an order attempt completes with any outcome, THE Website SHALL clear the Registry_ID input field.
3. THE Website SHALL exclude the Registry_ID from browser storage and URLs.

### Requirement 9: Registry Authentication

**User Story:** As a shop owner, I want the Order_Handler to authenticate to the Registry as each shop, so that the Registry identifies the retailer.

#### Acceptance Criteria

1. THE Registry_Client SHALL obtain access tokens from the Registry token URL using OAuth 2.0 client credentials with the Shop_Secret of the Shop being served.
2. THE High_Street Terraform SHALL store each Shop_Secret in Secrets Manager and read Registry URL, token URL and client IDs and secrets from a git-ignored `.tfvars` file.
3. WHILE a cached access token for a Shop has more than 60 seconds before expiry, THE Registry_Client SHALL reuse the cached token.
4. WHEN the cached access token for a Shop is missing or has 60 seconds or less before expiry, THE Registry_Client SHALL request a new access token.
5. THE Registry_Client SHALL request the scope matching the Signal for the Shop.
6. THE Order_Handler SHALL exclude Shop_Secret values and access tokens from log output.

### Requirement 10: Mock Registry

**User Story:** As a developer, I want a mock Registry, so that I can build before the real Registry is live.

#### Acceptance Criteria

1. WHILE no Registry URL is configured, THE Order_Handler SHALL use the Mock_Registry instead of calling the network.
2. THE Mock_Registry SHALL return responses conforming to the `SignalResponse` and `Error` schemas in `openapi-v1.yaml`, with `expires_at` equal to `issued_at` plus 1 hour.
3. THE Mock_Registry SHALL support allowed, refused, unknown citizen, wrong-signal, and unavailable behaviours using synthetic Registry_IDs.
4. WHERE a Registry URL is configured, THE Order_Handler SHALL call the Registry at that URL.

### Requirement 11: Orders API

**User Story:** As a Shopper, I want to place orders through the API, so that my purchase is decided and recorded.

#### Acceptance Criteria

1. THE Orders_API SHALL expose `POST /api/orders` accepting shop, registry ID and quantity.
2. THE Orders_API SHALL require a valid JWT from the Shopper_Pool on every route using an API Gateway JWT authorizer.
3. IF a request lacks a valid JWT, THEN THE Orders_API SHALL return 401.
4. WHEN an order is decided, THE Orders_API SHALL return a JSON body indicating Allowed, Refused or Error_State with a reason code.
5. THE Orders_API SHALL return Refused and Error_State responses without Registry_ID or other citizen data.

### Requirement 12: Website Outcomes

**User Story:** As a Shopper, I want a website with clear outcomes, so that I understand what happened to my order.

#### Acceptance Criteria

1. THE Website SHALL provide a Mulled Wine Stall journey and a Santa's Grotto journey, each collecting a Registry_ID and quantity.
2. WHEN an order is Allowed, THE Website SHALL show a confirmation including item, quantity and total.
3. WHEN an order is Refused, THE Website SHALL show a refusal message.
4. WHEN an order returns an Error_State, THE Website SHALL show an error message specific to the reason: bad input, unknown citizen, registry unavailable or other.
5. THE Website SHALL send only shop, Registry_ID and quantity in order requests.
6. THE Website SHALL be plain HTML, CSS and JavaScript requiring no build step.

### Requirement 13: Hosting and Routing

**User Story:** As a developer, I want a single-origin hosting setup, so that the site and API need no CORS.

#### Acceptance Criteria

1. THE Website bucket SHALL be private and readable only by CloudFront through origin access control.
2. THE CloudFront distribution SHALL serve the Website at the default path and route `/api/*` to the Orders_API.
3. THE CloudFront `/api/*` behaviour SHALL disable caching and use the `Managed-AllViewerExceptHostHeader` origin request policy so the `Authorization` header reaches the Orders_API.
4. THE CloudFront distribution SHALL allow all HTTP methods on `/api/*`.

### Requirement 14: Automated Tests

**User Story:** As a developer, I want automated tests of the order logic, so that I can trust the rules before deploying.

#### Acceptance Criteria

1. THE test suite SHALL cover an allowed sale for each Shop.
2. THE test suite SHALL cover a refused sale.
3. THE test suite SHALL cover an unknown citizen.
4. THE test suite SHALL cover bad input for Shop, Registry_ID and quantity.
5. THE test suite SHALL cover a Registry response with the wrong Signal.
6. THE test suite SHALL cover the Registry being unavailable, including one retry and a 5 second timeout.
7. THE test suite SHALL cover a Registry 401 with body `{"message": "Unauthorized"}`.
8. THE test suite SHALL verify that refused and error outcomes write nothing to the Receipts_Table.
9. THE test suite SHALL verify that log output excludes the Registry_ID.
10. THE test suite SHALL run against the Mock_Registry without network access.

### Requirement 15: Terraform and Compliance

**User Story:** As a developer, I want all resources in Terraform with consistent tags, so that deployment is repeatable and compliant.

#### Acceptance Criteria

1. THE High_Street Terraform SHALL define every deployed resource, with no console changes.
2. THE High_Street Terraform SHALL configure the AWS provider `default_tags` with `team` and `workshop` equal to `north-pole-20261201`.
3. THE High_Street Terraform SHALL deploy only to the region provided by the workshop account.
4. THE High_Street Terraform SHALL use local state.
5. THE High_Street SHALL use synthetic data only.
6. THE Lambda execution role SHALL grant only the permissions required to write and read Receipts, read the Shop_Secrets and write logs.

### Requirement 16: Receipts List

**User Story:** As a Shopper, I want to see my receipts, so that I can review my past purchases.

#### Acceptance Criteria

1. THE Orders_API SHALL expose `GET /api/orders` returning only Receipts whose Purchaser equals the JWT `sub` claim.
2. THE Website SHALL provide a "your receipts" page listing the signed-in Shopper's Receipts.
3. WHEN the Shopper has no Receipts, THE Website SHALL show an empty-state message.
4. THE Orders_API SHALL exclude Registry_ID and any citizen data from receipt responses, since none is stored.
