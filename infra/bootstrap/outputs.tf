output "tfstate_bucket_name" {
  description = "S3 bucket name for Terraform remote state (set as GitHub variable TF_STATE_BUCKET)."
  value       = aws_s3_bucket.tfstate.id
}

output "github_deploy_role_arn" {
  description = "IAM Role ARN assumed by GitHub Actions OIDC (set as GitHub variable AWS_DEPLOY_ROLE_ARN)."
  value       = aws_iam_role.github_deploy.arn
}
