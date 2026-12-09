"""Repository hygiene audit: BOMs, line endings, cost-framing wording, paths, and secrets."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

BOM = b"\xef\xbb\xbf"
NO_BOM_EXTS = {".yml", ".yaml", ".tf", ".sh", ".py"}
LF_ONLY_EXTS = {".sh"}

SKIP_DIRS = {
    "node_modules",
    ".venv",
    ".terraform",
    ".next",
    "out",
    ".private",
    "__pycache__",
    ".git",
    "build",
    "builds",
    ".lambda_build",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".qdrant_data",
}
SKIP_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".ico",
    ".zip",
    ".woff2",
    ".pdf",
    ".db",
    ".sqlite",
    ".pyc",
}
ABS_PAT = re.compile(r"C:\\Users\\|/home/runner|file:///")
SEC_PAT = re.compile(
    r"(AIza[0-9A-Za-z_-]{10,}|AQ\.Ab[0-9A-Za-z_-]{8,}|sk-[A-Za-z0-9]{16,}|"
    r"AKIA[0-9A-Z]{16}|BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY)"
)
GITHUB_DISALLOWED_PAT = re.compile(
    r"(object-format|github-server-url|GITHUB_SERVER_URL|https://https)",
    re.IGNORECASE,
)


def _tracked_files(root: pathlib.Path) -> list[pathlib.Path]:
    try:
        proc = subprocess.run(
            ["git", "ls-files"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        )
        paths = [root / line.strip() for line in proc.stdout.splitlines() if line.strip()]
        return [p for p in paths if p.is_file()]
    except Exception:
        return [
            p
            for p in sorted(root.rglob("*"))
            if p.is_file() and not any(part in SKIP_DIRS for part in p.parts)
        ]


def audit_repository(root: pathlib.Path) -> int:
    """Check tracked files for UTF-8 BOMs, CRLF in shell scripts, local paths, and secrets."""
    errors: list[str] = []
    for path in _tracked_files(root):
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        raw = path.read_bytes()
        suffix = path.suffix.lower()

        if suffix in NO_BOM_EXTS and raw.startswith(BOM):
            errors.append(f"BOM detected in {rel} (must be UTF-8 without BOM)")

        if suffix in LF_ONLY_EXTS and b"\r" in raw:
            errors.append(f"CR/CRLF detected in {rel} (shell scripts must use LF)")

        if suffix in SKIP_EXTS:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue

        if rel in {".env", ".env.local"} or rel.startswith(".private/"):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if rel.startswith(".github/"):
                if mg := GITHUB_DISALLOWED_PAT.search(line):
                    errors.append(
                        f"Disallowed workflow string '{mg.group(0)}' in {rel}:{lineno}"
                    )
            if rel != "scripts/audit_repo.py":
                if m := ABS_PAT.search(line):
                    errors.append(f"Absolute local path '{m.group(0)}' in {rel}:{lineno}")
                if m2 := SEC_PAT.search(line):
                    errors.append(f"Potential secret token '{m2.group(0)[:10]}...' in {rel}:{lineno}")

    if errors:
        print("REPOSITORY AUDIT FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    scripts_dir = str(pathlib.Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from check_variable_validations import check_infra_variable_validations

    tf_violations = check_infra_variable_validations(root / "infra")
    if tf_violations:
        print("REPOSITORY AUDIT FAILED (Terraform variable validations):", file=sys.stderr)
        for tv in tf_violations:
            print(f"  - {tv}", file=sys.stderr)
        return 1

    print("REPOSITORY AUDIT PASSED: 0 BOMs, 0 CRLF shell scripts, 0 local paths, 0 secrets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(audit_repository(pathlib.Path(__file__).resolve().parents[1]))
