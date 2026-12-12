"""Core backend service layer for support ticket operations."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import secrets
from typing import Any, Iterator, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from database.connection import DatabaseConnectionError, get_db_session
from database.models import Ticket
from services.auth_service import (
    AuthenticatedIdentity,
    AuthorizationError,
    require_admin,
    require_authenticated_customer,
)
from utils.constants import (
    ADMIN_UPDATABLE_FIELDS,
    CUSTOMER_UPDATABLE_FIELDS,
    DEFAULT_PAGE_SIZE,
    DEFAULT_TICKET_PRIORITY,
    DEFAULT_TICKET_STATUS,
    MAX_TICKET_GENERATION_ATTEMPTS,
    RESTRICTED_CUSTOMER_FIELDS,
    TICKET_NUMBER_PREFIX,
)
from utils.validators import (
    ValidationError,
    validate_category,
    validate_customer_email,
    validate_customer_name,
    validate_description,
    validate_pagination,
    validate_priority,
    validate_status,
    validate_subject,
    validate_ticket_number,
)


class TicketServiceError(Exception):
    """Base exception for ticket service failures."""


class TicketNotFoundError(TicketServiceError):
    """Raised when the requested ticket does not exist."""


class DuplicateTicketError(TicketServiceError):
    """Raised when a unique ticket number cannot be allocated."""


class TicketDatabaseError(TicketServiceError):
    """Raised when a database operation fails without exposing credentials."""


@contextmanager
def _session_scope(session: Optional[Session] = None) -> Iterator[Session]:
    """Yield an injected SQLAlchemy session or manage a pooled session."""
    if session is not None:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
    else:
        with get_db_session() as managed_session:
            yield managed_session


def generate_ticket_number() -> str:
    """Generate a unique human-readable ticket number (e.g., TKT-20261212-A1B2C3)."""
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    random_part = secrets.token_hex(3).upper()
    return f"{TICKET_NUMBER_PREFIX}-{date_part}-{random_part}"


def serialize_ticket(ticket: Ticket) -> dict[str, Any]:
    """Convert a ``Ticket`` ORM model instance into a JSON-serializable dictionary."""
    return {
        "id": ticket.id,
        "ticket_number": ticket.ticket_number,
        "customer_name": ticket.customer_name,
        "customer_email": ticket.customer_email,
        "subject": ticket.subject,
        "description": ticket.description,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


def _fetch_ticket_by_number(db: Session, ticket_number: str) -> Ticket:
    """Fetch a single ticket by normalized ticket number or raise TicketNotFoundError."""
    normalized_number = validate_ticket_number(ticket_number)
    stmt = select(Ticket).where(Ticket.ticket_number == normalized_number)
    ticket = db.execute(stmt).scalar_one_or_none()
    if ticket is None:
        raise TicketNotFoundError(f"Ticket '{normalized_number}' was not found.")
    return ticket


def _verify_ticket_ownership(ticket: Ticket, validated_email: str) -> None:
    """Ensure the ticket belongs to the authenticated customer email."""
    if ticket.customer_email.lower() != validated_email.lower():
        raise AuthorizationError(
            "You do not have permission to access or modify this ticket."
        )


def create_ticket(
    customer_name: str,
    customer_email: str,
    subject: str,
    description: str,
    category: str,
    priority: str = DEFAULT_TICKET_PRIORITY,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Validate inputs, persist a new ticket in PostgreSQL, and return its details."""
    clean_name = validate_customer_name(customer_name)
    clean_email = validate_customer_email(customer_email)
    clean_subject = validate_subject(subject)
    clean_description = validate_description(description)
    clean_category = validate_category(category)
    clean_priority = validate_priority(priority)

    if auth_context is not None:
        require_authenticated_customer(auth_context, expected_email=clean_email)

    try:
        with _session_scope(session) as db:
            for _ in range(MAX_TICKET_GENERATION_ATTEMPTS):
                now = datetime.now(timezone.utc)
                ticket = Ticket(
                    ticket_number=generate_ticket_number(),
                    customer_name=clean_name,
                    customer_email=clean_email,
                    subject=clean_subject,
                    description=clean_description,
                    category=clean_category,
                    priority=clean_priority,
                    status=DEFAULT_TICKET_STATUS,
                    created_at=now,
                    updated_at=now,
                )
                db.add(ticket)
                try:
                    db.commit()
                    db.refresh(ticket)
                    return serialize_ticket(ticket)
                except IntegrityError:
                    db.rollback()

            raise DuplicateTicketError(
                "Unable to allocate a unique ticket number after multiple attempts."
            )
    except (ValidationError, AuthorizationError, DuplicateTicketError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while creating the support ticket."
        ) from None


