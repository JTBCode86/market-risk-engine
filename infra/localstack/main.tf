terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "use_localstack" {
  type    = bool
  default = true
}

provider "aws" {
  region                      = "sa-east-1"
  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  skip_requesting_account_id  = var.use_localstack
  s3_use_path_style           = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [1] : []
    content {
      s3             = "http://localhost:4566"
      sqs            = "http://localhost:4566"
      secretsmanager = "http://localhost:4566"
    }
  }
}

resource "aws_s3_bucket" "market_data" {
  bucket = "mre-market-data"
}

resource "aws_s3_bucket" "portfolios" {
  bucket = "mre-portfolios"
}

# no LocalStack, o docker compose ja cria este bucket a cada inicio
resource "aws_s3_bucket" "reports" {
  count  = var.use_localstack ? 0 : 1
  bucket = "mre-reports"
}

# as duas filas dos relatorios tambem vem do docker compose no LocalStack
resource "aws_sqs_queue" "report_failed" {
  count = var.use_localstack ? 0 : 1
  name  = "mre-report-failed"
}

resource "aws_sqs_queue" "report_requests" {
  count                      = var.use_localstack ? 0 : 1
  name                       = "mre-report-requests"
  visibility_timeout_seconds = 180
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.report_failed[0].arn
    maxReceiveCount     = 3
  })
}

resource "aws_secretsmanager_secret" "market_data_api" {
  name = "mre/market-data-api-key"
}
