"""Ensure Terraform variable validation blocks never reference other variables."""

from __future__ import annotations

import pathlib
import re
import sys

_VAR_BLOCK_START_RE = re.compile(r'^\s*variable\s+"([A-Za-z0-9_-]+)"\s*\{', re.MULTILINE)
_VALIDATION_START_RE = re.compile(r'\bvalidation\s*\{')
_VAR_REF_RE = re.compile(r'\bvar\.([A-Za-z0-9_-]+)\b')


def _strip_hcl_comments(text: str) -> str:
    """Remove HCL # / // comments and /* ... */ blocks while preserving strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "#":
            while i < n and text[i] != "\n":
                i += 1
        elif text[i : i + 2] == "//":
            while i < n and text[i] != "\n":
                i += 1
        elif text[i : i + 2] == "/*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _extract_brace_body(text: str, open_brace_idx: int) -> tuple[str, int]:
    """Return `(body_inside_braces, index_after_closing_brace)`."""
    depth = 0
    i = open_brace_idx
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i], i + 1
        i += 1
    return text[open_brace_idx + 1 :], n


def find_cross_variable_validations(hcl_text: str, *, source_name: str = "variables.tf") -> list[str]:
    """Return violations where any `validation {}` block references a different `var.<name>`."""
    cleaned = _strip_hcl_comments(hcl_text)
    violations: list[str] = []
    for var_match in _VAR_BLOCK_START_RE.finditer(cleaned):
        var_name = var_match.group(1)
        brace_idx = var_match.end() - 1
        var_body, _ = _extract_brace_body(cleaned, brace_idx)
        for val_match in _VALIDATION_START_RE.finditer(var_body):
            val_brace_idx = val_match.end() - 1
            val_body, _ = _extract_brace_body(var_body, val_brace_idx)
            refs = {m.group(1) for m in _VAR_REF_RE.finditer(val_body)}
            bad_refs = sorted(r for r in refs if r != var_name)
            if bad_refs:
                violations.append(
                    f"{source_name}: variable '{var_name}' validation references other "
                    f"variable(s): {', '.join('var.' + r for r in bad_refs)}"
                )
    return violations


def check_infra_variable_validations(infra_root: pathlib.Path) -> list[str]:
    """Scan every `variables.tf` under `infra_root` for cross-variable validation cycles."""
    violations: list[str] = []
    for tf_path in sorted(infra_root.rglob("variables.tf")):
        if ".terraform" in tf_path.parts:
            continue
        rel = tf_path.as_posix()
        violations.extend(
            find_cross_variable_validations(tf_path.read_text(encoding="utf-8"), source_name=rel)
        )
    return violations


def main() -> int:
    """CLI entrypoint checking `infra/**/variables.tf`."""
    root = pathlib.Path(__file__).resolve().parents[1]
    infra_dir = root / "infra"
    violations = check_infra_variable_validations(infra_dir)
    if violations:
        print("TERRAFORM VARIABLE VALIDATION CHECK FAILED:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1
    print("TERRAFORM VARIABLE VALIDATION CHECK PASSED: 0 cross-variable validation references.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
