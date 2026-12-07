terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }

  # Initialized via -backend-config values pointing to the bootstrap state bucket.
  backend "s3" {
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Tier        = "serverless"
    }
  }
}

# AWS/Billing metrics (EstimatedCharges) are published in us-east-1.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
}
