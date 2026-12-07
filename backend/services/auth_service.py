"""Accounts and login sessions.

- Usernames are unique (case-insensitive). Passwords must be at least 8 characters with a
  letter and a digit. Passwords are stored only as salted scrypt hashes.
- Creating an auditor account requires the AUDITOR_SIGNUP_CODE from .env, so nobody can
  give themselves access to restricted documents.
- Login returns a random bearer token; only its SHA-256 hash is stored, and it expires
  after SESSION_TTL_HOURS. The role used for access control is read from the user record,
  never from the client.
"""
import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from backend.core.config import Settings, get_settings
from database.models import Role, SessionRecord, UserRecord
from database.repositories import SessionRepository, UserRepository, new_id

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1


class AuthError(ValueError):
    """Base class for account errors; the message is safe to show to the user."""


class UsernameTakenError(AuthError):
    pass


class InvalidSignupError(AuthError):
    pass


class InvalidCredentialsError(AuthError):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def password_problems(password: str) -> list[str]:
    """Human-readable reasons a password is too weak (empty list = acceptable)."""
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if not re.search(r"[A-Za-z]", password):
        problems.append("at least one letter")
    if not re.search(r"\d", password):
        problems.append("at least one number")
    return problems


def username_problem(username: str) -> str | None:
    if not USERNAME_RE.match(username):
        return "Username must be 3-30 characters: letters, numbers, dot, dash or underscore."
    return None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AuthService:
    def __init__(
        self,
        settings: Settings | None = None,
        users: UserRepository | None = None,
        sessions: SessionRepository | None = None,
    ):
        self.settings = settings or get_settings()
        self.users = users or UserRepository(self.settings.sqlite_path)
        self.sessions = sessions or SessionRepository(self.settings.sqlite_path)

    def username_available(self, username: str) -> bool:
        return not self.users.username_exists(username)

    def signup(self, full_name: str, username: str, password: str, role: str, auditor_code: str = "") -> UserRecord:
        full_name, username = full_name.strip(), username.strip()
        if not full_name:
            raise InvalidSignupError("Please enter your name.")
        if problem := username_problem(username):
            raise InvalidSignupError(problem)
        if problems := password_problems(password):
            raise InvalidSignupError("Password needs " + ", ".join(problems) + ".")
        if role not in (Role.EMPLOYEE, Role.AUDITOR):
            raise InvalidSignupError("Role must be employee or auditor.")
        if role == Role.AUDITOR:
            code = self.settings.auditor_signup_code
            if not code or not hmac.compare_digest(auditor_code.strip(), code):
                raise InvalidSignupError("Invalid auditor access code.")
        if self.users.username_exists(username):
            raise UsernameTakenError(f"Username '{username}' is already taken.")

        user = UserRecord(
            user_id=new_id(), username=username, full_name=full_name,
            password_hash=hash_password(password), role=Role(role),
        )
        try:
            return self.users.insert(user)
        except Exception as exc:  # race: same username inserted concurrently
            if self.users.username_exists(username):
                raise UsernameTakenError(f"Username '{username}' is already taken.") from exc
            raise

    def login(self, username: str, password: str) -> tuple[str, UserRecord]:
        """Return (token, user). The same error is raised for unknown user and wrong password."""
        user = self.users.get_by_username(username)
        if user is None or not verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Incorrect username or password.")
        token = secrets.token_urlsafe(32)
        now = _now()
        self.sessions.delete_expired(now.isoformat(timespec="seconds"))
        self.sessions.insert(SessionRecord(
            token_hash=_token_hash(token), user_id=user.user_id,
            created_at=now.isoformat(timespec="seconds"),
            expires_at=(now + timedelta(hours=self.settings.session_ttl_hours)).isoformat(timespec="seconds"),
        ))
        return token, user

    def user_for_token(self, token: str) -> UserRecord | None:
        if not token:
            return None
        return self.sessions.get_active_user(_token_hash(token), _now().isoformat(timespec="seconds"))

    def logout(self, token: str) -> None:
        self.sessions.delete(_token_hash(token))
