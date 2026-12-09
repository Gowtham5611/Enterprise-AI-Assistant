output "cloudfront_url" {
  description = "Primary HTTPS application URL (CloudFront frontend + /api/* backend)."
  value       = "https://${aws_cloudfront_distribution.cdn.domain_name}"
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution domain name (target for optional custom-domain CNAME/ALIAS)."
  value       = aws_cloudfront_distribution.cdn.domain_name
}

output "custom_domain_url" {
  description = "Custom HTTPS domain URL if custom_domain is configured."
  value       = var.custom_domain != "" ? "https://${var.custom_domain}" : ""
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID for cache invalidation in CI."
  value       = aws_cloudfront_distribution.cdn.id
}

output "s3_bucket_name" {
  description = "Private S3 bucket name hosting site/, uploads/, and reports/."
  value       = aws_s3_bucket.app.id
}

output "api_function_url" {
  description = "Direct Lambda Function URL behind CloudFront."
  value       = aws_lambda_function_url.api.function_url
}

output "ingest_queue_url" {
  description = "SQS queue URL for document ingestion."
  value       = aws_sqs_queue.ingest.url
}

output "report_queue_url" {
  description = "SQS queue URL for async report/agent jobs."
  value       = aws_sqs_queue.report.url
}

output "lambda_function_names" {
  description = "Names of all deployed Lambda functions."
  value = {
    api            = aws_lambda_function.api.function_name
    ingest_trigger = aws_lambda_function.ingest_trigger.function_name
    ingest_worker  = aws_lambda_function.ingest_worker.function_name
    report_worker  = aws_lambda_function.report_worker.function_name
  }
}
