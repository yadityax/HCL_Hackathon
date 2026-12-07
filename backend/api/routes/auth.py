"""Sign-up, login and logout."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.core.dependencies import get_auth_service
from backend.core.security import CurrentUser, bearer_token, get_current_user
from backend.schemas.auth import LoginRequest, LoginResponse, SignupRequest, UsernameCheck, UserOut
from backend.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSignupError,
    UsernameTakenError,
    username_problem,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

Auth = Annotated[AuthService, Depends(get_auth_service)]


@router.get("/username-available", response_model=UsernameCheck)
def username_available(auth: Auth, username: Annotated[str, Query(min_length=1, max_length=30)]):
    """Lets the sign-up form warn about a taken or invalid username before submitting."""
    problem = username_problem(username.strip())
    return UsernameCheck(username=username, available=problem is None and auth.username_available(username),
                         problem=problem)


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(request: SignupRequest, auth: Auth):
    try:
        user = auth.signup(request.full_name, request.username, request.password, request.role, request.auditor_code)
    except UsernameTakenError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    except InvalidSignupError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return UserOut.from_record(user)


@router.post("/login", response_model=LoginResponse)
def login(request: LoginRequest, auth: Auth):
    try:
        token, user = auth.login(request.username, request.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc))
    return LoginResponse(token=token, user=UserOut.from_record(user))


@router.get("/me", response_model=UserOut)
def me(user: Annotated[CurrentUser, Depends(get_current_user)], auth: Auth):
    return UserOut.from_record(auth.users.get(user.user_id))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(token: Annotated[str, Depends(bearer_token)], auth: Auth):
    auth.logout(token)
