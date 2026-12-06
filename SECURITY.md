# Security Policy

## Reporting a Vulnerability
Please do not open public GitHub issues for security vulnerabilities. Report them privately to the repository maintainers with reproduction steps and impact details.

## Security Controls Implemented
- **Authentication**: Argon2id password hashing, password complexity enforcement, Redis login lockout after 5 failed attempts, JWT access (15m) + refresh (7d) with rotation, reuse detection, and zero-downtime secret rotation (`JWT_PREVIOUS_SECRET_KEY`).
- **Authorization**: Centralized document permission enforcement (`private | department | company | custom_roles`) across SQLAlchemy, Qdrant payload filters, Redis semantic cache, MCP tools, and LangGraph agents.
- **Upload Safety**: Extension + magic-byte signature validation, ZIP-bomb decompression ratio limits, filename sanitization, and non-executing storage in MinIO.
- **Guardrails & Sandbox**: Prompt-injection stripping on retrieved chunks, optional PII masking, and AST-validated subprocess sandboxing for data analysis code.
