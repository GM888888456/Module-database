from uuid import uuid4

import pytest
from fastapi import HTTPException

from amo_data.auth import Principal
from amo_data.permissions import check_write_labels, require_domain_scope


def principal(*scopes: str) -> Principal:
    return Principal(
        id=uuid4(),
        code="test-plugin",
        principal_type="PLUGIN",
        scopes=frozenset(scopes),
    )


def test_domain_scope_allows_only_assigned_domain():
    actor = principal("data:write:domain:finance", "data:write:sensitive:finance")
    require_domain_scope(actor, "write", "finance")
    with pytest.raises(HTTPException):
        require_domain_scope(actor, "write", "medical")


def test_admin_scope_bypasses_domain_scope():
    require_domain_scope(principal("admin:*"), "read", "medical")


def test_private_write_does_not_need_extra_visibility_scope():
    check_write_labels(principal("data:write:memory"), "PRIVATE", "UNCONFIRMED")


def test_public_write_requires_explicit_scope():
    with pytest.raises(HTTPException):
        check_write_labels(principal("data:write:memory"), "PUBLIC", "UNCONFIRMED")


def test_observed_state_requires_explicit_scope():
    with pytest.raises(HTTPException):
        check_write_labels(principal("data:write:memory"), "PRIVATE", "OBSERVED")


def test_read_all_does_not_grant_medical_data_without_sensitive_scope():
    actor = principal("data:read:all")
    with pytest.raises(HTTPException) as exc:
        require_domain_scope(actor, "read", "healthcare")
    assert exc.value.detail == "medical_sensitive_scope_required"


def test_read_all_does_not_grant_financial_data_without_sensitive_scope():
    actor = principal("data:read:all")
    with pytest.raises(HTTPException) as exc:
        require_domain_scope(actor, "read", "finance")
    assert exc.value.detail == "finance_sensitive_scope_required"


def test_sensitive_domain_requires_both_domain_and_sensitive_scope():
    actor = principal(
        "data:read:domain:healthcare",
        "data:read:sensitive:medical",
    )
    require_domain_scope(actor, "read", "healthcare")


def test_sensitive_write_requires_separate_scope_even_with_write_all():
    actor = principal("data:write:all")
    with pytest.raises(HTTPException) as exc:
        require_domain_scope(actor, "write", "finance")
    assert exc.value.detail == "finance_sensitive_scope_required"


def test_admin_can_access_sensitive_domains():
    require_domain_scope(principal("admin:*"), "read", "healthcare")
    require_domain_scope(principal("admin:*"), "write", "finance")
