# Receipts: only the order and the signal evidence. No registry ID, no citizen data.
resource "aws_dynamodb_table" "receipts" {
  name         = "${var.team}-receipts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "purchaser"
  range_key    = "order_id"

  attribute {
    name = "purchaser"
    type = "S"
  }

  attribute {
    name = "order_id"
    type = "S"
  }
}
