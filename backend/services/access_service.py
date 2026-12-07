"""Role-based document access (FR-07).

Unknown roles get no access at all, so a missing or misspelled role can never widen visibility.
"""
from backend.core.config import get_settings
from database.models import DocumentRecord


def allowed_access_levels(role: str) -> list[str]:
    return list(get_settings().role_access_levels.get(role.lower().strip(), []))


def is_known_role(role: str) -> bool:
    return role.lower().strip() in get_settings().role_access_levels


def can_access(role: str, doc: DocumentRecord) -> bool:
    return str(doc.access_level) in allowed_access_levels(role)
