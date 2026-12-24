"""Runs the step-by-step account scripts, which can also be started on their own."""
import importlib

import pytest

SCRIPTS = {
    "test_auth_and_approval_flow": "run_auth_test_suite",
    "test_otp_and_admin_workflow": "run_tests",
    "test_self_hosted_auth_system": "run_all_tests",
    "test_strict_rbac_and_pending_approval": "run_rbac_tests",
    "test_unified_login_and_pending_page": "run_tests",
}


@pytest.mark.parametrize("module,function", SCRIPTS.items())
def test_script(module, function):
    getattr(importlib.import_module(module), function)()
