import argparse
import asyncio
import hashlib
import secrets

import asyncpg

from amo_data.config import get_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Provision one Amo data API principal and print its token once.")
    parser.add_argument("--code", required=True, help="Stable principal code, e.g. terminal")
    parser.add_argument("--name", required=True, help="Display name")
    parser.add_argument("--type", choices=["PLUGIN", "ADMIN", "SYSTEM", "USER"], default="PLUGIN")
    parser.add_argument("--scopes", required=True, help="Comma-separated least-privilege scopes")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    scopes = sorted({item.strip() for item in args.scopes.split(",") if item.strip()})
    if not scopes:
        raise SystemExit("at least one scope is required")
    if "admin:*" in scopes and args.type != "ADMIN":
        raise SystemExit("admin:* can only be granted to an ADMIN principal")

    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode("utf-8")).digest()

    conn = await asyncpg.connect(dsn)
    try:
        async with conn.transaction():
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,$2,$3)
                ON CONFLICT (code) DO UPDATE SET display_name = EXCLUDED.display_name
                RETURNING id
                """,
                args.code,
                args.name,
                args.type,
            )
            await conn.execute(
                """
                INSERT INTO api_credentials(principal_id, token_hash, scopes)
                VALUES ($1,$2,$3)
                """,
                principal_id,
                token_hash,
                scopes,
            )
    finally:
        await conn.close()

    print("Credential created. Copy this token now; only its SHA-256 hash is stored.")
    print(f"principal={args.code}")
    print(f"scopes={','.join(scopes)}")
    print(f"token={token}")


if __name__ == "__main__":
    asyncio.run(main())
