from typing import Literal

from pydantic import BaseModel, Field

from database.models import UserRecord


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=1, max_length=200)
    role: Literal["employee", "auditor"]
    auditor_code: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=30)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    user_id: str
    username: str
    full_name: str
    role: str
    created_at: str

    @classmethod
    def from_record(cls, user: UserRecord) -> "UserOut":
        return cls(user_id=user.user_id, username=user.username, full_name=user.full_name,
                   role=str(user.role), created_at=user.created_at)


class LoginResponse(BaseModel):
    token: str
    user: UserOut


class UsernameCheck(BaseModel):
    username: str
    available: bool
    problem: str | None = None
