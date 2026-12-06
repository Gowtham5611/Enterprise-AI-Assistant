.PHONY: up down dev seed test lint eval eval-qa train reindex verify

dev:
	powershell -ExecutionPolicy Bypass -File scripts/start.ps1

up:
	docker compose up --build -d

down:
	docker compose down

seed:
	docker compose exec backend python scripts/seed.py

test:
	cd backend && pytest -v --cov=app
	cd frontend && npm run test

lint:
	cd backend && ruff check app tests training ../scripts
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
