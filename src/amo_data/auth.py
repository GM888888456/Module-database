import hashlib
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from amo_data.db import database

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    id: UUID
    code: str
    principal_type: str
    scopes: frozenset[str]


async def current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing_bearer_token")

    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).digest()
    async with database.connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT p.id, p.code, p.principal_type, c.scopes
            FROM api_credentials c
            JOIN principals p ON p.id = c.principal_id
            WHERE c.token_hash = $1
              AND c.revoked_at IS NULL
              AND (c.expires_at IS NULL OR c.expires_at > now())
              AND p.enabled = true
            """,
            token_hash,
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_or_expired_token")
        await conn.execute(
            "UPDATE api_credentials SET last_used_at = now() WHERE token_hash = $1",
            token_hash,
        )
    return Principal(
        id=row["id"],
        code=row["code"],
        principal_type=row["principal_type"],
        scopes=frozenset(row["scopes"] or []),
    )


def require_scope(scope: str):
    async def dependency(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> Principal:
        if scope not in principal.scopes and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="insufficient_scope")
        return principal

    return dependency
