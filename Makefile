.PHONY: up down dev local-up localstack-up build-lambdas infra-plan infra-apply infra-destroy resource-policy deploy deploy-checklist smoke migrate seed seed-admin reset-admin list-users show-url test lint eval eval-qa train reindex verify

dev:
	powershell -ExecutionPolicy Bypass -File scripts/start.ps1

local-up:
	docker compose up --build -d

up:
	docker compose up --build -d

down:
	docker compose down

localstack-up:
	docker compose -f docker-compose.localstack.yml up -d

build-lambdas:
	bash scripts/build_lambda.sh

infra-plan: build-lambdas
	cd infra/terraform && terraform init && terraform plan -out=plan.out
	python scripts/resource_policy_check.py infra/terraform/plan.out --tf-dir infra/terraform

infra-apply:
	cd infra/terraform && terraform apply plan.out

infra-destroy:
	cd infra/terraform && terraform destroy

resource-policy:
	python scripts/resource_policy_check.py --tf-dir infra/terraform

deploy: infra-plan infra-apply

deploy-checklist:
	@echo "=== Deployment Pre-flight Checklist ==="
	@echo "1. Bootstrap remote state + OIDC role: cd infra/bootstrap && terraform apply"
	@echo "2. Configure GitHub Variables (AWS_DEPLOY_ROLE_ARN, TF_STATE_BUCKET, AWS_REGION) and production environment"
	@echo "3. Populate AWS SSM SecureString parameters under /enterprise-rag/prod/*"
	@echo "4. Run database migrations: make migrate"
	@echo "5. Initialize Qdrant collection: python scripts/init_qdrant.py"
	@echo "6. Seed admin user: make seed-admin"
	@echo "7. Run GitHub Actions Deploy workflow or push v* tag"
	@echo "8. Verify deployment: make smoke URL=https://<distribution>.cloudfront.net"

migrate:
	bash scripts/migrate.sh

seed-admin:
	python scripts/seed_admin.py

reset-admin:
	python scripts/reset_admin_password.py

list-users:
	python scripts/list_users.py

show-url:
	cd infra/terraform && terraform output -raw cloudfront_url

smoke:
	python scripts/smoke_test.py --base-url "$(URL)"

seed:
	docker compose exec backend python scripts/seed.py

test:
	cd backend && python -m pytest -v --cov=app
	cd frontend && npm run test

lint:
	cd backend && ruff check app tests training ../scripts ../lambda
	cd frontend && npm run lint && npm run typecheck

eval:
	cd backend && python training/evaluate.py

eval-qa:
	python scripts/eval_qa.py

train:
	cd backend && python training/generate_synthetic_qa.py
	cd backend && python training/export_feedback_pairs.py
	cd backend && python training/mine_hard_negatives.py
	cd backend && python training/finetune_embeddings.py
	cd backend && python training/finetune_reranker.py
	cd backend && python training/evaluate.py
	cd backend && python training/promote.py

reindex:
	python scripts/reindex.py

verify:
	python scripts/verify_acceptance.py
