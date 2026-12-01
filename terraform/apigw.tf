# HTTP API behind CloudFront /api/*. Both routes sit behind the shopper-pool JWT
# authorizer; the handler also returns 401 when the `sub` claim is missing.
resource "aws_apigatewayv2_api" "grotto" {
  name          = "${var.team}-grotto-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "grotto" {
  api_id                 = aws_apigatewayv2_api.grotto.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.grotto.invoke_arn
  integration_method     = "POST"
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_authorizer" "shoppers" {
  api_id           = aws_apigatewayv2_api.grotto.id
  name             = "shopper-pool"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = "https://${aws_cognito_user_pool.shoppers.endpoint}"
    audience = [aws_cognito_user_pool_client.site.id]
  }
}

resource "aws_apigatewayv2_route" "post_orders" {
  api_id             = aws_apigatewayv2_api.grotto.id
  route_key          = "POST /api/orders"
  target             = "integrations/${aws_apigatewayv2_integration.grotto.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.shoppers.id
}

resource "aws_apigatewayv2_route" "get_orders" {
  api_id             = aws_apigatewayv2_api.grotto.id
  route_key          = "GET /api/orders"
  target             = "integrations/${aws_apigatewayv2_integration.grotto.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.shoppers.id
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.grotto.id
  name        = "$default"
  auto_deploy = true
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowHttpApiInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.grotto.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.grotto.execution_arn}/*/*"
}
