from fastapi import HTTPException

from amo_data.auth import Principal


# Sensitive domains require an additional capability in addition to ordinary
# domain scopes. Keep aliases here until the canonical domain migration lands.
SENSITIVE_DOMAIN_SCOPES: dict[str, str] = {
    "healthcare": "medical",
    "medical": "medical",
    "clinical": "medical",
    "patient": "medical",
    "finance": "finance",
    "financial": "finance",
    "banking": "finance",
    "bank": "finance",
}


def sensitive_scope_for(action: str, domain: str) -> str | None:
    category = SENSITIVE_DOMAIN_SCOPES.get(domain.strip().lower())
    return f"data:{action}:sensitive:{category}" if category else None


def has_sensitive_domain_scope(principal: Principal, action: str, domain: str) -> bool:
    if "admin:*" in principal.scopes:
        return True
    required = sensitive_scope_for(action, domain)
    return required is None or required in principal.scopes


def require_sensitive_domain_scope(principal: Principal, action: str, domain: str) -> None:
    if not has_sensitive_domain_scope(principal, action, domain):
        category = SENSITIVE_DOMAIN_SCOPES[domain.strip().lower()]
        raise HTTPException(
            status_code=403,
            detail=f"{category}_sensitive_scope_required",
        )


def require_domain_scope(principal: Principal, action: str, domain: str) -> None:
    if "admin:*" in principal.scopes:
        return

    # A broad domain grant must never silently include clinical or financial data.
    require_sensitive_domain_scope(principal, action, domain)

    if f"data:{action}:all" in principal.scopes:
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
