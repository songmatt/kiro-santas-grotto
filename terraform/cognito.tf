data "aws_caller_identity" "current" {}

resource "aws_cognito_user_pool" "shoppers" {
  name                     = "${var.team}-grotto-shoppers"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  admin_create_user_config {
    allow_admin_create_user_only = true
  }
}

resource "aws_cognito_user_pool_domain" "shoppers" {
  domain       = "${var.team}-grotto-${data.aws_caller_identity.current.account_id}"
  user_pool_id = aws_cognito_user_pool.shoppers.id
}

resource "aws_cognito_user_pool_client" "site" {
  name                                 = "${var.team}-grotto-site"
  user_pool_id                         = aws_cognito_user_pool.shoppers.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["https://${aws_cloudfront_distribution.site.domain_name}/"]
  logout_urls                          = ["https://${aws_cloudfront_distribution.site.domain_name}/"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH"]
}

resource "aws_cognito_user" "shopper" {
  count          = 5
  user_pool_id   = aws_cognito_user_pool.shoppers.id
  username       = "shopper${count.index + 1}@example.com"
  message_action = "SUPPRESS"
  password       = var.shopper_password

  attributes = {
    email          = "shopper${count.index + 1}@example.com"
    email_verified = "true"
  }
}
