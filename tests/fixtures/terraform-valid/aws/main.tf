# Valid AWS Terraform - standalone fixture exceptions are documented inline
# Fixture for testing that clean code produces exit 0 from all hooks

terraform {
  required_version = ">= 1.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0.0"
    }
  }
}

provider "aws" {
  region = "eu-west-1"
}

# --- S3 Bucket ---

resource "aws_s3_bucket" "secure" {
  # checkov:skip=CKV_AWS_144:Standalone fixture has no second region or replication destination.
  bucket = "test-secure-bucket-fixture"

  tags = {
    Environment = "dev"
    Owner       = "security-team"
  }
}

resource "aws_s3_bucket_versioning" "secure" {
  bucket = aws_s3_bucket.secure.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "secure" {
  bucket = aws_s3_bucket.secure.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "secure" {
  bucket                  = aws_s3_bucket.secure.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_logging" "secure" {
  bucket        = aws_s3_bucket.secure.id
  target_bucket = aws_s3_bucket.secure.id
  target_prefix = "access-logs/"
}

resource "aws_s3_bucket_notification" "secure" {
  bucket      = aws_s3_bucket.secure.id
  eventbridge = true
}

resource "aws_s3_bucket_lifecycle_configuration" "secure" {
  bucket = aws_s3_bucket.secure.id
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

# --- Security Group (restricted) ---

resource "aws_security_group" "restricted" {
  # checkov:skip=CKV2_AWS_5:Standalone rule fixture deliberately has no compute attachment.
  name        = "test-restricted-sg"
  description = "Security group with restricted access"

  ingress {
    description = "HTTPS from internal"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/8"]
  }

  egress {
    description = "Allow outbound HTTPS to internal"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/8"]
  }

  tags = {
    Environment = "dev"
    Owner       = "security-team"
  }
}
