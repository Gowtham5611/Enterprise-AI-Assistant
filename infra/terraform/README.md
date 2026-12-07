# Terraform — Serverless AWS Infrastructure

Deploys the event-driven serverless stack in `ap-south-1`:
- **CloudFront** (`/*` -> S3 static `site/`, `/api/*` -> Lambda Function URL, managed security headers)
- **S3** (private AES256 bucket for `site/`, `uploads/`, `reports/` with 30-day lifecycle expiry)
- **4 arm64 Lambdas** (outside VPC: `api`, `ingest_trigger`, `ingest_worker`, `report_worker`) + shared `deps_layer`
- **SQS + DLQs** (`maxReceiveCount = 3`) for `ingest` and `report`
- **DynamoDB** on-demand tables with TTL (`jobs`, `cache`, `ratelimit`)
- **SSM Parameter Store** Standard SecureString placeholders (`/enterprise-rag/prod/...`)
- **CloudWatch** 7-day logs, 8 alarms, SNS notifications, and AWS Budgets spend alert

## Remote State Bootstrap
Apply `../bootstrap` once from a local workstation to provision the private encrypted S3 remote state bucket and the GitHub Actions OIDC role.

## Quick Commands
```bash
./scripts/build_lambda.sh
cd infra/terraform
terraform init \
  -backend-config="bucket=<TF_STATE_BUCKET>" \
  -backend-config="key=enterprise-rag/prod/terraform.tfstate" \
  -backend-config="region=ap-south-1"
terraform plan -out=plan.out
terraform show -json plan.out > plan.json
python ../../scripts/resource_policy_check.py plan.json --tf-dir .
terraform apply plan.out
```
