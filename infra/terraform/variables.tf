variable "aws_region" {
  description = "Primary AWS region for serverless deployment."
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Short resource prefix."
  type        = string
  default     = "enterprise-rag"
}

variable "environment" {
  description = "Deployment environment label."
  type        = string
  default     = "prod"
}

variable "ssm_prefix" {
  description = "SSM Parameter Store prefix for external service secrets."
  type        = string
  default     = "/enterprise-rag/prod"
}

variable "alert_email" {
  description = "Email address for CloudWatch alarms and $1 AWS Budget alerts (empty skips subscription)."
  type        = string
  default     = ""
}

variable "github_repo" {
  description = "GitHub repository in 'owner/repo' format allowed to assume OIDC deploy role."
  type        = string
  default     = "Gowtham5611/Enterprise-AI-Assistant"
}

variable "lambda_builds_dir" {
  description = "Directory containing pre-built Lambda zip artifacts from scripts/build_lambda.sh."
  type        = string
  default     = "${path.module}/builds"
}

variable "create_oidc_provider" {
  description = "Set false if your AWS account already has an OIDC provider for token.actions.githubusercontent.com."
  type        = bool
  default     = true
}

variable "llm_backend" {
  description = "LLM provider flag (gemini | groq | openai)."
  type        = string
  default     = "gemini"
}

variable "embedding_backend" {
  description = "Embedding provider flag (gemini | openai)."
  type        = string
  default     = "gemini"
}
