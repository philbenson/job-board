terraform {
  required_version = "~> 1.17.3"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
  }

  # The bucket's name holds the account's number, so the bucket and the region
  # are given to `terraform init` instead of being written here.
  backend "s3" {
    key          = "app/terraform.tfstate"
    encrypt      = true
    use_lockfile = true # S3's own lock file, so no second service holds the lock
  }
}

provider "aws" {
  region = var.aws_region
}
