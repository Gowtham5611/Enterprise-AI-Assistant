"""Centralized document permission enforcement used by DB, vector search, cache, MCP, and agents."""

import uuid
from typing import Any

from sqlalchemy import Select, exists, or_, select

from app.db.models import Document, DocumentAccess, User


def can_access_document(
    user: User,
    document: Document,
    access_entries: list[DocumentAccess] | None = None,
) -> bool:
    """Return True if the user is authorized to view or retrieve from `document`."""
    if user.role == "admin":
        return True
    if document.owner_id == user.id:
        return True

    vis = document.visibility
    if vis == "company":
        return True
    if vis == "department":
        return document.department == user.department
    if vis == "custom_roles":
        entries = access_entries if access_entries is not None else (document.access_entries or [])
        for entry in entries:
            if entry.user_id and entry.user_id == user.id:
                return True
            if entry.role and entry.role == user.role:
                return True
        return False
    # "private" or unknown visibility
    return False


def apply_document_access_filter(stmt: Select[Any], user: User) -> Select[Any]:
    """Filter a SQLAlchemy Document SELECT statement to only documents accessible by `user`."""
    if user.role == "admin":
        return stmt

    custom_access_exists = exists(
        select(DocumentAccess.id).where(
            DocumentAccess.document_id == Document.id,
            or_(
                DocumentAccess.user_id == user.id,
                DocumentAccess.role == user.role,
            ),
        )
    )

    return stmt.where(
        or_(
            Document.owner_id == user.id,
            Document.visibility == "company",
            (Document.visibility == "department") & (Document.department == user.department),
            (Document.visibility == "custom_roles") & custom_access_exists,
        )
    )


def get_permission_scope_key(user: User) -> str:
    """Return a deterministic cache-scoping key for a user's permission set."""
    if user.role == "admin":
        return "scope:admin"
    return f"scope:role={user.role}:dept={user.department}:uid={user.id}"


def build_qdrant_permission_filter(
    user: User,
    document_ids: list[uuid.UUID | str] | None = None,
) -> Any:
    """Build a Qdrant Filter enforcing document permissions on every vector query."""
    from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

    must_conditions: list[Any] = []
    if document_ids:
        must_conditions.append(
            FieldCondition(
                key="document_id",
                match=MatchAny(any=[str(d) for d in document_ids]),
            )
        )

    if user.role == "admin":
        return Filter(must=must_conditions) if must_conditions else None

    should_conditions: list[Any] = [
        FieldCondition(key="owner_id", match=MatchValue(value=str(user.id))),
        FieldCondition(key="visibility", match=MatchValue(value="company")),
        Filter(
            must=[
                FieldCondition(key="visibility", match=MatchValue(value="department")),
                FieldCondition(key="department", match=MatchValue(value=user.department)),
            ]
        ),
        Filter(
            must=[
                FieldCondition(key="visibility", match=MatchValue(value="custom_roles")),
                FieldCondition(key="allowed_roles", match=MatchAny(any=[user.role, str(user.id)])),
            ]
        ),
    ]

    return Filter(must=must_conditions, should=should_conditions)
