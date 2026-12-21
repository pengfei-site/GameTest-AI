import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.identity.models import (
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    UserSession,
)

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_access_token(settings: Settings, user_id: UUID, session_id: UUID) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.auth_access_token_ttl_minutes)
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": uuid4().hex,
        "iat": now,
        "exp": expires_at,
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
    }
    token = jwt.encode(claims, settings.auth_jwt_secret.get_secret_value(), algorithm="HS256")
    return token, expires_at


def decode_access_token(settings: Settings, token: str) -> tuple[UUID, UUID]:
    claims = jwt.decode(
        token,
        settings.auth_jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.auth_jwt_audience,
        issuer=settings.auth_jwt_issuer,
        options={"require": ["sub", "sid", "iat", "exp", "iss", "aud"]},
    )
    return UUID(claims["sub"]), UUID(claims["sid"])


class IdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def user_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email_normalized == email))
        return result.scalar_one_or_none()

    async def user_by_id(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def session_by_id(self, session_id: UUID) -> UserSession | None:
        return await self.session.get(UserSession, session_id)

    async def session_by_refresh_hash(self, refresh_hash: str) -> UserSession | None:
        result = await self.session.execute(
            select(UserSession)
            .where(UserSession.refresh_token_hash == refresh_hash)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def system_role(self, code: str) -> Role | None:
        result = await self.session.execute(
            select(Role).where(
                Role.code == code, Role.organization_id.is_(None), Role.is_system.is_(True)
            )
        )
        return result.scalar_one_or_none()

    async def memberships_for_user(self, user_id: UUID) -> list[tuple[Organization, Membership]]:
        result = await self.session.execute(
            select(Organization, Membership)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(
                Membership.user_id == user_id,
                Membership.status == "active",
                Organization.status == "active",
            )
            .order_by(Organization.name, Organization.id)
        )
        return [(organization, membership) for organization, membership in result]

    async def permissions_for_organization(
        self, user_id: UUID, organization_id: UUID
    ) -> tuple[str, list[str]] | None:
        membership = await self.session.scalar(
            select(Membership)
            .join(Organization, Organization.id == Membership.organization_id)
            .join(Role, Role.id == Membership.role_id)
            .where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.status == "active",
                Organization.status == "active",
                (Role.organization_id.is_(None) | (Role.organization_id == organization_id)),
            )
        )
        if membership is None:
            return None
        role = await self.session.get(Role, membership.role_id)
        if role is None:
            return None
        result = await self.session.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
            .order_by(Permission.code)
        )
        return role.code, list(result.scalars())

    async def has_permission(
        self, user_id: UUID, organization_id: UUID, permission_code: str
    ) -> bool:
        result = await self.session.execute(
            select(Membership.id)
            .join(Role, Role.id == Membership.role_id)
            .join(RolePermission, RolePermission.role_id == Role.id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(
                Membership.user_id == user_id,
                Membership.organization_id == organization_id,
                Membership.status == "active",
                Organization.status == "active",
                Permission.code == permission_code,
                (Role.organization_id.is_(None) | (Role.organization_id == organization_id)),
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repository = IdentityRepository(session)

    def _new_credentials(self, user_id: UUID, session_id: UUID) -> tuple[str, datetime, str]:
        access_token, access_expires_at = issue_access_token(self.settings, user_id, session_id)
        refresh_token = secrets.token_urlsafe(48)
        return access_token, access_expires_at, refresh_token

    async def login(self, email: str, password: str) -> tuple[str, datetime, str, datetime]:
        user = await self.repository.user_by_email(email.strip().casefold())
        if (
            user is None
            or user.status != "active"
            or not verify_password(user.password_hash, password)
        ):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        session_id = uuid4()
        access_token, access_expires_at, refresh_token = self._new_credentials(user.id, session_id)
        refresh_expires_at = datetime.now(UTC) + timedelta(
            days=self.settings.auth_refresh_token_ttl_days
        )
        self.session.add(
            UserSession(
                id=session_id,
                user_id=user.id,
                token_hash=token_digest(access_token),
                refresh_token_hash=token_digest(refresh_token),
                expires_at=refresh_expires_at,
            )
        )
        await self.session.commit()
        return access_token, access_expires_at, refresh_token, refresh_expires_at

    async def refresh(self, refresh_token: str) -> tuple[str, datetime, str, datetime]:
        user_session = await self.repository.session_by_refresh_hash(token_digest(refresh_token))
        now = datetime.now(UTC)
        if (
            user_session is None
            or user_session.revoked_at is not None
            or user_session.expires_at <= now
        ):
            raise HTTPException(status_code=401, detail="Refresh session is invalid or expired")
        user = await self.repository.user_by_id(user_session.user_id)
        if user is None or user.status != "active":
            raise HTTPException(status_code=401, detail="User is inactive")
        access_token, access_expires_at, new_refresh_token = self._new_credentials(
            user.id, user_session.id
        )
        refresh_expires_at = now + timedelta(days=self.settings.auth_refresh_token_ttl_days)
        user_session.token_hash = token_digest(access_token)
        user_session.refresh_token_hash = token_digest(new_refresh_token)
        user_session.expires_at = refresh_expires_at
        user_session.last_seen_at = now
        await self.session.commit()
        return access_token, access_expires_at, new_refresh_token, refresh_expires_at

    async def logout(self, session_id: UUID) -> None:
        user_session = await self.repository.session_by_id(session_id)
        if user_session is not None and user_session.revoked_at is None:
            user_session.revoked_at = datetime.now(UTC)
            user_session.refresh_token_hash = None
            await self.session.commit()

    async def logout_by_refresh_token(self, refresh_token: str) -> None:
        user_session = await self.repository.session_by_refresh_hash(token_digest(refresh_token))
        if user_session is not None and user_session.revoked_at is None:
            user_session.revoked_at = datetime.now(UTC)
            user_session.refresh_token_hash = None
            await self.session.commit()


class OrganizationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = IdentityRepository(session)

    async def list_for_user(self, user_id: UUID) -> list[tuple[Organization, Membership]]:
        return await self.repository.memberships_for_user(user_id)

    async def create_for_user(self, user_id: UUID, name: str, slug: str) -> Organization:
        owner_role = await self.repository.system_role("owner")
        if owner_role is None:
            raise RuntimeError("System role seed is missing; apply database migrations first")
        organization = Organization(name=name.strip(), slug=slug.strip().lower())
        try:
            self.session.add(organization)
            await self.session.flush()
            self.session.add(
                Membership(
                    organization_id=organization.id,
                    user_id=user_id,
                    role_id=owner_role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                )
            )
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(status_code=409, detail="Organization slug already exists") from exc
        await self.session.refresh(organization)
        return organization
