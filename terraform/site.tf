# Private S3 bucket for the static site. Only the CloudFront distribution can read it (OAC).

locals {
  site_dir = "${path.module}/../site"

  content_types = {
    html = "text/html; charset=utf-8"
    css  = "text/css; charset=utf-8"
    js   = "application/javascript; charset=utf-8"
    json = "application/json"
    svg  = "image/svg+xml"
    ico  = "image/x-icon"
    png  = "image/png"
  }

  # Top-level files only: site/tests/ is not uploaded. config.js is written by
  # its own resource (task 7.2), so it is excluded here.
  site_files = toset([
    for f in fileset(local.site_dir, "*") : f if f != "config.js"
  ])
}

locals {
  # The workshop account only allows creating buckets named flappy-kiro-*.
  site_bucket_prefix = "flappy-kiro-${var.team}-site-"
}

resource "aws_s3_bucket" "site" {
  bucket_prefix = local.site_bucket_prefix
  force_destroy = true

  lifecycle {
    precondition {
      condition     = length(local.site_bucket_prefix) <= 37
      error_message = "Bucket prefix is over 37 characters; use a team name of 19 characters or fewer."
    }
  }
}

resource "aws_s3_bucket_public_access_block" "site" {
  bucket = aws_s3_bucket.site.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "site" {
  bucket = aws_s3_bucket.site.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "${var.team}-high-street-site"
  description                       = "OAC for the High Street site bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_iam_policy_document" "site_bucket" {
  statement {
    sid       = "AllowCloudFrontRead"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.site.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "site" {
  bucket = aws_s3_bucket.site.id
  policy = data.aws_iam_policy_document.site_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.site]
}

resource "aws_s3_object" "site" {
  for_each = local.site_files

  bucket       = aws_s3_bucket.site.id
  key          = each.value
  source       = "${local.site_dir}/${each.value}"
  etag         = filemd5("${local.site_dir}/${each.value}")
  content_type = lookup(local.content_types, reverse(split(".", each.value))[0], "application/octet-stream")
}

# config.js: Cognito settings for the browser, written by Terraform (task 7.2).
resource "aws_s3_object" "config" {
  bucket       = aws_s3_bucket.site.id
  key          = "config.js"
  content_type = "application/javascript; charset=utf-8"
  content = "window.GROTTO_CONFIG = ${jsonencode({
    cognitoDomain = "https://${aws_cognito_user_pool_domain.shoppers.domain}.auth.${var.region}.amazoncognito.com"
    clientId      = aws_cognito_user_pool_client.site.id
    redirectUri   = "https://${aws_cloudfront_distribution.site.domain_name}/"
  })};\n"
}
