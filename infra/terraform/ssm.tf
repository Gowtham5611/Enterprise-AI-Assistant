# Parameter Store non-secret runtime parameters only.
# Secret parameters (database_url, jwt_secret_key, gemini_api_key, groq_api_key,
# openai_api_key, qdrant_url, qdrant_api_key, langfuse_*) are provisioned directly
# via AWS CLI/Console prior to deployment so Terraform never overwrites or conflicts with them.

resource "aws_ssm_parameter" "cors_origins" {
  name        = "${var.ssm_prefix}/cors_origins"
  description = "Allowed CORS origins JSON/CSV list for API responses."
  type        = "String"
  tier        = "Standard"
  value = (
    var.custom_domain != ""
    ? "https://${aws_cloudfront_distribution.cdn.domain_name},https://${var.custom_domain}"
    : "https://${aws_cloudfront_distribution.cdn.domain_name}"
  )

  lifecycle {
    ignore_changes = [value]
  }
}
