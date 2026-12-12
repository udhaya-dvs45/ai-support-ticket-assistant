"""Groq-compatible native function/tool schemas for customer support operations."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from utils.constants import DEFAULT_TICKET_PRIORITY, TICKET_PRIORITIES

CUSTOMER_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "create_ticket",
        "get_ticket",
        "update_ticket",
        "track_ticket_status",
    }
)

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": (
                "Create a new customer support ticket in the database after "
                "collecting all required customer and issue details."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {
                        "type": "string",
                        "description": "Full name of the customer submitting the ticket.",
                    },
                    "customer_email": {
                        "type": "string",
                        "description": "Valid email address of the customer.",
                    },
                    "subject": {
                        "type": "string",
                        "description": "Short summary title describing the support issue.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Detailed description of the problem or request.",
                    },
                    "category": {
                        "type": "string",
                        "description": (
                            "Support category such as Authentication, Billing, "
                            "Technical, Account, or General."
                        ),
                    },
                    "priority": {
                        "type": "string",
                        "enum": list(TICKET_PRIORITIES),
                        "description": (
                            "Optional urgency level for the ticket. Defaults to "
                            f"{DEFAULT_TICKET_PRIORITY}."
                        ),
                    },
                },
                "required": [
                    "customer_name",
                    "customer_email",
                    "subject",
                    "description",
                    "category",
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket",
            "description": (
                "Retrieve full details of an existing support ticket belonging "
                "to the currently authenticated customer. Customer identity is "
                "verified by the application session, not by model arguments."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_number": {
                        "type": "string",
                        "description": (
                            "Unique support ticket number, for example "
                            "'TKT-20261212-A1B2C3'."
                        ),
                    },
                },
                "required": ["ticket_number"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_ticket",
            "description": (
                "Update permitted fields (subject, description, or category) on "
                "an existing support ticket owned by the authenticated customer. "
                "Status, priority, ticket number, and ownership cannot be modified."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_number": {
                        "type": "string",
                        "description": (
                            "Unique support ticket number to update, for example "
                            "'TKT-20261212-A1B2C3'."
                        ),
                    },
                    "subject": {
                        "type": "string",
                        "description": "Updated ticket subject line.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Updated detailed ticket description.",
                    },
                    "category": {
                        "type": "string",
                        "description": "Updated support category.",
                    },
                },
                "required": ["ticket_number"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "track_ticket_status",
            "description": (
                "Track the current status, priority, and timestamps of an "
                "existing support ticket owned by the authenticated customer."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_number": {
                        "type": "string",
                        "description": (
                            "Unique support ticket number to track, for example "
                            "'TKT-20261212-A1B2C3'."
                        ),
                    },
                },
                "required": ["ticket_number"],
                "additionalProperties": False,
            },
        },
    },
]


def get_tool_schemas() -> list[dict[str, Any]]:
    """Return a deep copy of the Groq-compatible customer tool schemas."""
    return deepcopy(TOOL_SCHEMAS)
