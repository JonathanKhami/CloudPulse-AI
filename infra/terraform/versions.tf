terraform {
  required_version = ">= 1.12.2, < 2.0"
  required_providers {
    awscc = {
      source  = "hashicorp/awscc"
      version = "1.112.0"
    }
  }
}

provider "awscc" {
  region = var.region
}
