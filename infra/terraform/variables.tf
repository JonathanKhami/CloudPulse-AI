variable "region" {
  type        = string
  default     = "us-east-1"
  description = "AWS commercial region for the entire stack."
  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.region))
    error_message = "Use a commercial AWS region such as us-east-1."
  }
}

variable "ami_id" {
  description = "Reviewed Amazon Linux 2023 standard x86_64 AMI from the selected region."
  type        = string
  validation {
    condition     = can(regex("^ami-[0-9a-f]{17}$", var.ami_id))
    error_message = "Supply the reviewed regional AL2023 AMI ID."
  }
}

variable "repository" {
  description = "GitHub owner/repository authorized for the protected production environment."
  type        = string
  default     = "JonathanKhami/CloudPulse-AI"
  validation {
    condition     = can(regex("^[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+$", var.repository))
    error_message = "Use owner/repository with no wildcards."
  }
}

variable "github_provider_arn" {
  type        = string
  description = "Existing GitHub OIDC identity provider in the target account."
  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:oidc-provider/token[.]actions[.]githubusercontent[.]com$", var.github_provider_arn))
    error_message = "Use the exact token.actions.githubusercontent.com provider ARN."
  }
}