def get_ticket(
    ticket_number: str,
    customer_email: str,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Retrieve full details of a ticket owned by an authenticated customer."""
    clean_email = validate_customer_email(customer_email)
    require_authenticated_customer(auth_context, expected_email=clean_email)
    clean_number = validate_ticket_number(ticket_number)

    try:
        with _session_scope(session) as db:
            ticket = _fetch_ticket_by_number(db, clean_number)
            _verify_ticket_ownership(ticket, clean_email)
            return serialize_ticket(ticket)
    except (ValidationError, AuthorizationError, TicketNotFoundError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while retrieving the support ticket."
        ) from None


def update_ticket(
    ticket_number: str,
    customer_email: str,
    updates: Mapping[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Update permitted fields on a ticket owned by an authenticated customer.

    Customers may update only ``subject``, ``description``, and ``category``.
    Attempts to modify restricted fields (such as ``status``, ``priority``,
    ``ticket_number``, or customer ownership) are rejected.
    """
    clean_email = validate_customer_email(customer_email)
    require_authenticated_customer(auth_context, expected_email=clean_email)
    clean_number = validate_ticket_number(ticket_number)

    if not isinstance(updates, Mapping) or not updates:
        raise ValidationError("Updates must be a non-empty dictionary.")

    restricted_attempted = sorted(set(updates.keys()) & RESTRICTED_CUSTOMER_FIELDS)
    if restricted_attempted:
        raise AuthorizationError(
            "Customers cannot modify restricted field(s): "
            f"{', '.join(restricted_attempted)}."
        )

    unsupported_fields = sorted(set(updates.keys()) - CUSTOMER_UPDATABLE_FIELDS)
    if unsupported_fields:
        raise ValidationError(
            f"Unsupported update field(s): {', '.join(unsupported_fields)}."
        )

    validated_updates: dict[str, str] = {}
    if "subject" in updates:
        validated_updates["subject"] = validate_subject(updates["subject"])
    if "description" in updates:
        validated_updates["description"] = validate_description(
            updates["description"]
        )
    if "category" in updates:
        validated_updates["category"] = validate_category(updates["category"])

    try:
        with _session_scope(session) as db:
            ticket = _fetch_ticket_by_number(db, clean_number)
            _verify_ticket_ownership(ticket, clean_email)

            for field_name, field_value in validated_updates.items():
                setattr(ticket, field_name, field_value)
            ticket.updated_at = datetime.now(timezone.utc)

            db.commit()
            db.refresh(ticket)
            return serialize_ticket(ticket)
    except (ValidationError, AuthorizationError, TicketNotFoundError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while updating the support ticket."
        ) from None


def admin_update_ticket(
    ticket_number: str,
    updates: Mapping[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Allow an authenticated administrator to update ticket status, priority, or details."""
    require_admin(auth_context)
    clean_number = validate_ticket_number(ticket_number)

    if not isinstance(updates, Mapping) or not updates:
        raise ValidationError("Updates must be a non-empty dictionary.")

    unsupported_fields = sorted(set(updates.keys()) - ADMIN_UPDATABLE_FIELDS)
    if unsupported_fields:
        raise ValidationError(
            f"Unsupported or immutable admin update field(s): "
            f"{', '.join(unsupported_fields)}."
        )

    validated_updates: dict[str, str] = {}
    if "subject" in updates:
        validated_updates["subject"] = validate_subject(updates["subject"])
    if "description" in updates:
        validated_updates["description"] = validate_description(
            updates["description"]
        )
    if "category" in updates:
        validated_updates["category"] = validate_category(updates["category"])
    if "priority" in updates:
        validated_updates["priority"] = validate_priority(updates["priority"])
    if "status" in updates:
        validated_updates["status"] = validate_status(updates["status"])

    try:
        with _session_scope(session) as db:
            ticket = _fetch_ticket_by_number(db, clean_number)

            for field_name, field_value in validated_updates.items():
                setattr(ticket, field_name, field_value)
            ticket.updated_at = datetime.now(timezone.utc)

            db.commit()
            db.refresh(ticket)
            return serialize_ticket(ticket)
    except (ValidationError, AuthorizationError, TicketNotFoundError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while performing admin ticket update."
        ) from None


def track_ticket_status(
    ticket_number: str,
    customer_email: str,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Return status, priority, and timestamps for a verified customer's ticket."""
    clean_email = validate_customer_email(customer_email)
    require_authenticated_customer(auth_context, expected_email=clean_email)
    clean_number = validate_ticket_number(ticket_number)

    try:
        with _session_scope(session) as db:
            ticket = _fetch_ticket_by_number(db, clean_number)
            _verify_ticket_ownership(ticket, clean_email)
            return {
                "ticket_number": ticket.ticket_number,
                "status": ticket.status,
                "priority": ticket.priority,
                "created_at": (
                    ticket.created_at.isoformat() if ticket.created_at else None
                ),
                "updated_at": (
                    ticket.updated_at.isoformat() if ticket.updated_at else None
                ),
            }
    except (ValidationError, AuthorizationError, TicketNotFoundError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while tracking ticket status."
        ) from None


def get_customer_tickets(
    customer_email: str,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    status: Optional[str] = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
    session: Optional[Session] = None,
) -> list[dict[str, Any]]:
    """Retrieve paginated tickets belonging to an authenticated customer."""
    clean_email = validate_customer_email(customer_email)
    require_authenticated_customer(auth_context, expected_email=clean_email)
    clean_limit, clean_offset = validate_pagination(limit=limit, offset=offset)

    stmt = select(Ticket).where(Ticket.customer_email == clean_email)
    if status is not None and status != "":
        stmt = stmt.where(Ticket.status == validate_status(status))

    stmt = (
        stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )

    try:
        with _session_scope(session) as db:
            tickets = db.execute(stmt).scalars().all()
            return [serialize_ticket(ticket) for ticket in tickets]
    except (ValidationError, AuthorizationError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while retrieving customer tickets."
        ) from None


def get_all_tickets(
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    ticket_number: Optional[str] = None,
    customer_email: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
    session: Optional[Session] = None,
) -> list[dict[str, Any]]:
    """Retrieve paginated and filtered tickets for authorized administrators only."""
    require_admin(auth_context)
    clean_limit, clean_offset = validate_pagination(limit=limit, offset=offset)

    stmt = select(Ticket)

    if ticket_number is not None and ticket_number.strip():
        stmt = stmt.where(
            Ticket.ticket_number.ilike(f"%{ticket_number.strip().upper()}%")
        )
    if customer_email is not None and customer_email.strip():
        stmt = stmt.where(
            Ticket.customer_email.ilike(f"%{customer_email.strip().lower()}%")
        )
    if status is not None and status.strip():
        stmt = stmt.where(Ticket.status == validate_status(status))
    if priority is not None and priority.strip():
        stmt = stmt.where(Ticket.priority == validate_priority(priority))

    stmt = (
        stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )

    try:
        with _session_scope(session) as db:
            tickets = db.execute(stmt).scalars().all()
            return [serialize_ticket(ticket) for ticket in tickets]
    except (ValidationError, AuthorizationError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while retrieving tickets for admin."
        ) from None


def admin_get_ticket(
    ticket_number: str,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Retrieve full details for any ticket for an authorized administrator."""
    require_admin(auth_context)
    clean_number = validate_ticket_number(ticket_number)

    try:
        with _session_scope(session) as db:
            ticket = _fetch_ticket_by_number(db, clean_number)
            return serialize_ticket(ticket)
    except (ValidationError, AuthorizationError, TicketNotFoundError):
        raise
    except DatabaseConnectionError as exc:
        raise TicketDatabaseError(str(exc)) from None
    except SQLAlchemyError:
        raise TicketDatabaseError(
            "Database error occurred while retrieving ticket details."
        ) from None
