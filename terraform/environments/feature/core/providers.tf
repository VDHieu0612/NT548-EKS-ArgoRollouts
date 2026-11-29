terraform {
  required_version = ">= 1.9, < 2.0"
  backend "local" {
    path = "feature-core.tfstate"
  }
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.aws_account_id]
}
