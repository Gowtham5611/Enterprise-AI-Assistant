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

variable "lambda_builds_dir" {
  description = "Directory containing pre-built Lambda zip artifacts from scripts/build_lambda.sh (defaults to <module>/builds)."
  type        = string
  default     = ""
}

variable "artifacts_bucket" {
  description = "Optional S3 bucket holding pre-uploaded Lambda zips under artifacts/ (avoids direct 50 MB upload cap)."
  type        = string
  default     = ""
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

variable "custom_domain" {
  description = "Optional custom HTTPS domain name (CNAME) for CloudFront."
  type        = string
  default     = ""

  validation {
    condition     = (var.custom_domain == "" && var.acm_certificate_arn == "") || (var.custom_domain != "" && var.acm_certificate_arn != "")
    error_message = "custom_domain and acm_certificate_arn must either both be set or both be empty."
  }
}

variable "acm_certificate_arn" {
  description = "Optional us-east-1 ACM certificate ARN for custom_domain."
  type        = string
  default     = ""

  validation {
    condition     = (var.custom_domain == "" && var.acm_certificate_arn == "") || (var.custom_domain != "" && var.acm_certificate_arn != "")
    error_message = "custom_domain and acm_certificate_arn must either both be set or both be empty."
  }
}
