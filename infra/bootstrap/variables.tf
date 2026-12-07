variable "aws_region" {
  description = "Primary AWS region for remote state bucket and IAM deployment role."
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Project resource name prefix."
  type        = string
  default     = "enterprise-rag"
}

variable "environment" {
  description = "Target deployment environment."
  type        = string
  default     = "prod"
}

variable "github_repo" {
  description = "GitHub repository in 'owner/repo' format trusted by OIDC."
  type        = string
  default     = "Gowtham5611/Enterprise-AI-Assistant"
}

variable "create_oidc_provider" {
  description = "Set false if your AWS account already defines the GitHub OIDC provider."
  type        = bool
  default     = true
}
