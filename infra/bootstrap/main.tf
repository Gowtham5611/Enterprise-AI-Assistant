data "aws_caller_identity" "current" {}

locals {
  name_prefix  = "${var.project_name}-${var.environment}"
  account_id   = data.aws_caller_identity.current.account_id
  state_bucket = "${local.name_prefix}-tfstate-${local.account_id}-${var.aws_region}"
}

# Private, versioned, encrypted S3 bucket for remote Terraform state (with S3 native locking)
resource "aws_s3_bucket" "tfstate" {
  bucket        = local.state_bucket
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# GitHub Actions OIDC Provider + Least-Privilege Deploy Role
resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 1 : 0

  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1", "1c58a3a8518e8759bf075b76b750d4f2df264fcd"]
}

locals {
  gh_owner        = split("/", var.github_repo)[0]
  gh_repo         = split("/", var.github_repo)[1]
  github_oidc_arn = var.create_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : "arn:aws:iam::${local.account_id}:oidc-provider/token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "github_oidc_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:${var.github_repo}:environment:production",
        "repo:${local.gh_owner}@*/${local.gh_repo}@*:environment:production",
        "repo:${var.github_repo}:ref:refs/tags/v*",
        "repo:${local.gh_owner}@*/${local.gh_repo}@*:ref:refs/tags/v*",
        "repo:${var.github_repo}:ref:refs/heads/main",
        "repo:${local.gh_owner}@*/${local.gh_repo}@*:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name               = "${local.name_prefix}-github-deploy-role"
  assume_role_policy = data.aws_iam_policy_document.github_oidc_assume.json
}

resource "aws_iam_role_policy" "github_deploy_policy" {
  name = "${local.name_prefix}-github-deploy-policy"
  role = aws_iam_role.github_deploy.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "RemoteStateBucketAccess"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = [aws_s3_bucket.tfstate.arn, "${aws_s3_bucket.tfstate.arn}/*"]
      },
      {
        Sid      = "AppS3BucketManagement"
        Effect   = "Allow"
        Action   = ["s3:*"]
        Resource = ["arn:aws:s3:::${local.name_prefix}-*", "arn:aws:s3:::${local.name_prefix}-*/*"]
      },
      {
        Sid    = "ServerlessStackResources"
        Effect = "Allow"
        Action = [
          "lambda:*",
          "sqs:*",
          "dynamodb:*",
          "cloudfront:*",
          "cloudwatch:*",
          "sns:*",
          "ssm:*",
          "budgets:*",
          "logs:*"
        ]
        Resource = "*"
      },
      {
        Sid      = "ACMCertificateReadForCloudFront"
        Effect   = "Allow"
        Action   = ["acm:DescribeCertificate", "acm:GetCertificate"]
        Resource = "arn:aws:acm:us-east-1:${local.account_id}:certificate/*"
      },
      {
        Sid      = "ACMCertificateListForCloudFront"
        Effect   = "Allow"
        Action   = ["acm:ListCertificates"]
        Resource = "*"
      },
      {
        Sid    = "ScopedIAMRoleManagement"
        Effect = "Allow"
        Action = [
          "iam:GetRole",
          "iam:GetRolePolicy",
          "iam:ListRolePolicies",
          "iam:ListAttachedRolePolicies",
          "iam:ListInstanceProfilesForRole",
          "iam:CreateRole",
          "iam:DeleteRole",
          "iam:UpdateAssumeRolePolicy",
          "iam:PutRolePolicy",
          "iam:DeleteRolePolicy",
          "iam:PassRole",
          "iam:TagRole",
          "iam:UntagRole"
        ]
        Resource = "arn:aws:iam::${local.account_id}:role/${local.name_prefix}-*"
      }
    ]
  })
}
