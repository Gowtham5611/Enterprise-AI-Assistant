"""Unit tests for scripts/resource_policy_check.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.resource_policy_check import check_plan_dict, check_tf_directory_hcl, main  # noqa: E402


def test_resource_policy_passes_serverless_plan(tmp_path: Path) -> None:
    plan = {
        "resource_changes": [
            {
                "address": "aws_s3_bucket.app",
                "type": "aws_s3_bucket",
                "change": {"actions": ["create"], "after": {"bucket": "app-bucket"}},
            },
            {
                "address": "aws_lambda_function.api",
                "type": "aws_lambda_function",
                "change": {"actions": ["create"], "after": {"function_name": "api"}},
            },
            {
                "address": "aws_dynamodb_table.jobs",
                "type": "aws_dynamodb_table",
                "change": {"actions": ["create"], "after": {"name": "jobs"}},
            },
        ]
    }
    assert check_plan_dict(plan) == []
    p = tmp_path / "good_plan.json"
    p.write_text(json.dumps(plan), encoding="utf-8")
    assert main([str(p)]) == 0


def test_resource_policy_fails_on_ec2_nat_and_lambda_vpc(tmp_path: Path) -> None:
    bad_plan = {
        "resource_changes": [
            {
                "address": "aws_instance.bastion",
                "type": "aws_instance",
                "change": {"actions": ["create"], "after": {"instance_type": "t3.small"}},
            },
            {
                "address": "aws_nat_gateway.nat",
                "type": "aws_nat_gateway",
                "change": {"actions": ["create"], "after": {}},
            },
            {
                "address": "aws_lambda_function.api",
                "type": "aws_lambda_function",
                "change": {
                    "actions": ["create"],
                    "after": {"vpc_config": [{"subnet_ids": ["subnet-1"]}]},
                },
            },
        ]
    }
    violations = check_plan_dict(bad_plan)
    assert len(violations) == 3
    p = tmp_path / "bad_plan.json"
    p.write_text(json.dumps(bad_plan), encoding="utf-8")
    assert main([str(p)]) == 1


def test_resource_policy_repo_terraform_directory_is_clean() -> None:
    for subdir in ("infra/terraform", "infra/bootstrap"):
        tf_dir = ROOT_DIR / subdir
        if tf_dir.is_dir():
            assert check_tf_directory_hcl(tf_dir) == []
