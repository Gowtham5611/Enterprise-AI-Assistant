# Parameter Store (Standard SecureString using the default AWS KMS key).
# Values below are placeholders ignored after creation; set real values via AWS CLI / Console.

locals {
  ssm_param_names = [
    "database_url",
    "jwt_secret_key",
    "gemini_api_key",
    "groq_api_key",
    "openai_api_key",
    "qdrant_url",
    "qdrant_api_key",
    "langfuse_public_key",
    "langfuse_secret_key",
    "cors_origins",
  ]
}

resource "aws_ssm_parameter" "secrets" {
  for_each = toset(local.ssm_param_names)

  name        = "${var.ssm_prefix}/${each.key}"
  description = "External service secret placeholder for ${each.key} (set manually)."
  type        = "SecureString"
  tier        = "Standard"
  value       = "REPLACE_ME_IN_AWS_CONSOLE_OR_CLI"

  lifecycle {
    ignore_changes = [value]
  }
}
