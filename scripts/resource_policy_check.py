"""Resource policy check: enforces approved serverless AWS resource types in Terraform plans."""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

DISALLOWED_RESOURCE_PATTERNS: tuple[str, ...] = (
    "aws_instance",
    "aws_db_instance",
    "aws_rds_cluster",
    "aws_nat_gateway",
    "aws_lb",
    "aws_alb",
    "aws_elasticache_*",
    "aws_api_gateway_*",
    "aws_apigatewayv2_*",
    "aws_secretsmanager_*",
    "aws_route53_*",
    "aws_kms_key",
    "aws_ecr_repository",
    "aws_vpc_endpoint",
    "aws_eip",
    "aws_ecs_*",
    "aws_eks_*",
    "aws_opensearch*",
    "aws_textract_*",
    "aws_bedrock*",
)


def is_disallowed_resource_type(resource_type: str) -> bool:
    """Return True if `resource_type` violates the approved serverless resource policy."""
    rt = resource_type.strip().lower()
    return any(fnmatch.fnmatchcase(rt, pat) for pat in DISALLOWED_RESOURCE_PATTERNS)


def _walk_module_resources(module_obj: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for res in module_obj.get("resources", []) or []:
        if isinstance(res, dict):
            items.append(res)
    for child in module_obj.get("child_modules", []) or []:
        if isinstance(child, dict):
            items.extend(_walk_module_resources(child))
    return items


def check_plan_dict(plan: dict[str, Any]) -> list[str]:
    """Inspect a `terraform show -json` dict and return resource policy violations."""
    violations: list[str] = []
    seen: set[tuple[str, str]] = set()

    def _record(addr: str, reason: str) -> None:
        key = (addr, reason)
        if key not in seen:
            seen.add(key)
            violations.append(f"{addr}: {reason}")

    for rc in plan.get("resource_changes", []) or []:
        if not isinstance(rc, dict):
            continue
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        if actions == ["delete"]:
            continue
        rtype = str(rc.get("type") or "")
        addr = str(rc.get("address") or rtype)
        if is_disallowed_resource_type(rtype):
            _record(addr, f"disallowed non-serverless resource type '{rtype}'")
        if rtype == "aws_lambda_function":
            after = change.get("after") or {}
            if after.get("vpc_config"):
                _record(addr, "Lambda defines vpc_config (outside approved serverless perimeter)")

    planned = (plan.get("planned_values") or {}).get("root_module") or {}
    for res in _walk_module_resources(planned):
        rtype = str(res.get("type") or "")
        addr = str(res.get("address") or rtype)
        if is_disallowed_resource_type(rtype):
            _record(addr, f"disallowed non-serverless resource type '{rtype}'")
        if rtype == "aws_lambda_function":
            values = res.get("values") or {}
            if values.get("vpc_config"):
                _record(addr, "Lambda defines vpc_config (outside approved serverless perimeter)")

    config_root = ((plan.get("configuration") or {}).get("root_module")) or {}
    for res in _walk_module_resources(config_root):
        rtype = str(res.get("type") or "")
        addr = str(res.get("address") or rtype)
        if is_disallowed_resource_type(rtype):
            _record(addr, f"disallowed non-serverless resource type '{rtype}'")
        if rtype == "aws_lambda_function":
            exprs = res.get("expressions") or {}
            if exprs.get("vpc_config"):
                _record(addr, "Lambda defines vpc_config (outside approved serverless perimeter)")

    return violations


def check_tf_directory_hcl(tf_dir: Path) -> list[str]:
    """Static HCL sanity scan ensuring `.tf` files adhere to the approved resource policy."""
    violations: list[str] = []
    res_re = re.compile(r'^\s*resource\s+"([^"]+)"\s+"([^"]+)"', re.MULTILINE)
    for tf in sorted(tf_dir.glob("*.tf")):
        txt = tf.read_text(encoding="utf-8")
        for m in res_re.finditer(txt):
            rtype, rname = m.group(1), m.group(2)
            if is_disallowed_resource_type(rtype):
                violations.append(
                    f"{tf.name} ({rtype}.{rname}): disallowed resource type '{rtype}'"
                )
            if rtype == "aws_lambda_function" and re.search(
                r"^\s*vpc_config\s*\{", txt, re.MULTILINE
            ):
                violations.append(
                    f"{tf.name} ({rtype}.{rname}): disallowed Lambda vpc_config"
                )
    return violations


def load_plan_json(target: Path) -> dict[str, Any]:
    """Load JSON plan directly if `.json`, or invoke `terraform show -json <plan>`."""
    if target.suffix.lower() == ".json":
        return dict(json.loads(target.read_text(encoding="utf-8")))
    raw = subprocess.check_output(
        ["terraform", "show", "-json", str(target)],
        cwd=str(target.parent),
        text=True,
    )
    return dict(json.loads(raw))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Enforce approved serverless AWS resource types in Terraform plans."
    )
    parser.add_argument(
        "target",
        nargs="?",
        help="Path to Terraform binary plan file (`plan.out`) or JSON (`plan.json`).",
    )
    parser.add_argument(
        "--tf-dir",
        type=Path,
        default=None,
        help="Optional Terraform directory for static `.tf` HCL resource policy check.",
    )
    args = parser.parse_args(argv)

    violations: list[str] = []
    if args.target:
        plan = load_plan_json(Path(args.target))
        violations.extend(check_plan_dict(plan))
    if args.tf_dir is not None:
        violations.extend(check_tf_directory_hcl(args.tf_dir))
    if not args.target and args.tf_dir is None:
        parser.error("Provide a plan file/json or --tf-dir")

    if violations:
        print("RESOURCE POLICY CHECK FAILED - unapproved resources detected:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1

    print("RESOURCE POLICY CHECK PASSED: only approved serverless resources detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
