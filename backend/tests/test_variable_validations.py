"""Unit tests for scripts/check_variable_validations.py."""

from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.check_variable_validations import (  # noqa: E402
    check_infra_variable_validations,
    find_cross_variable_validations,
)


def test_detects_cross_variable_reference_in_validation() -> None:
    bad_hcl = '''
variable "custom_domain" {
  type    = string
  default = ""

  validation {
    condition     = var.custom_domain == "" || var.acm_certificate_arn != ""
    error_message = "Must set acm_certificate_arn with custom_domain."
  }
}
'''
    violations = find_cross_variable_validations(bad_hcl, source_name="bad/variables.tf")
    assert len(violations) == 1
    assert "var.acm_certificate_arn" in violations[0]
    assert "custom_domain" in violations[0]


def test_allows_self_only_validation_and_ignores_comments() -> None:
    good_hcl = '''
variable "custom_domain" {
  type    = string
  default = ""

  validation {
    # Cross-variable check moved to resource precondition (var.acm_certificate_arn ignored here)
    condition     = var.custom_domain == "" || length(var.custom_domain) > 3
    error_message = "Domain must be at least 4 characters."
  }
}
'''
    assert find_cross_variable_validations(good_hcl, source_name="good/variables.tf") == []


def test_repo_infra_has_zero_cross_variable_validations() -> None:
    assert check_infra_variable_validations(_ROOT / "infra") == []
