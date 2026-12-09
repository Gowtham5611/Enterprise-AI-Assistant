# Contributing

1. Work on a feature branch (or push directly to `main` for maintainer fixes) and run pre-push checks locally:
   - Windows PowerShell: `.\scripts\prepush_check.ps1`
   - Linux / macOS: `./scripts/prepush_check.sh`
2. Run backend checks before committing:
   ```bash
   cd backend && ruff check app tests training ../scripts ../lambda && pytest -q
   ```
3. Run frontend checks before committing:
   ```bash
   cd frontend && npm run typecheck && npm run lint && npm run test && npm run build
   ```
4. Never commit `.env` files, API keys, or large model weights.
5. Wait for **CI** on `main` to finish completely green BEFORE creating any release tag (`v*`). Tags must only be created from a green commit (`deploy.yml` also gates `deploy` on `ci`).
6. Open a pull request describing the change, tests added, and any Alembic migrations.
