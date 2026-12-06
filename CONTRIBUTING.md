# Contributing

1. Fork the repository and create a feature branch from `main`.
2. Run backend checks before committing:
   ```bash
   cd backend && ruff check app tests training ../scripts && pytest -v
   ```
3. Run frontend checks before committing:
   ```bash
   cd frontend && npm run typecheck && npm run lint && npm run test
   ```
4. Never commit `.env` files, API keys, or large model weights.
5. Open a pull request describing the change, tests added, and any Alembic migrations.
