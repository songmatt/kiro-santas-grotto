# The src/ directory is zipped as-is: no build step before `terraform apply`.
data "archive_file" "grotto" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/.build/grotto.zip"
  excludes    = ["**/__pycache__/**", "**/*.pyc"]
}

locals {
  function_name = "${var.team}-grotto-orders"
}

resource "aws_cloudwatch_log_group" "grotto" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "grotto" {
  name               = "${local.function_name}-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "grotto" {
  statement {
    sid       = "ReceiptsReadWrite"
    effect    = "Allow"
    actions   = ["dynamodb:PutItem", "dynamodb:Query"]
    resources = [aws_dynamodb_table.receipts.arn]
  }

  statement {
    sid       = "WriteLogs"
    effect    = "Allow"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.grotto.arn}:*"]
  }
}

resource "aws_iam_role_policy" "grotto" {
  name   = "${local.function_name}-policy"
  role   = aws_iam_role.grotto.id
  policy = data.aws_iam_policy_document.grotto.json
}

resource "aws_lambda_function" "grotto" {
  function_name = local.function_name
  role          = aws_iam_role.grotto.arn
  runtime       = "python3.13"
  handler       = "grotto.handler.lambda_handler"
  memory_size   = 256
  # Two Registry attempts at 5 s each, plus token fetches, stay under this.
  timeout = 25

  filename         = data.archive_file.grotto.output_path
  source_code_hash = data.archive_file.grotto.output_base64sha256

  environment {
    variables = {
      RECEIPTS_TABLE = aws_dynamodb_table.receipts.name
      REGISTRY_URL   = "" # empty keeps the mock Registry (real value wired in task 9.3)
    }
  }

  depends_on = [aws_cloudwatch_log_group.grotto, aws_iam_role_policy.grotto]
}
