"""Manual support ticket submission form page."""

from __future__ import annotations

from typing import Any, Callable, MutableMapping

import streamlit as st

from services.ticket_service import (
    DuplicateTicketError,
    TicketDatabaseError,
    TicketServiceError,
    create_ticket,
)
from ui import (
    PRIORITY_COLORS,
    STATUS_COLORS,
    format_badge_html,
    get_customer_identity,
    init_customer_session_state,
)
from utils.constants import DEFAULT_TICKET_PRIORITY, TICKET_PRIORITIES
from utils.validators import ValidationError

SUGGESTED_CATEGORIES: tuple[str, ...] = (
    "Authentication",
    "Billing",
    "Technical",
    "Account",
    "Feature Request",
    "General",
)


def submit_ticket_form(
    *,
    customer_name: str,
    customer_email: str,
    subject: str,
    description: str,
    category: str,
    priority: str,
    state: MutableMapping[str, Any],
    submission_id: Any,
    ticket_creator: Callable[..., dict[str, Any]] = create_ticket,
) -> dict[str, Any]:
    """Validate and submit a manual support ticket while preventing duplicate submits.

    Uses ``submission_id`` stored in ``state`` so accidental Streamlit reruns
    with the same submission token return the previously created ticket instead
    of inserting a duplicate row.
    """
    init_customer_session_state(state)

    if (
        submission_id is not None
        and state.get("ticket_form_last_submitted_id") == submission_id
        and isinstance(state.get("ticket_form_last_result"), dict)
    ):
        return {
            "status": "duplicate",
            "ticket": state["ticket_form_last_result"],
            "message": "This ticket was already submitted.",
        }

    customer_identity = get_customer_identity(state)
    auth_for_creation = (
        customer_identity
        if customer_identity is not None
        and customer_identity.email == customer_email.strip().lower()
        else None
    )

    try:
        created = ticket_creator(
            customer_name=customer_name,
            customer_email=customer_email,
            subject=subject,
            description=description,
            category=category,
            priority=priority,
            auth_context=auth_for_creation,
        )
    except ValidationError as exc:
        return {"status": "error", "error": str(exc)}
    except DuplicateTicketError:
        return {
            "status": "error",
            "error": "Could not allocate a unique ticket number. Please try again.",
        }
    except TicketDatabaseError:
        return {
            "status": "error",
            "error": "A database error occurred while saving your ticket. Please try again.",
        }
    except TicketServiceError:
        return {
            "status": "error",
            "error": "Unable to submit your ticket right now.",
        }
    except Exception:
        return {
            "status": "error",
            "error": "An unexpected error occurred while submitting your ticket.",
        }

    state["ticket_form_last_submitted_id"] = submission_id
    state["ticket_form_last_result"] = created
    state["ticket_form_submission_id"] = int(state.get("ticket_form_submission_id", 1)) + 1

    return {"status": "ok", "ticket": created}


def render_ticket_form_page() -> None:
    """Render the manual support ticket submission page."""
    init_customer_session_state(st.session_state)

    st.header("Create a Support Ticket")
    st.caption(
        "Submit a support request directly. All inputs are validated by the "
        "backend service before saving to PostgreSQL."
    )

    customer_identity = get_customer_identity(st.session_state)
    default_email = customer_identity.email if customer_identity and customer_identity.email else ""
    current_submission_id = st.session_state.get("ticket_form_submission_id", 1)

    with st.form("manual_ticket_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        with col1:
            customer_name = st.text_input(
                "Full Name *",
                placeholder="e.g., Alice Smith",
            )
            category_choice = st.selectbox(
                "Category *",
                options=list(SUGGESTED_CATEGORIES) + ["Other (Custom)"],
            )
            custom_category = st.text_input(
                "Custom Category (if Other selected)",
                placeholder="e.g., API Integration",
            )
        with col2:
            customer_email = st.text_input(
                "Email Address *",
                value=default_email,
                placeholder="e.g., alice@example.com",
            )
            priority = st.selectbox(
                "Priority",
                options=list(TICKET_PRIORITIES),
                index=list(TICKET_PRIORITIES).index(DEFAULT_TICKET_PRIORITY),
            )

        subject = st.text_input(
            "Subject *",
            placeholder="Concise summary of the issue",
        )
        description = st.text_area(
            "Description *",
            height=150,
            placeholder="Describe what happened, steps to reproduce, and any error details.",
        )

        submitted = st.form_submit_button(
            "Submit Ticket", type="primary", use_container_width=True
        )

    if submitted:
        chosen_category = (
            custom_category if category_choice == "Other (Custom)" else category_choice
        )
        with st.spinner("Submitting ticket..."):
            outcome = submit_ticket_form(
                customer_name=customer_name,
                customer_email=customer_email,
                subject=subject,
                description=description,
                category=chosen_category,
                priority=priority,
                state=st.session_state,
                submission_id=current_submission_id,
            )

        if outcome["status"] == "error":
            st.error(outcome["error"])
        else:
            ticket = outcome["ticket"]
            if outcome["status"] == "duplicate":
                st.info(outcome["message"])
            else:
                st.success(
                    f"Support ticket **{ticket['ticket_number']}** created successfully!"
                )
            status_badge = format_badge_html(ticket["status"], STATUS_COLORS)
            priority_badge = format_badge_html(ticket["priority"], PRIORITY_COLORS)
            st.markdown(
                f"**Ticket Number:** `{ticket['ticket_number']}` &nbsp;|&nbsp; "
                f"{status_badge} &nbsp; {priority_badge}",
                unsafe_allow_html=True,
            )
    elif isinstance(st.session_state.get("ticket_form_last_result"), dict):
        last_ticket = st.session_state["ticket_form_last_result"]
        st.caption(
            f"Last created ticket in this session: **{last_ticket['ticket_number']}** "
            f"({last_ticket['status']})"
        )
