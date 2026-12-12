"""Execution handlers for Groq customer-support tool calls."""

from __future__ import annotations

import json
from typing import Any, Callable, Mapping, Optional

from sqlalchemy.orm import Session

from services.auth_service import (
    AuthenticatedIdentity,
    AuthorizationError,
    require_authenticated_customer,
)
from services.ticket_service import (
    DuplicateTicketError,
    TicketDatabaseError,
    TicketNotFoundError,
    TicketServiceError,
    create_ticket,
    get_ticket,
    track_ticket_status,
    update_ticket,
)
from utils.constants import (
    CUSTOMER_UPDATABLE_FIELDS,
    DEFAULT_TICKET_PRIORITY,
    RESTRICTED_CUSTOMER_FIELDS,
)
from utils.validators import (
    ValidationError,
    validate_category,
    validate_customer_email,
    validate_customer_name,
    validate_description,
    validate_priority,
    validate_subject,
    validate_ticket_number,
)

_CREATE_ALLOWED_KEYS = frozenset(
    {
        "customer_name",
        "customer_email",
        "subject",
        "description",
        "category",
        "priority",
    }
)
_CREATE_REQUIRED_KEYS = (
    "customer_name",
    "customer_email",
    "subject",
    "description",
    "category",
)
_SINGLE_TICKET_ALLOWED_KEYS = frozenset({"ticket_number"})
_UPDATE_ALLOWED_KEYS = frozenset({"ticket_number"} | CUSTOMER_UPDATABLE_FIELDS)


def _success_response(action: str, data: dict[str, Any]) -> dict[str, Any]:
    """Build a uniform JSON-serializable tool success payload."""
    return {
        "success": True,
        "action": action,
        "data": data,
    }


def _error_response(action: str, error_type: str, message: str) -> dict[str, Any]:
    """Build a uniform JSON-serializable tool error payload without internals."""
    return {
        "success": False,
        "action": action,
        "error_type": error_type,
        "error": message,
    }


def _parse_arguments(raw_arguments: Any) -> dict[str, Any]:
    """Parse tool arguments from a mapping or JSON string into a dictionary."""
    if isinstance(raw_arguments, Mapping):
        return dict(raw_arguments)
    if isinstance(raw_arguments, str):
        stripped = raw_arguments.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            raise ValidationError("Tool arguments must be valid JSON.") from None
        if not isinstance(parsed, dict):
            raise ValidationError("Tool arguments must decode to a JSON object.")
        return parsed
    raise ValidationError("Tool arguments must be a JSON object.")


def _reject_unexpected_keys(
    args: Mapping[str, Any], allowed_keys: frozenset[str], action: str
) -> None:
    """Reject unknown or disallowed keys passed by the model."""
    unexpected = sorted(set(args.keys()) - allowed_keys)
    if unexpected:
        raise ValidationError(
            f"Unsupported argument(s) for {action}: {', '.join(unexpected)}."
        )


def _handle_create_ticket(
    args: dict[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity],
    session: Optional[Session],
) -> dict[str, Any]:
    _reject_unexpected_keys(args, _CREATE_ALLOWED_KEYS, "create_ticket")

    missing = [key for key in _CREATE_REQUIRED_KEYS if key not in args]
    if missing:
        raise ValidationError(
            f"Missing required field(s) for create_ticket: {', '.join(missing)}."
        )

    clean_name = validate_customer_name(args["customer_name"])
    clean_email = validate_customer_email(args["customer_email"])
    clean_subject = validate_subject(args["subject"])
    clean_description = validate_description(args["description"])
    clean_category = validate_category(args["category"])
    raw_priority = args.get("priority")
    clean_priority = (
        validate_priority(raw_priority)
        if raw_priority is not None
        else DEFAULT_TICKET_PRIORITY
    )

    ticket = create_ticket(
        customer_name=clean_name,
        customer_email=clean_email,
        subject=clean_subject,
        description=clean_description,
        category=clean_category,
        priority=clean_priority,
        auth_context=auth_context,
        session=session,
    )
    return _success_response("create_ticket", ticket)


