from fastapi import HTTPException

from amo_data.auth import Principal


def domain_scope_covers(granted_domain: str, requested_domain: str) -> bool:
    """A parent domain grants only its exact domain and dot-delimited descendants."""
    return requested_domain == granted_domain or requested_domain.startswith(granted_domain + ".")


def require_domain_scope(principal: Principal, action: str, domain: str) -> None:
    if "admin:*" in principal.scopes or f"data:{action}:all" in principal.scopes:
        return
    prefix = f"data:{action}:domain:"
    granted = [scope[len(prefix):] for scope in principal.scopes if scope.startswith(prefix)]
    if not any(domain_scope_covers(scope, domain) for scope in granted):
        raise HTTPException(status_code=403, detail="domain_scope_required")


def check_write_labels(principal: Principal, visibility: str, verification: str) -> None:
    if visibility != "PRIVATE":
        scope = f"data:write:{visibility.lower()}"
        if scope not in principal.scopes and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="visibility_write_scope_required")
    if verification == "OBSERVED":
        if "data:write:observed" not in principal.scopes and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="observed_write_scope_required")
    if verification == "INFERRED":
        if "data:write:inferred" not in principal.scopes and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="inferred_write_scope_required")



def resolve_read_visibility(principal: Principal, requested=None, *, scope_type="PRIVATE") -> list[str]:
    """Resolve visibility filters without allowing a group scope to widen to private data."""
    scope = str(scope_type or "PRIVATE").upper()
    if scope not in {"PRIVATE", "GROUP"}:
        raise HTTPException(status_code=422, detail="unsupported_retrieval_scope")
    if "admin:*" in principal.scopes:
        allowed = {"PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"}
    else:
        allowed = {"PUBLIC"}
        for visibility, scope_name in (
            ("PRIVATE", "data:read:private"),
            ("RELATIONSHIP", "data:read:relationship"),
            ("GROUP", "data:read:group"),
        ):
            if scope_name in principal.scopes:
                allowed.add(visibility)
    if scope == "GROUP":
        allowed &= {"GROUP", "PUBLIC"}
    else:
        allowed.discard("GROUP")
    wanted = {str(item).upper() for item in (requested or ())}
    if wanted and not wanted.issubset(allowed):
        raise HTTPException(status_code=403, detail="visibility_read_scope_required")
    return sorted(wanted if wanted else allowed)



def resolve_retrieval_entity_ids(scope_type: str, scope_entity_id=None, entity_ids=None) -> list:
    """Group retrieval must anchor only to the group entity, never the bot owner."""
    scope = str(scope_type or "PRIVATE").upper()
    if scope == "GROUP":
        if scope_entity_id is None:
            raise HTTPException(status_code=422, detail="group_scope_entity_required")
        return [scope_entity_id]
    if scope != "PRIVATE":
        raise HTTPException(status_code=422, detail="unsupported_retrieval_scope")
    if scope_entity_id is not None:
        raise HTTPException(status_code=422, detail="scope_entity_only_valid_for_group")
    return list(entity_ids or ())
