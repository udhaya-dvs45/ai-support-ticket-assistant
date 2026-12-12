"""Shared UI helpers, styling utilities, and isolated session-state helpers."""

from __future__ import annotations

from html import escape
from typing import Any, MutableMapping, Optional

from config.settings import MissingConfigurationError, get_config_status
from database.connection import DatabaseConnectionError, test_connection
from services.auth_service import AuthenticatedIdentity
from utils.constants import (
    PRIORITY_CRITICAL,
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
)

STATUS_COLORS: dict[str, tuple[str, str]] = {
    STATUS_OPEN: ("#DBEAFE", "#1E40AF"),
    STATUS_IN_PROGRESS: ("#FEF3C7", "#92400E"),
    STATUS_RESOLVED: ("#D1FAE5", "#065F46"),
    STATUS_CLOSED: ("#E2E8F0", "#334155"),
}

PRIORITY_COLORS: dict[str, tuple[str, str]] = {
    PRIORITY_LOW: ("#E2E8F0", "#475569"),
    PRIORITY_MEDIUM: ("#E0F2FE", "#0369A1"),
    PRIORITY_HIGH: ("#FFEDD5", "#9A3412"),
    PRIORITY_CRITICAL: ("#FEE2E2", "#991B1B"),
}

SHARED_PAGE_CSS = """
<style>
.block-container {
    padding-top: 1.75rem;
    padding-bottom: 2.5rem;
    max-width: 1120px;
}
[data-testid="stMetric"] {
    background-color: var(--secondary-background-color, rgba(128, 128, 128, 0.12));
    color: var(--text-color, inherit);
    border: 1px solid rgba(128, 128, 128, 0.35);
    border-radius: 10px;
    padding: 0.75rem 1rem;
}
[data-testid="stMetricLabel"] {
    color: var(--text-color, inherit);
    opacity: 0.85;
}
[data-testid="stMetricValue"] {
    color: var(--text-color, inherit);
}
</style>
"""

CUSTOMER_SESSION_DEFAULTS: dict[str, Any] = {
    "customer_identity": None,
    "chat_display_messages": [],
    "chat_llm_messages": [],
    "chat_last_prompt_id": None,
    "ticket_form_submission_id": 1,
    "ticket_form_last_submitted_id": None,
    "ticket_form_last_result": None,
    "customer_system_status_cache": None,
}

ADMIN_SESSION_DEFAULTS: dict[str, Any] = {
    "admin_identity": None,
    "admin_system_status_cache": None,
}


def _apply_defaults(
    state: MutableMapping[str, Any], defaults: dict[str, Any]
) -> None:
    """Populate missing session-state keys without overwriting existing values."""
    for key, default_value in defaults.items():
        if key not in state:
            state[key] = (
                list(default_value) if isinstance(default_value, list) else default_value
            )


def init_customer_session_state(state: MutableMapping[str, Any]) -> None:
    """Initialize session-state keys used strictly by the customer portal."""
    _apply_defaults(state, CUSTOMER_SESSION_DEFAULTS)


def init_admin_session_state(state: MutableMapping[str, Any]) -> None:
    """Initialize session-state keys used strictly by the admin portal."""
    _apply_defaults(state, ADMIN_SESSION_DEFAULTS)


def init_shared_session_state(state: MutableMapping[str, Any]) -> None:
    """Initialize both customer and admin state keys for the combined dev launcher."""
    init_customer_session_state(state)
    init_admin_session_state(state)


def get_customer_identity(
    state: MutableMapping[str, Any],
) -> Optional[AuthenticatedIdentity]:
    """Return the active verified customer identity from session state, if any."""
    identity = state.get("customer_identity")
    if (
        isinstance(identity, AuthenticatedIdentity)
        and identity.is_verified
        and identity.role == ROLE_CUSTOMER
    ):
        return identity
    return None


def get_admin_identity(
    state: MutableMapping[str, Any],
) -> Optional[AuthenticatedIdentity]:
    """Return the active verified administrator identity from session state, if any."""
    identity = state.get("admin_identity")
    if (
        isinstance(identity, AuthenticatedIdentity)
        and identity.is_verified
        and identity.role == ROLE_ADMIN
    ):
        return identity
    return None


def clear_customer_session(state: MutableMapping[str, Any]) -> None:
    """Clear customer authentication and conversation state without affecting admin state."""
    state["customer_identity"] = None
    state["chat_display_messages"] = []
    state["chat_llm_messages"] = []
    state["chat_last_prompt_id"] = None


def clear_admin_session(state: MutableMapping[str, Any]) -> None:
    """Clear administrator authentication state without affecting customer state."""
    state["admin_identity"] = None


def check_system_readiness() -> dict[str, Any]:
    """Check configuration and PostgreSQL readiness safely without exposing secrets."""
    try:
        config_status = get_config_status()
    except MissingConfigurationError as exc:
        return {"ready": False, "error": str(exc), "config": {}}

    if not config_status.get("DATABASE_URL"):
        return {
            "ready": False,
            "error": "DATABASE_URL is missing. Configure .env or .streamlit/secrets.toml.",
            "config": config_status,
        }

    try:
        db_ok = test_connection()
    except DatabaseConnectionError as exc:
        return {"ready": False, "error": str(exc), "config": config_status}

    return {"ready": db_ok, "error": None, "config": config_status}


def format_badge_html(label: str, palette: dict[str, tuple[str, str]]) -> str:
    """Render an escaped inline HTML pill badge for ticket status or priority."""
    bg_color, text_color = palette.get(label, ("#F1F5F9", "#334155"))
    safe_label = escape(str(label))
    return (
        f'<span style="display:inline-block;padding:0.2rem 0.65rem;'
        f"border-radius:999px;font-size:0.78rem;font-weight:600;"
        f'background-color:{bg_color};color:{text_color};">{safe_label}</span>'
    )


def format_timestamp(iso_value: Optional[str]) -> str:
    """Format an ISO-8601 timestamp string into a concise display string."""
    if not iso_value:
        return "—"
    cleaned = str(iso_value).replace("T", " ")
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    if "+" in cleaned:
        cleaned = cleaned.split("+", 1)[0]
    return f"{cleaned} UTC" if iso_value.endswith("+00:00") or iso_value.endswith("Z") else cleaned
