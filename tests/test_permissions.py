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
    actor = principal("data:write:domain:finance")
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



def test_read_visibility_is_limited_to_principal_grants():
    from amo_data.permissions import resolve_read_visibility

    actor = principal("data:read", "data:read:domain:persona", "data:read:group")
    assert resolve_read_visibility(
        actor, ["GROUP", "PUBLIC"], scope_type="GROUP"
    ) == ["GROUP", "PUBLIC"]
    with pytest.raises(HTTPException):
        resolve_read_visibility(actor, ["PRIVATE"], scope_type="GROUP")
    with pytest.raises(HTTPException):
        resolve_read_visibility(actor, ["GROUP"], scope_type="PRIVATE")
    assert "GROUP" not in resolve_read_visibility(actor, scope_type="PRIVATE")
    assert resolve_read_visibility(
        principal("admin:*"), ["PRIVATE"], scope_type="PRIVATE"
    ) == ["PRIVATE"]



def test_group_retrieval_uses_only_group_entity_anchor():
    from amo_data.permissions import resolve_retrieval_entity_ids

    owner_id = uuid4()
    group_id = uuid4()
    assert resolve_retrieval_entity_ids(
        "GROUP", group_id, [owner_id]
    ) == [group_id]
    assert resolve_retrieval_entity_ids(
        "PRIVATE", None, [owner_id]
    ) == [owner_id]
    with pytest.raises(HTTPException):
        resolve_retrieval_entity_ids("GROUP", None, [owner_id])