def _handle_get_ticket(
    args: dict[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity],
    session: Optional[Session],
) -> dict[str, Any]:
    _reject_unexpected_keys(args, _SINGLE_TICKET_ALLOWED_KEYS, "get_ticket")
    if "ticket_number" not in args:
        raise ValidationError("Missing required field: ticket_number.")

    identity = require_authenticated_customer(auth_context)
    clean_number = validate_ticket_number(args["ticket_number"])
    ticket = get_ticket(
        ticket_number=clean_number,
        customer_email=identity.email or "",
        auth_context=identity,
        session=session,
    )
    return _success_response("get_ticket", ticket)


def _handle_update_ticket(
    args: dict[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity],
    session: Optional[Session],
) -> dict[str, Any]:
    if "ticket_number" not in args:
        raise ValidationError("Missing required field: ticket_number.")

    restricted = sorted(set(args.keys()) & RESTRICTED_CUSTOMER_FIELDS - {"ticket_number"})
    if restricted:
        raise AuthorizationError(
            "Customers cannot modify restricted field(s): "
            f"{', '.join(restricted)}."
        )

    _reject_unexpected_keys(args, _UPDATE_ALLOWED_KEYS, "update_ticket")

    identity = require_authenticated_customer(auth_context)
    clean_number = validate_ticket_number(args["ticket_number"])

    updates: dict[str, str] = {}
    if "subject" in args and args["subject"] is not None:
        updates["subject"] = validate_subject(args["subject"])
    if "description" in args and args["description"] is not None:
        updates["description"] = validate_description(args["description"])
    if "category" in args and args["category"] is not None:
        updates["category"] = validate_category(args["category"])

    if not updates:
        raise ValidationError(
            "Provide at least one field to update (subject, description, or category)."
        )

    updated = update_ticket(
        ticket_number=clean_number,
        customer_email=identity.email or "",
        updates=updates,
        auth_context=identity,
        session=session,
    )
    return _success_response("update_ticket", updated)


def _handle_track_ticket_status(
    args: dict[str, Any],
    *,
    auth_context: Optional[AuthenticatedIdentity],
    session: Optional[Session],
) -> dict[str, Any]:
    _reject_unexpected_keys(args, _SINGLE_TICKET_ALLOWED_KEYS, "track_ticket_status")
    if "ticket_number" not in args:
        raise ValidationError("Missing required field: ticket_number.")

    identity = require_authenticated_customer(auth_context)
    clean_number = validate_ticket_number(args["ticket_number"])
    status_info = track_ticket_status(
        ticket_number=clean_number,
        customer_email=identity.email or "",
        auth_context=identity,
        session=session,
    )
    return _success_response("track_ticket_status", status_info)


_TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "create_ticket": _handle_create_ticket,
    "get_ticket": _handle_get_ticket,
    "update_ticket": _handle_update_ticket,
    "track_ticket_status": _handle_track_ticket_status,
}


def execute_tool(
    tool_name: str,
    arguments: Any,
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
) -> dict[str, Any]:
    """Validate and execute a customer-facing support tool safely.

    Admin-only functions (such as ``get_all_tickets`` or ``admin_update_ticket``)
    are intentionally excluded from the tool registry.
    """
    if not isinstance(tool_name, str) or tool_name not in _TOOL_HANDLERS:
        return _error_response(
            str(tool_name),
            "unknown_tool",
            f"Tool '{tool_name}' is not available.",
        )

    try:
        parsed_args = _parse_arguments(arguments)
        handler = _TOOL_HANDLERS[tool_name]
        return handler(parsed_args, auth_context=auth_context, session=session)
    except ValidationError as exc:
        return _error_response(tool_name, "validation_error", str(exc))
    except AuthorizationError as exc:
        return _error_response(tool_name, "authorization_error", str(exc))
    except TicketNotFoundError as exc:
        return _error_response(tool_name, "not_found", str(exc))
    except DuplicateTicketError:
        return _error_response(
            tool_name,
            "duplicate_ticket",
            "Unable to allocate a unique ticket number. Please try again.",
        )
    except TicketDatabaseError:
        return _error_response(
            tool_name,
            "database_error",
            "A database error occurred while processing the request.",
        )
    except TicketServiceError:
        return _error_response(
            tool_name,
            "service_error",
            "The ticket operation could not be completed.",
        )
    except Exception:
        return _error_response(
            tool_name,
            "internal_error",
            "An unexpected error occurred while executing the tool.",
        )
