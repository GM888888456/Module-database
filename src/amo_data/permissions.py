from fastapi import HTTPException

from amo_data.auth import Principal


def require_domain_scope(principal: Principal, action: str, domain: str) -> None:
    if "admin:*" in principal.scopes or f"data:{action}:all" in principal.scopes:
        return
    required = f"data:{action}:domain:{domain}"
    if required not in principal.scopes:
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
