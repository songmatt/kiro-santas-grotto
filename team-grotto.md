# Brief: North Pole High Street

Use this brief to create a Kiro spec (requirements, then design, then tasks). The Registry's API contract is in `contract/openapi.yaml`. Treat it as the source of truth for what the Registry sends and returns.

## Context

The North Pole High Street has two shops:

- **The Mulled Wine Stall** sells mulled wine at £4.50 a cup, up to 6 cups per order. It must confirm the customer is over 18.
- **Santa's Grotto** takes bookings at £12 a visit, up to 4 visitors per booking. It only takes bookings from citizens on the Nice List.

The shops can't see citizens' records. They ask the North Pole Registry's Signals API a single yes/no question and act on the answer. The Registry is built by the other team in a separate AWS account.

All data is synthetic. Every shopper and citizen is fictional.

## Actors

- **Shopper:** signs in to the High Street, enters a registry ID, and buys mulled wine or books a Grotto visit.
- **Shop:** the High Street's back end, which calls the Registry as `mulled-wine-stall` or `santas-grotto`.

## What to build

1. **Shopper sign-in.** An Amazon Cognito user pool for shoppers, with Cognito's managed login page and the authorization code flow with PKCE (no client secret in the browser). No self sign-up. Create five synthetic shoppers in Terraform (`shopper1@example.com` to `shopper5@example.com`), with invitation emails suppressed.
2. **The website.** A static site on a private S3 bucket behind CloudFront with origin access control. It has the two shop journeys and, as a should have, a "your receipts" list for the signed-in shopper. Clear messages for allowed, refused and error states.
3. **The Grotto API**, served by CloudFront on `/api/*` so the site and API share one origin and need no CORS:
   - `POST /api/orders`: takes the shop, registry ID and quantity. Asks the Registry for the right signal (`over_18` for the stall, `on_nice_list` for the Grotto). If allowed, stores a receipt. Returns allowed or refused with a reason.
   - `GET /api/orders` (should have): returns the signed-in shopper's receipts, for a "your receipts" list on the site.
   - Both routes use a JWT authorizer for the shopper user pool. The purchaser is the token's `sub`.
4. **Receipts** in DynamoDB: order ID, purchaser, shop, item, quantity, unit price, total, time, and the evidence of the check (the Registry's `signal`, `result`, `issued_at` and `expires_at`).
5. **Calling the Registry** from the Lambda, server to server, using OAuth 2.0 client credentials. Each shop has its own client ID and secret, held in Secrets Manager. Cache the access token until shortly before it expires.
6. **A mock Registry** inside the Lambda, matching the contract, used when no Registry URL is configured. Build against it until Team Registry's API is live.
7. **Automated tests** for the order logic, covering at least: allowed sale, refused sale, unknown citizen, bad input, a wrong signal in the answer, and the Registry being down.
8. **Terraform** for every deployed resource.

## Rules

- Never store the registry ID or anything about the citizen beyond the signal evidence. Clear the registry ID from the screen after each attempt.
- Prices and limits live on the server. The browser never sends a price.
- Refused orders store nothing.
- Never write the registry ID to logs.
- Tag all resources with `team` and `workshop=north-pole-20261201` using the Terraform AWS provider `default_tags`.
- Deploy only to the workshop account's region.
- No console changes.

## Decided already

- **Stack:** S3, CloudFront, Cognito, API Gateway HTTP API, AWS Lambda (Python 3.13), DynamoDB, Secrets Manager, Terraform with local state, plain HTML, CSS and JavaScript (no build step). One person per team runs `terraform apply`.
- **Site configuration:** Terraform writes a `config.js` into the bucket with the Cognito domain, app client ID and redirect URL.
- **CloudFront `/api/*` behaviour:** caching disabled and the `Managed-AllViewerExceptHostHeader` origin request policy, so the `Authorization` header reaches the API.
- **Registry details** (API URL, token URL, client IDs and secrets) arrive from Team Registry as soon as they're ready, and by the 15:15 checkpoint at the latest. Pass them to Terraform in a git-ignored `.tfvars` file.

## Out of scope

Payments, CI/CD pipelines, multiple environments, custom domains, WAF, VPCs, self sign-up, linking the signed-in shopper to the citizen (a shopper can enter any registry ID), and any page that shows citizen data.

## Guidance for the spec

- Keep the task list to an MVP of about 12 tasks or fewer.
- Build in this order:
  1. Order logic and tests against the mock.
  2. Terraform for the API, Lambda and receipts table.
  3. The site and CloudFront.
  4. Shopper sign-in.
  5. Switch to the real Registry.
- Shopper sign-in is part of the must-have. If time is short, cut styling and the receipts list, not sign-in.
- A 401 from the Registry has API Gateway's body, `{"message": "Unauthorized"}`, not the contract's `{error, message}` shape. Don't parse it with the error schema.
