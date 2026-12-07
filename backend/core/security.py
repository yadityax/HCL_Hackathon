"""Caller identity.

Every protected request carries `Authorization: Bearer <token>` from /api/auth/login.
The token is looked up in the sessions table and the caller's role is read from the
user record on the server, so a client cannot choose its own role.
"""
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from backend.core.dependencies import get_auth_service
from backend.services.auth_service import AuthService
from database.models import Role


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    username: str
    full_name: str
    role: str


def bearer_token(authorization: Annotated[str | None, Header()] = None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in",
                            headers={"WWW-Authenticate": "Bearer"})
    return token.strip()


def get_current_user(
    token: Annotated[str, Depends(bearer_token)],
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> CurrentUser:
    user = auth.user_for_token(token)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired or invalid; please log in again",
                            headers={"WWW-Authenticate": "Bearer"})
    return CurrentUser(user.user_id, user.username, user.full_name, str(user.role))


def get_current_role(user: Annotated[CurrentUser, Depends(get_current_user)]) -> str:
    return user.role


def require_auditor(role: Annotated[str, Depends(get_current_role)]) -> str:
    if role != Role.AUDITOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This action requires the auditor role")
    return role
