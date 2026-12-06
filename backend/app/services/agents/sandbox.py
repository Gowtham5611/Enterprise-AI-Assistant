"""Restricted Python/pandas calculation sandbox using AST validation and subprocess timeout."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from dataclasses import dataclass

from app.config import get_settings

ALLOWED_IMPORTS = {"math", "statistics", "json", "pandas", "numpy", "datetime"}
FORBIDDEN_CALLS = {"open", "eval", "exec", "compile", "__import__", "input", "breakpoint"}
FORBIDDEN_ATTRS = {"__subclasses__", "__bases__", "__globals__", "__builtins__", "__code__"}


@dataclass
class SandboxResult:
    """Output of a sandboxed data-analysis execution."""

    success: bool
    stdout: str
    result: object
    code: str
    error: str | None = None


def validate_sandbox_code(code: str) -> None:
    """Validate Python code via AST against an import allow-list and forbidden builtins."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"Syntax error in generated code: {exc}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    raise ValueError(f"Import '{alias.name}' is not allowed in sandbox")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORTS:
                raise ValueError(f"Import from '{node.module}' is not allowed in sandbox")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise ValueError(f"Call to '{node.func.id}' is forbidden in sandbox")
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTRS:
                raise ValueError(f"Attribute '{node.attr}' is forbidden in sandbox")


def execute_in_sandbox(code: str, timeout_seconds: int | None = None) -> SandboxResult:
    """Execute validated calculation code in an isolated subprocess with a strict timeout."""
    settings = get_settings()
    timeout = timeout_seconds or settings.SANDBOX_TIMEOUT_SECONDS

    try:
        validate_sandbox_code(code)
    except ValueError as exc:
        return SandboxResult(success=False, stdout="", result=None, code=code, error=str(exc))

    wrapper = (
        "import json\n"
        f"{code}\n"
        "if 'result' in locals():\n"
        "    print('__SANDBOX_RESULT__' + json.dumps(result, default=str))\n"
    )

    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", wrapper],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return SandboxResult(
            success=False,
            stdout="",
            result=None,
            code=code,
            error=f"Sandbox execution timed out after {timeout}s",
        )
    except Exception as exc:
        return SandboxResult(success=False, stdout="", result=None, code=code, error=str(exc))

    if proc.returncode != 0:
        return SandboxResult(
            success=False,
            stdout=proc.stdout,
            result=None,
            code=code,
            error=proc.stderr.strip() or f"Exited with code {proc.returncode}",
        )

    parsed_result: object = None
    clean_lines: list[str] = []
    for line in proc.stdout.splitlines():
        if line.startswith("__SANDBOX_RESULT__"):
            raw = line[len("__SANDBOX_RESULT__") :]
            try:
                parsed_result = json.loads(raw)
            except json.JSONDecodeError:
                parsed_result = raw
        else:
            clean_lines.append(line)

    return SandboxResult(
        success=True,
        stdout="\n".join(clean_lines).strip(),
        result=parsed_result,
        code=code,
    )
