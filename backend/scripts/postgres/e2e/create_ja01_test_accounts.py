from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

ORGANIZATION_ID = UUID("8e7fe89e-3b79-4f13-afff-e8162c151da1")
ORGANIZATION_NAME = "GameTest AI"
EXPECTED_DATABASE = "gametest_ai_e2e"
EXPECTED_LOGIN_ROLE = "gametest_e2e_migrator"
EXPECTED_EFFECTIVE_ROLE = "gametest_e2e_owner"
PASSWORD_HASHER = PasswordHasher()
EMAIL_ADAPTER = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class AccountSpec:
    email: str
    display_name: str
    role_code: str


ACCOUNT_SPECS = (
    AccountSpec("ja01.admin@gametest-ai.example.com", "JA01 Admin", "admin"),
    AccountSpec("ja01.testlead@gametest-ai.example.com", "JA01 Test Lead", "test_lead"),
    AccountSpec("ja01.tester@gametest-ai.example.com", "JA01 Tester", "tester"),
    AccountSpec("ja01.viewer@gametest-ai.example.com", "JA01 Viewer", "viewer"),
)


class PreflightError(RuntimeError):
    """A fail-closed condition detected before or during account creation."""


def validate_account_specs(specs: tuple[AccountSpec, ...] = ACCOUNT_SPECS) -> None:
    if len(specs) != 4 or len({item.email for item in specs}) != 4:
        raise ValueError("JA-01 requires exactly four unique account emails.")
    if {item.role_code for item in specs} != {"admin", "test_lead", "tester", "viewer"}:
        raise ValueError("JA-01 role codes do not match the approved matrix.")
    for item in specs:
        normalized = str(EMAIL_ADAPTER.validate_python(item.email))
        if normalized != item.email or item.email != item.email.casefold():
            raise ValueError("JA-01 emails must be normalized lowercase EmailStr values.")


def generate_initial_credentials(
    specs: tuple[AccountSpec, ...] = ACCOUNT_SPECS,
) -> list[dict[str, str]]:
    validate_account_specs(specs)
    passwords = [secrets.token_urlsafe(32) for _ in specs]
    if len(set(passwords)) != len(passwords):
        raise RuntimeError("Password generator returned a duplicate value.")
    return [
        {
            "email": item.email,
            "display_name": item.display_name,
            "role": item.role_code,
            "password": password,
        }
        for item, password in zip(specs, passwords, strict=True)
    ]


def hash_initial_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def parse_expected_owner_user_id(value: str | None) -> UUID:
    if not value:
        raise PreflightError(
            "JA01_EXPECTED_OWNER_USER_ID must identify the confirmed existing Owner."
        )
    try:
        owner_user_id = UUID(value)
    except ValueError as exc:
        raise PreflightError("JA01_EXPECTED_OWNER_USER_ID must be a valid UUID.") from exc
    if str(owner_user_id) != value.casefold():
        raise PreflightError("JA01_EXPECTED_OWNER_USER_ID must use canonical UUID format.")
    return owner_user_id


def validate_owner_identity(actual_user_id: UUID, expected_user_id: UUID) -> None:
    if actual_user_id != expected_user_id:
        raise PreflightError(
            "Organization Owner user does not match the explicitly confirmed Owner identity."
        )


def validate_credentials_path(path: Path) -> Path:
    resolved = path.resolve()
    if (
        resolved.parent.parent.name != "credentials"
        or resolved.parent.parent.parent.name != "postgres-e2e"
        or resolved.parent.parent.parent.parent.name != "artifacts"
    ):
        raise PreflightError("Credential output must be under artifacts/postgres-e2e/credentials.")
    if resolved.exists():
        raise PreflightError("Credential output already exists; refusing to overwrite it.")
    if not resolved.parent.is_dir():
        raise PreflightError("Protected credential directory does not exist.")
    return resolved


