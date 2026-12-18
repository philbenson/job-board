# Holds the app root's state. This root's own state stays on the owner's machine,
# with a copy in the same bucket, since a root cannot keep its state in a bucket
# it has yet to create.
resource "aws_s3_bucket" "state" {
  # A bucket's name is shared by every AWS account, so the account's number is
  # part of it.
  bucket = "${local.name}-terraform-state-${local.account_id}"
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket = aws_s3_bucket.state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
