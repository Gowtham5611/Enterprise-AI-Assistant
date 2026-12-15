# Deployment Runbook (Windows PowerShell + AWS Serverless)

This runbook walks through deploying **Enterprise AI Knowledge & Research Assistant** to AWS using **CloudFront**, **S3**, **Lambda** (`arm64`), **SQS**, **DynamoDB**, and **SSM Parameter Store**, paired with **Neon** (Postgres), **Qdrant Cloud** (vector search), **Google Gemini** / **Groq** (LLMs), and **Langfuse** (observability).

---

## Step 1: Create External Accounts & API Keys

Create accounts and collect credentials for:

1. **AWS** (`ap-south-1` default region).
2. **Neon** — create a project & database; copy the PostgreSQL connection string (`postgresql://...?sslmode=require`).
3. **Qdrant Cloud** — create a cluster; copy the cluster URL (`https://...:6333`) and API key.
4. **Google Gemini** (AI Studio) and/or **Groq** — generate API keys.
5. **Langfuse** (optional) — copy `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.
6. **GitHub** — fork or own this repository so GitHub Actions OIDC can deploy.

Keep these secrets in a password manager or local `.private/` note (never commit them).

---

## Step 2: Secure AWS Root Account, MFA, Usage Alerts & Local CLI

1. Enable **MFA** on your AWS root account.
2. Create an IAM admin user (or SSO profile) for bootstrap operations.
3. Enable CloudWatch account threshold notifications in your AWS account console preferences.
4. Configure AWS CLI on Windows PowerShell:
   ```powershell
   aws --version
   aws configure
   # Region: ap-south-1
   # Output: json
   aws sts get-caller-identity
   ```
   **Expected output**: JSON showing your `Account` ID and `Arn`.

---

## Step 3: Bootstrap Terraform Remote State & GitHub OIDC (`infra/bootstrap`)

Run the one-time bootstrap stack from Windows PowerShell to provision the S3 state bucket and the GitHub Actions OIDC IAM role:

```powershell
cd infra\bootstrap
terraform init
terraform apply -var="github_repo=Gowtham5611/Enterprise-AI-Assistant" -var="aws_region=ap-south-1"
```

Review the prompt carefully, then type `yes`. Print the outputs:

```powershell
terraform output
```

**Expected outputs**:
- `tfstate_bucket_name` (e.g., `enterprise-rag-tfstate-123456789012-ap-south-1`)
- `github_deploy_role_arn` (e.g., `arn:aws:iam::123456789012:role/enterprise-rag-github-deploy`)

---

## Step 4: Configure GitHub Repository Variables & Environment

In GitHub (**Settings -> Secrets and variables -> Actions -> Variables**):

| Variable | Value |
|---|---|
| `AWS_DEPLOY_ROLE_ARN` | Value from `terraform output github_deploy_role_arn` |
| `TF_STATE_BUCKET` | Value from `terraform output tfstate_bucket_name` |
| `AWS_REGION` | `ap-south-1` |
| `ALERT_EMAIL` | Your email address for CloudWatch / budget SNS notifications |
| `SMOKE_TEST_EMAIL` | Optional pre-seeded email for post-deploy smoke test (paired with Repository Secret `SMOKE_TEST_PASSWORD`) |

Then create the deployment protection environment:
1. Go to **Settings -> Environments -> New environment**.
2. Name it **`production`**.
3. Optionally enable **Required reviewers** so every deploy pauses for manual approval.

---

## Step 5: Store Runtime Secrets in AWS SSM Parameter Store

Populate the `SecureString` parameters under `/enterprise-rag/prod/*` directly before running migrations and deploying (Terraform only manages the non-secret `cors_origins` parameter so secret values never conflict with `terraform apply`). Replace placeholder strings with your real keys:

```powershell
$JWT = [Convert]::ToBase64String((1..48 | ForEach-Object { Get-Random -Maximum 256 }))

aws ssm put-parameter --name "/enterprise-rag/prod/database_url"     --type "SecureString" --overwrite --region ap-south-1 --value "postgresql://user:pass@ep-xxx.aws.neon.tech/neondb?sslmode=require"
aws ssm put-parameter --name "/enterprise-rag/prod/jwt_secret_key"   --type "SecureString" --overwrite --region ap-south-1 --value $JWT
aws ssm put-parameter --name "/enterprise-rag/prod/gemini_api_key"   --type "SecureString" --overwrite --region ap-south-1 --value "YOUR_GEMINI_KEY"
aws ssm put-parameter --name "/enterprise-rag/prod/groq_api_key"     --type "SecureString" --overwrite --region ap-south-1 --value "YOUR_GROQ_KEY"
aws ssm put-parameter --name "/enterprise-rag/prod/qdrant_url"       --type "SecureString" --overwrite --region ap-south-1 --value "https://your-cluster.cloud.qdrant.io:6333"
aws ssm put-parameter --name "/enterprise-rag/prod/qdrant_api_key"   --type "SecureString" --overwrite --region ap-south-1 --value "YOUR_QDRANT_API_KEY"
aws ssm put-parameter --name "/enterprise-rag/prod/langfuse_public_key" --type "SecureString" --overwrite --region ap-south-1 --value "pk-lf-..."
aws ssm put-parameter --name "/enterprise-rag/prod/langfuse_secret_key" --type "SecureString" --overwrite --region ap-south-1 --value "sk-lf-..."
```

Confirm all parameters exist (without printing secrets):

```powershell
aws ssm get-parameters-by-path --path "/enterprise-rag/prod" --region ap-south-1 --query "Parameters[].Name"
```

---

## Step 6: Run Neon Database Migrations

From the repository root in Windows PowerShell:

```powershell
.\scripts\migrate.ps1
```

**Expected output**: `Alembic migrations applied cleanly.`

---

## Step 7: Initialize Qdrant Collection & Payload Indexes

Set your target Qdrant URL and API key temporarily in the shell session and create the `enterprise_chunks` collection (`384`-dim dense vectors + sparse BM25 vectors + permission keyword indexes):

```powershell
$env:DEPLOY_MODE = "aws"
$env:SECRETS_BACKEND = "ssm"
.\backend\.venv\Scripts\python.exe .\scripts\init_qdrant.py
```

### Expected output: `Qdrant collection ready: enterprise_chunks (dim=768)`

---

## Step 8: Seed Initial Administrator Account

```powershell
$env:ADMIN_EMAIL = "admin@yourcompany.com"
$env:ADMIN_NAME = "Platform Admin"
$env:ADMIN_PASSWORD = "Choose-A-Strong-Password-123"
.\backend\.venv\Scripts\python.exe .\scripts\seed_admin.py
Remove-Item Env:ADMIN_PASSWORD
```

**Expected output**: `Created admin account: admin@yourcompany.com`

---

## Logging in

- **Live URL**: Obtain the active HTTPS URL from the latest **Deploy Serverless AWS** GitHub Actions log or run:
  ```powershell
  cd infra\terraform
  terraform output -raw cloudfront_url
  ```
  (Or `make show-url` from the repository root.)
- **Initial admin account**: Created once before deploy via `scripts/seed_admin.py` (`make seed-admin`).
- **Registration policy (`DEPLOY_MODE=aws`)**: Controlled by `REGISTRATION_MODE` (`invite | approval | open`; alias `REGISTRATION_ENABLED`). By default, `DEPLOY_MODE=aws` uses `approval` (and `DEPLOY_MODE=local` uses `open`). In `approval` mode, `/register` accepts access requests into a `pending` state requiring administrator review before sign-in; in `invite` mode (`REGISTRATION_ENABLED=false`), `POST /api/v1/auth/register` returns `403` and `/login` hides the create-account link. Administrators approve, reject, or adjust per-user limits on `/admin/users` (or provision accounts via `scripts/seed_admin.py` / `scripts/seed_viewer.py`).
- **Legal pages (`/terms`, `/privacy`)**: Plain-language templates describing workspace storage and configured AI provider processing are served at `/terms` and `/privacy`; have your compliance/legal team review and customize them before onboarding external users.
- **Session & sign-in behavior**: Access and refresh tokens are kept strictly in browser `sessionStorage` (never `localStorage`), cleared on sign-out along with cached conversation/query state, and never shared across browser tabs or restarts — every new visit or tab prompts for sign-in. Protected routes redirect to `/login?next=<path>` and return after sign-in. Inactive sessions expire automatically after `NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES` (default `30` minutes) with a `"Session expired, please sign in again"` notice. Credential inputs start empty (`autoComplete="off"` on email, `autoComplete="current-password"` on password); note that a browser's built-in saved-password autofill remains under the user's browser settings outside application control.
- **Site & Connect footer config**: Footer links, repository URL, and contact email default from `frontend/src/config/site.ts` and can be overridden at static export build time with `NEXT_PUBLIC_GITHUB_URL`, `NEXT_PUBLIC_LINKEDIN_URL`, `NEXT_PUBLIC_PORTFOLIO_URL`, `NEXT_PUBLIC_CONTACT_EMAIL`, `NEXT_PUBLIC_REPO_URL`, and `NEXT_PUBLIC_APP_VERSION`.
- **Demo accounts**: Local seed accounts (`admin@company.com`, `manager@company.com`, `employee@company.com`) are restricted to `DEPLOY_MODE=local` and are never seeded in AWS.
- **Inspect existing users**: Run `scripts/list_users.py` (`make list-users`) to print email, role, active flag, and creation date (never password hashes).
- **Recover forgotten password**: Update an existing user's password via `scripts/reset_admin_password.py` (`make reset-admin`):
  ```powershell
  $env:DEPLOY_MODE = "aws"
  $env:SECRETS_BACKEND = "ssm"
  $env:ADMIN_EMAIL = "admin@yourcompany.com"
  $env:NEW_PASSWORD = "New-Strong-Password-123"
  .\backend\.venv\Scripts\python.exe .\scripts\reset_admin_password.py
  Remove-Item Env:NEW_PASSWORD
  ```

---

## Custom domain (optional)

By default, CloudFront serves the application at `https://<distribution>.cloudfront.net`. To attach a custom HTTPS domain while managing DNS externally (without Route 53 resources):

1. Request a public ACM certificate in `us-east-1` (required by CloudFront):
   ```powershell
   aws acm request-certificate --region us-east-1 --domain-name app.example.com --validation-method DNS
   ```
2. Read the DNS validation CNAME `Name` and `Value`:
   ```powershell
   aws acm describe-certificate --region us-east-1 --certificate-arn "<ACM_CERTIFICATE_ARN>" --query "Certificate.DomainValidationOptions[0].ResourceRecord"
   ```
3. Add that validation CNAME record at your external DNS provider and wait until certificate status is `ISSUED`:
   ```powershell
   aws acm describe-certificate --region us-east-1 --certificate-arn "<ACM_CERTIFICATE_ARN>" --query "Certificate.Status"
   ```
4. Ensure the OIDC deploy role has ACM read permissions by running `terraform apply` inside `infra/bootstrap`.
5. Set the GitHub repository variables (`Settings -> Secrets and variables -> Actions -> Variables`):
   - `CUSTOM_DOMAIN`: `app.example.com`
   - `ACM_CERTIFICATE_ARN`: `arn:aws:acm:us-east-1:<account>:certificate/<id>`
6. Trigger the **Deploy Serverless AWS** workflow (attaches the certificate and alias, and adds `https://app.example.com` to allowed CORS origins).
7. Read the CloudFront target domain and create a CNAME (or ALIAS for root apex) record at your DNS provider pointing `app.example.com` to it:
   ```powershell
   cd infra\terraform
   terraform output -raw cloudfront_domain_name
   ```

---

## Step 9: Trigger Deployment Workflow (GitHub Actions)

1. Push to `main`, or open **Actions -> Deploy -> Run workflow** in GitHub (or push a release tag such as `v1.0.0`).
2. Wait for the `build-and-deploy` job to:
   - Build the `arm64` Lambda zip packages (`api`, `ingest_trigger`, `ingest_worker`, `report_worker`),
   - Export the Next.js static site (`NEXT_OUTPUT=export NEXT_PUBLIC_API_URL=/api/v1`),
   - Run `scripts/resource_policy_check.py` against `plan.out`,
   - Apply `infra/terraform`,
   - Sync `frontend/out/` to `s3://<bucket>/site/` with immutable cache headers for `_next/static/*` and `no-cache` for HTML,
   - Invalidate the CloudFront distribution cache, and
   - Run `scripts/smoke_test.py` against the live CloudFront HTTPS URL.

Check the **Deploy** workflow job summary for the live CloudFront URL (`https://<distribution>.cloudfront.net`).

> Confirm the SNS subscription email sent to `ALERT_EMAIL` so CloudWatch alarms and budget notifications reach your inbox.

---

## Step 10: Run End-to-End Live Smoke Test

Run manually from Windows PowerShell against your deployed CloudFront URL:

```powershell
python .\scripts\smoke_test.py --base-url "https://<distribution>.cloudfront.net"
```

**Expected output**:
```text
PASS: /health -> {'status': 'ok', ...}
PASS: /ready -> {'ready': True, 'database': 'ok', ...}
PASS: authenticated against /api/v1/auth
PASS: uploaded + confirmed via S3 pre-signed URL (doc_id=...)
PASS: document ... indexed (status=indexed)
PASS: /api/v1/chat streamed answer with citations payload
PASS: cleaned up smoke document ...
```

---

## Step 11: Updating & Rolling Back

- **Application or infra updates**: Merge to `main` (or tag `vX.Y.Z`) and run **Actions -> Deploy**.
- **Rollback**: Re-run the **Deploy** workflow from the previous release tag (`git checkout vX.Y.Z` / workflow dispatch on tag) and confirm the S3 state lock released cleanly.
- **Database schema changes**: Run `.\scripts\migrate.ps1` before rolling out application code that depends on new columns.

---

## Step 12: Teardown (`terraform destroy`)

To tear down the AWS environment cleanly:

```powershell
# 1. Remove uploaded objects and static assets from the application S3 bucket
aws s3 rm "s3://<app-bucket-name>" --recursive --region ap-south-1

# 2. Destroy application stack
cd infra\terraform
terraform init -backend-config="bucket=<tfstate-bucket>" -backend-config="key=enterprise-rag/prod/terraform.tfstate" -backend-config="region=ap-south-1"
terraform destroy -var="alert_email=you@example.com"

# 3. Optional: remove bootstrap state bucket + OIDC role once empty
aws s3 rm "s3://<tfstate-bucket>" --recursive --region ap-south-1
cd ..\bootstrap
terraform destroy
```

---

## Common Deployment Fixes

| Issue | Likely Cause | Fix |
|---|---|---|
| `502` or `500` from `/api/*` right after deploy | Missing SSM parameter or typo under `/enterprise-rag/prod/*` | Re-run Step 5 (`aws ssm put-parameter --overwrite`) and verify parameter names via `aws ssm get-parameters-by-path` |
| Database timeout / SSL error | `DATABASE_URL` missing `?sslmode=require` or Neon branch paused | Verify Neon URL includes `?sslmode=require`; run `.\scripts\migrate.ps1` |
| CloudFront serves stale JS after deploy | Cached HTML or asset | Workflow invalidates `/*`; verify HTML objects have `Cache-Control: no-cache, no-store, must-revalidate` |
| Document stuck in `pending_upload` / `queued` | Browser PUT blocked or S3 trigger not invoked | Check CloudWatch logs `/aws/lambda/enterprise-rag-ingest-trigger` and `/aws/lambda/enterprise-rag-ingest-worker` |
| OIDC login fails in GitHub Actions | `github_repo` mismatch or missing `production` env | Verify `AWS_DEPLOY_ROLE_ARN` points to `infra/bootstrap` role bound to your exact `<owner>/<repo>` |

---

## Local Single-Node Reference

For local Docker Compose or local Python/Node development, see [README.md](../README.md#quickstart-guide) and [OPERATIONS.md](OPERATIONS.md).