def write_credentials_file(path: Path, credentials: list[dict[str, str]]) -> None:
    payload = {
        "purpose": "JA-01 local E2E initial credentials",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "warning": "Local-only secret file. Do not commit, upload, or paste into chat.",
        "accounts": credentials,
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


async def create_accounts(
    database_url: str, credentials_path: Path, expected_owner_user_id: UUID
) -> dict[str, Any]:
    credentials = generate_initial_credentials()
    password_hashes = [hash_initial_password(item["password"]) for item in credentials]
    write_credentials_file(credentials_path, credentials)
    engine = create_async_engine(database_url, poolclass=NullPool, pool_pre_ping=True)
    committed = False
    try:
        async with engine.begin() as connection:
            identity = (
                (
                    await connection.execute(
                        text("""
                SELECT current_database() AS database_name,
                       session_user AS login_role, current_user AS effective_role,
                       current_setting('transaction_read_only') AS read_only,
                       pg_has_role(session_user, 'gametest_e2e_owner', 'SET') AS can_set_owner,
                       to_regclass('public.alembic_version') IS NOT NULL AS has_alembic_version
            """)
                    )
                )
                .mappings()
                .one()
            )
            if identity["database_name"] != EXPECTED_DATABASE:
                raise PreflightError("Connected database is not the approved local E2E database.")
            if identity["login_role"] != EXPECTED_LOGIN_ROLE:
                raise PreflightError("Connected login role is not the approved Migrator role.")
            if identity["effective_role"] != EXPECTED_LOGIN_ROLE:
                raise PreflightError("Unexpected effective role before SET LOCAL ROLE.")
            if identity["read_only"] != "off":
                raise PreflightError(
                    "Database transaction is read-only; refusing account creation."
                )
            if not identity["can_set_owner"] or not identity["has_alembic_version"]:
                raise PreflightError(
                    "Migrator role capability or Alembic version table is invalid."
                )

            other_sessions = await connection.scalar(
                text("""
                SELECT count(*) FROM pg_stat_activity
                WHERE datname = current_database()
                  AND backend_type = 'client backend' AND pid <> pg_backend_pid()
            """)
            )
            if other_sessions:
                raise PreflightError(
                    "Other database client sessions are connected; stop all writers."
                )

            await connection.exec_driver_sql('SET LOCAL ROLE "gametest_e2e_owner"')
            effective = (
                (
                    await connection.execute(
                        text("""
                SELECT current_user AS effective_role,
                       current_setting('transaction_read_only') AS read_only
            """)
                    )
                )
                .mappings()
                .one()
            )
            if (
                effective["effective_role"] != EXPECTED_EFFECTIVE_ROLE
                or effective["read_only"] != "off"
            ):
                raise PreflightError(
                    "SET LOCAL ROLE did not establish the writable E2E Owner context."
                )

            migration_rows = (
                (
                    await connection.execute(
                        text("SELECT version_num FROM public.alembic_version ORDER BY version_num")
                    )
                )
                .scalars()
                .all()
            )
            if len(migration_rows) != 1 or not migration_rows[0]:
                raise PreflightError("Alembic must have exactly one current migration head.")

            organization = (
                (
                    await connection.execute(
                        text("""
                SELECT id, name, status FROM public.organizations WHERE id = :organization_id
            """),
                        {"organization_id": ORGANIZATION_ID},
                    )
                )
                .mappings()
                .one_or_none()
            )
            if (
                organization is None
                or organization["name"] != ORGANIZATION_NAME
                or organization["status"] != "active"
            ):
                raise PreflightError("Approved GameTest AI organization is missing or inactive.")

            owner_rows = (
                (
                    await connection.execute(
                        text("""
                SELECT m.id, m.user_id, m.role_id, r.code AS role_code, m.status,
                       u.status AS user_status
                FROM public.memberships m
                JOIN public.roles r ON r.id = m.role_id
                JOIN public.users u ON u.id = m.user_id
                WHERE m.organization_id = :organization_id
                ORDER BY m.created_at, m.id
            """),
                        {"organization_id": ORGANIZATION_ID},
                    )
                )
                .mappings()
                .all()
            )
            if len(owner_rows) != 1:
                raise PreflightError(
                    "Membership baseline changed; expected only the confirmed Owner."
                )
            owner = owner_rows[0]
            validate_owner_identity(owner["user_id"], expected_owner_user_id)
            if (
                owner["role_code"] != "owner"
                or owner["status"] != "active"
                or owner["user_status"] != "active"
            ):
                raise PreflightError(
                    "Existing Owner user and membership must both be active with the Owner role."
                )

            role_rows = (
                (
                    await connection.execute(
                        text("""
                SELECT id, code FROM public.roles
                WHERE is_system IS TRUE AND organization_id IS NULL
                  AND code IN ('admin', 'test_lead', 'tester', 'viewer')
            """)
                    )
                )
                .mappings()
                .all()
            )
            role_ids = {row["code"]: row["id"] for row in role_rows}
            if set(role_ids) != {"admin", "test_lead", "tester", "viewer"}:
                raise PreflightError("Required system roles are missing or out of scope.")

            role_count_before = await connection.scalar(text("SELECT count(*) FROM public.roles"))
            org_count_before = await connection.scalar(
                text("SELECT count(*) FROM public.organizations")
            )
            session_count_before = await connection.scalar(
                text("SELECT count(*) FROM public.user_sessions")
            )

            for account in credentials:
                existing = await connection.scalar(
                    text("SELECT id FROM public.users WHERE email_normalized = :email"),
                    {"email": account["email"]},
                )
                if existing is not None:
                    raise PreflightError(
                        "Email is already registered; refusing to reuse or modify it: "
                        f"{account['email']}"
                    )

            inserted_user_ids: list[UUID] = []
            joined_at = datetime.now(UTC)
            for account, password_hash in zip(credentials, password_hashes, strict=True):
                user_id = uuid4()
                inserted_user_ids.append(user_id)
                await connection.execute(
                    text("""
                    INSERT INTO public.users
                        (
                            id, email_normalized, password_hash, display_name,
                            status, email_verified_at
                        )
                    VALUES (:id, :email, :password_hash, :display_name, 'active', NULL)
                """),
                    {
                        "id": user_id,
                        "email": account["email"],
                        "password_hash": password_hash,
                        "display_name": account["display_name"],
                    },
                )
                await connection.execute(
                    text("""
                    INSERT INTO public.memberships
                        (id, organization_id, user_id, role_id, status, joined_at)
                    VALUES (:id, :organization_id, :user_id, :role_id, 'active', :joined_at)
                """),
                    {
                        "id": uuid4(),
                        "organization_id": ORGANIZATION_ID,
                        "user_id": user_id,
                        "role_id": role_ids[account["role"]],
                        "joined_at": joined_at,
                    },
                )

            readback = (
                (
                    await connection.execute(
                        text("""
                SELECT u.email_normalized, u.display_name, u.status, u.email_verified_at,
                       m.status AS membership_status, r.code AS role_code
                FROM public.users u
                JOIN public.memberships m ON m.user_id = u.id
                JOIN public.roles r ON r.id = m.role_id
                WHERE m.organization_id = :organization_id
                  AND u.email_normalized IN (
                    'ja01.admin@gametest-ai.example.com',
                    'ja01.testlead@gametest-ai.example.com',
                    'ja01.tester@gametest-ai.example.com',
                    'ja01.viewer@gametest-ai.example.com'
                  )
                ORDER BY u.email_normalized
            """),
                        {"organization_id": ORGANIZATION_ID},
                    )
                )
                .mappings()
                .all()
            )
            expected = {(a["email"], a["display_name"], a["role"]) for a in credentials}
            actual = {(r["email_normalized"], r["display_name"], r["role_code"]) for r in readback}
            if len(readback) != 4 or actual != expected:
                raise PreflightError("Post-insert account and membership readback did not match.")
            if any(
                r["status"] != "active"
                or r["membership_status"] != "active"
                or r["email_verified_at"] is not None
                for r in readback
            ):
                raise PreflightError("Post-insert status or email verification invariant failed.")

            if (
                await connection.scalar(text("SELECT count(*) FROM public.roles"))
                != role_count_before
            ):
                raise PreflightError("Role count changed unexpectedly.")
            if (
                await connection.scalar(text("SELECT count(*) FROM public.organizations"))
                != org_count_before
            ):
                raise PreflightError("Organization count changed unexpectedly.")
            if (
                await connection.scalar(text("SELECT count(*) FROM public.user_sessions"))
                != session_count_before
            ):
                raise PreflightError("User session count changed unexpectedly.")
            for user_id in inserted_user_ids:
                count = await connection.scalar(
                    text("SELECT count(*) FROM public.user_sessions WHERE user_id = :user_id"),
                    {"user_id": user_id},
                )
                if count != 0:
                    raise PreflightError("Unexpected session was created for a new test account.")

            owner_after = (
                (
                    await connection.execute(
                        text("""
                SELECT m.id, m.user_id, m.role_id, r.code AS role_code, m.status,
                       u.status AS user_status
                FROM public.memberships m
                JOIN public.roles r ON r.id = m.role_id
                JOIN public.users u ON u.id = m.user_id
                WHERE m.organization_id = :organization_id AND m.user_id = :owner_user_id
            """),
                        {
                            "organization_id": ORGANIZATION_ID,
                            "owner_user_id": owner["user_id"],
                        },
                    )
                )
                .mappings()
                .one_or_none()
            )
            if owner_after is None or any(
                owner_after[key] != owner[key]
                for key in ("id", "user_id", "role_id", "role_code", "status", "user_status")
            ):
                raise PreflightError("Existing Owner membership changed unexpectedly.")

        committed = True
        return {
            "database": EXPECTED_DATABASE,
            "login_role": EXPECTED_LOGIN_ROLE,
            "effective_role": EXPECTED_EFFECTIVE_ROLE,
            "migration_version": migration_rows[0],
            "organization_id": str(ORGANIZATION_ID),
            "created_users": 4,
            "created_memberships": 4,
            "created_roles": 0,
            "created_organizations": 0,
            "created_sessions": 0,
        }
    finally:
        try:
            await engine.dispose()
        except Exception:
            if not committed:
                raise


async def async_main() -> int:
    database_url = os.environ.get("APP_MIGRATION_DATABASE_URL")
    credential_value = os.environ.get("JA01_CREDENTIALS_FILE")
    expected_owner_value = os.environ.get("JA01_EXPECTED_OWNER_USER_ID")
    if not database_url or not credential_value or not expected_owner_value:
        print(
            "JA01_CREATE_FAIL: Required connection, credential-file, or confirmed Owner "
            "identity environment is missing."
        )
        return 2
    credential_path: Path | None = None
    try:
        expected_owner_user_id = parse_expected_owner_user_id(expected_owner_value)
        credential_path = validate_credentials_path(Path(credential_value))
        result = await create_accounts(database_url, credential_path, expected_owner_user_id)
    except PreflightError as exc:
        if credential_path is not None:
            credential_path.unlink(missing_ok=True)
        print(f"JA01_CREATE_BLOCKED: {exc}")
        return 1
    except Exception as exc:
        print(
            f"JA01_CREATE_OUTCOME_UNCONFIRMED: {type(exc).__name__}; "
            "the credential file is retained. Verify database state before retrying."
        )
        if credential_path is not None:
            print(f"initial_credentials_file={credential_path}")
        return 1
    except BaseException as exc:
        print(
            f"JA01_CREATE_INTERRUPTED: {type(exc).__name__}; "
            "the credential file is retained. Verify database state before retrying."
        )
        if credential_path is not None:
            print(f"initial_credentials_file={credential_path}")
        return 130
    print("JA01_CREATE_PASS")
    for key, value in result.items():
        print(f"{key}={value}")
    print(f"initial_credentials_file={credential_path}")
    print("Keep this file local and protected; do not paste or commit its contents.")
    return 0


def main() -> None:
    sys.exit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
