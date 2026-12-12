"""Reusable input validation helpers for support ticket operations."""

from __future__ import annotations

import re
from typing import Any

from email_validator import EmailNotValidError, validate_email

from utils.constants import (
    DEFAULT_PAGE_SIZE,
    MAX_CATEGORY_LENGTH,
    MAX_CUSTOMER_EMAIL_LENGTH,
    MAX_CUSTOMER_NAME_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_PAGE_SIZE,
    MAX_SUBJECT_LENGTH,
    MAX_TICKET_NUMBER_LENGTH,
    MIN_TEXT_LENGTH,
    TICKET_NUMBER_PATTERN,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
)

_TICKET_NUMBER_RE = re.compile(TICKET_NUMBER_PATTERN)
_PRIORITY_LOOKUP = {item.lower(): item for item in TICKET_PRIORITIES}
_STATUS_LOOKUP = {item.lower(): item for item in TICKET_STATUSES}


class ValidationError(ValueError):
    """Raised when user or caller input fails validation."""


def _validate_required_text(
    value: Any,
    field_label: str,
    max_length: int,
    min_length: int = MIN_TEXT_LENGTH,
) -> str:
    """Validate and trim a required string field."""
    if not isinstance(value, str):
        raise ValidationError(f"{field_label} must be a non-empty string.")

    cleaned = value.strip()
    if len(cleaned) < min_length:
        raise ValidationError(f"{field_label} cannot be empty.")

    if len(cleaned) > max_length:
        raise ValidationError(
            f"{field_label} cannot exceed {max_length} characters."
        )

    return cleaned


def validate_customer_name(customer_name: Any) -> str:
    """Validate and normalize a customer's full name."""
    return _validate_required_text(
        customer_name, "Customer name", MAX_CUSTOMER_NAME_LENGTH
    )


def validate_customer_email(customer_email: Any) -> str:
    """Validate and normalize a customer email address using email-validator."""
    cleaned = _validate_required_text(
        customer_email, "Customer email", MAX_CUSTOMER_EMAIL_LENGTH
    )
    try:
        email_info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValidationError(f"Invalid customer email address: {exc}") from None

    normalized = email_info.normalized.lower()
    if len(normalized) > MAX_CUSTOMER_EMAIL_LENGTH:
        raise ValidationError(
            f"Customer email cannot exceed {MAX_CUSTOMER_EMAIL_LENGTH} characters."
        )
    return normalized


def validate_subject(subject: Any) -> str:
    """Validate and trim a ticket subject."""
    return _validate_required_text(subject, "Ticket subject", MAX_SUBJECT_LENGTH)


def validate_description(description: Any) -> str:
    """Validate and trim a ticket description."""
    return _validate_required_text(
        description, "Ticket description", MAX_DESCRIPTION_LENGTH
    )


def validate_category(category: Any) -> str:
    """Validate and trim a ticket category."""
    return _validate_required_text(
        category, "Ticket category", MAX_CATEGORY_LENGTH
    )


def validate_priority(priority: Any) -> str:
    """Validate a ticket priority against supported values."""
    cleaned = _validate_required_text(priority, "Ticket priority", 20)
    canonical = _PRIORITY_LOOKUP.get(cleaned.lower())
    if canonical is None:
        allowed = ", ".join(TICKET_PRIORITIES)
        raise ValidationError(
            f"Unsupported ticket priority '{cleaned}'. Allowed values: {allowed}."
        )
    return canonical


def validate_status(status: Any) -> str:
    """Validate a ticket status against supported values."""
    cleaned = _validate_required_text(status, "Ticket status", 20)
    canonical = _STATUS_LOOKUP.get(cleaned.lower())
    if canonical is None:
        allowed = ", ".join(TICKET_STATUSES)
        raise ValidationError(
            f"Unsupported ticket status '{cleaned}'. Allowed values: {allowed}."
        )
    return canonical


def validate_ticket_number(ticket_number: Any) -> str:
    """Validate and normalize a ticket number."""
    cleaned = _validate_required_text(
        ticket_number, "Ticket number", MAX_TICKET_NUMBER_LENGTH
    ).upper()
    if not _TICKET_NUMBER_RE.match(cleaned):
        raise ValidationError(
            "Invalid ticket number format. Expected format like 'TKT-20261212-A1B2C3'."
        )
    return cleaned


def validate_pagination(
    limit: Any = DEFAULT_PAGE_SIZE,
    offset: Any = 0,
) -> tuple[int, int]:
    """Validate pagination limit and offset parameters."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValidationError("Pagination limit must be an integer.")
    if isinstance(offset, bool) or not isinstance(offset, int):
        raise ValidationError("Pagination offset must be an integer.")
    if limit < 1 or limit > MAX_PAGE_SIZE:
        raise ValidationError(
            f"Pagination limit must be between 1 and {MAX_PAGE_SIZE}."
        )
    if offset < 0:
        raise ValidationError("Pagination offset cannot be negative.")
    return limit, offset
