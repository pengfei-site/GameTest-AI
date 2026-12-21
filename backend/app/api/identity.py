from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.identity.models import User, UserSession
from app.identity.service import (
    AuthService,
    IdentityRepository,
    OrganizationService,
    decode_access_token,
    token_digest,
)
from app.infrastructure.db.session import get_session

router = APIRouter(tags=["Identity"])
bearer = HTTPBearer(auto_error=False)
REFRESH_COOKIE = "gt_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class OrganizationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(pattern=r"^[a-z0-9-]{2,80}$")


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    session: UserSession


def _meta(request: Request) -> dict[str, str | None]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _organization(organization) -> dict[str, object]:
    return {
        "id": organization.id,
        "name": organization.name,
        "slug": organization.slug,
        "status": organization.status,
        "created_at": organization.created_at,
    }


def _cookie_secure(settings: Settings) -> bool:
    if settings.auth_cookie_secure is not None:
        return settings.auth_cookie_secure
    return settings.app_env in {"staging", "production"}


def _set_auth_response_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def _set_refresh_cookie(
    response: Response, refresh_token: str, expires_at: datetime, settings: Settings
) -> None:
    max_age = max(0, int((expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=refresh_token,
        max_age=max_age,
        expires=expires_at,
        path=REFRESH_COOKIE_PATH,
        secure=_cookie_secure(settings),
        httponly=True,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        secure=_cookie_secure(settings),
        httponly=True,
        samesite="strict",
    )


def _require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.url.netloc:
        raise HTTPException(status_code=403, detail="Cross-origin session request rejected")


async def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthenticatedPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        user_id, session_id = decode_access_token(settings, credentials.credentials)
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from None
    repository = IdentityRepository(session)
    db_session = await repository.session_by_id(session_id)
    if (
        db_session is None
        or db_session.user_id != user_id
        or db_session.revoked_at is not None
        or db_session.expires_at <= datetime.now(UTC)
        or db_session.token_hash != token_digest(credentials.credentials)
    ):
        raise HTTPException(status_code=401, detail="Session is invalid or revoked")
    user = await repository.user_by_id(user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="User is inactive")
    return AuthenticatedPrincipal(user=user, session=db_session)


def require_org_permission(permission_code: str):
    async def dependency(
        org_id: Annotated[UUID, Path()],
        principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
        session: Annotated[AsyncSession, Depends(get_session)],
    ) -> AuthenticatedPrincipal:
        allowed = await IdentityRepository(session).has_permission(
            principal.user.id, org_id, permission_code
        )
        if not allowed:
            raise HTTPException(status_code=404, detail="Organization not found")
        return principal

    return dependency


@router.post("/auth/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    token, expires_at, refresh_token, refresh_expires_at = await AuthService(
        session, settings
    ).login(str(payload.email), payload.password)
    _set_refresh_cookie(response, refresh_token, refresh_expires_at, settings)
    _set_auth_response_headers(response)
    return {
        "data": {"access_token": token, "token_type": "bearer", "expires_at": expires_at},
        "meta": _meta(request),
    }


@router.post("/auth/refresh")
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    _require_same_origin(request)
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh session is missing")
    token, expires_at, new_refresh_token, refresh_expires_at = await AuthService(
        session, settings
    ).refresh(refresh_token)
    _set_refresh_cookie(response, new_refresh_token, refresh_expires_at, settings)
    _set_auth_response_headers(response)
    return {
        "data": {"access_token": token, "token_type": "bearer", "expires_at": expires_at},
        "meta": _meta(request),
    }


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    _require_same_origin(request)
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    auth_service = AuthService(session, settings)
    if refresh_token:
        await auth_service.logout_by_refresh_token(refresh_token)
    elif credentials is not None and credentials.scheme.lower() == "bearer":
        user_id: UUID | None = None
        session_id: UUID | None = None
        try:
            user_id, session_id = decode_access_token(settings, credentials.credentials)
        except (jwt.InvalidTokenError, ValueError, KeyError):
            pass
        if user_id is not None and session_id is not None:
            user_session = await IdentityRepository(session).session_by_id(session_id)
            if (
                user_session is not None
                and user_session.user_id == user_id
                and user_session.revoked_at is None
                and user_session.expires_at > datetime.now(UTC)
                and user_session.token_hash == token_digest(credentials.credentials)
            ):
                await auth_service.logout(session_id)
    _clear_refresh_cookie(response, settings)
    _set_auth_response_headers(response)


@router.get("/me")
async def get_me(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> dict[str, object]:
    return {
        "data": {
            "id": principal.user.id,
            "email": principal.user.email_normalized,
            "display_name": principal.user.display_name,
        },
        "meta": _meta(request),
    }


@router.get("/organizations/{org_id}/me/permissions")
async def get_organization_permissions(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    permissions = await IdentityRepository(session).permissions_for_organization(
        principal.user.id, org_id
    )
    if permissions is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    role_code, permission_codes = permissions
    return {
        "data": {
            "organization_id": org_id,
            "role_code": role_code,
            "permission_codes": permission_codes,
        },
        "meta": _meta(request),
    }


@router.get("/me/organizations")
async def list_my_organizations(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    rows = await OrganizationService(session).list_for_user(principal.user.id)
    return {"data": [_organization(org) for org, _ in rows], "meta": _meta(request)}


@router.get("/organizations")
async def list_organizations(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    return await list_my_organizations(request, principal, session)


@router.post("/organizations", status_code=201)
async def create_organization(
    payload: OrganizationCreateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization = await OrganizationService(session).create_for_user(
        principal.user.id, payload.name, payload.slug
    )
    return {"data": _organization(organization), "meta": _meta(request)}
