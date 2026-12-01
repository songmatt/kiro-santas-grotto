# North Pole High Street: build board

To move a card, cut its line and paste it under another heading. Update the counts in the headings if you want them to stay accurate.

Step numbers follow the brief's "What to build". If time is short, cut styling and the receipts list (2, 3), not sign-in (1).

## To do (8)

- [ ] **1. Shopper sign-in.** Cognito user pool with managed login and the authorization code flow with PKCE (no secret in the browser). No self sign-up. Five synthetic shoppers (`shopper1@example.com` to `shopper5@example.com`) in Terraform, invitation emails suppressed.
- [ ] **2. The website.** Static site on a private S3 bucket behind CloudFront. Two shop journeys, clear messages for allowed, refused and error states. Should have: a "your receipts" list.
- [ ] **3. The Grotto API.** On CloudFront `/api/*`, so site and API share one origin. `POST /api/orders` places an order. Should have: `GET /api/orders` lists the signed-in shopper's receipts. Both behind a JWT authorizer. Purchaser is the token's `sub`.
- [ ] **4. Receipts in DynamoDB.** Order ID, purchaser, shop, item, quantity, unit price, total, time, and the evidence of the check (`signal`, `result`, `issued_at`, `expires_at`).
- [ ] **5. Call the Registry.** From the Lambda, server to server, with OAuth 2.0 client credentials. One client ID and secret per shop in Secrets Manager. Cache the token until shortly before it expires.
- [ ] **6. A mock Registry.** Inside the Lambda, matching the contract, used when no Registry URL is set.
- [ ] **7. Tests.** Allowed sale, refused sale, unknown citizen, bad input, a wrong signal in the answer, the Registry being down.
- [ ] **8. Terraform.** Everything you deploy.

## In progress (0)

## Done (0)
