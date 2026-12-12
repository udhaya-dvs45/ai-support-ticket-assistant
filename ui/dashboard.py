"""Customer-facing ticket tracking and permitted-field update page."""

from __future__ import annotations

from typing import Any, Callable, MutableMapping, Optional

import streamlit as st

from services.auth_service import (
    AuthenticatedIdentity,
    AuthenticationError,
    AuthorizationError,
    create_verified_customer_identity,
    verify_customer_session_token,
)
from services.ticket_service import (
    TicketDatabaseError,
    TicketNotFoundError,
    TicketServiceError,
    get_customer_tickets,
    get_ticket,
    update_ticket,
)
from ui import (
    PRIORITY_COLORS,
    STATUS_COLORS,
    clear_customer_session,
    format_badge_html,
    format_timestamp,
    get_customer_identity,
    init_customer_session_state,
)
from utils.constants import TICKET_STATUSES
from utils.validators import ValidationError


def sign_in_customer_demo(
    email: str,
    state: MutableMapping[str, Any],
    *,
    session_token: Optional[str] = None,
) -> dict[str, Any]:
    """Establish a customer session in state via signed token or demo sign-in.

    Security limitation:
        Because customer password/OTP/OAuth verification is not yet implemented,
        the email-only sign-in option creates a local demo session using
        ``create_verified_customer_identity()``. In production, only signed
        session tokens or a real identity provider should be accepted.
    """
    init_customer_session_state(state)

    try:
        if session_token and session_token.strip():
            identity = verify_customer_session_token(session_token.strip())
        else:
            identity = create_verified_customer_identity(
                email, auth_method="demo_local_session"
            )
    except (ValidationError, AuthenticationError, AuthorizationError) as exc:
        return {"status": "error", "error": str(exc)}

    state["customer_identity"] = identity
    return {"status": "ok", "identity": identity}


def load_customer_tickets(
    state: MutableMapping[str, Any],
    *,
    status_filter: Optional[str] = None,
    ticket_lister: Callable[..., list[dict[str, Any]]] = get_customer_tickets,
) -> dict[str, Any]:
    """Load tickets belonging exclusively to the authenticated customer."""
    customer_identity = get_customer_identity(state)
    if customer_identity is None or not customer_identity.email:
        return {
            "status": "unauthorized",
            "tickets": [],
            "error": "Please sign in with a customer session to view your tickets.",
        }

    try:
        tickets = ticket_lister(
            customer_identity.email,
            auth_context=customer_identity,
            status=status_filter if status_filter and status_filter != "All" else None,
        )
        return {"status": "ok", "tickets": tickets}
    except (ValidationError, AuthorizationError) as exc:
        return {"status": "error", "tickets": [], "error": str(exc)}
    except TicketDatabaseError:
        return {
            "status": "error",
            "tickets": [],
            "error": "Unable to load your tickets due to a database error.",
        }
    except TicketServiceError:
        return {
            "status": "error",
            "tickets": [],
            "error": "Unable to retrieve your tickets right now.",
        }


def load_customer_ticket_detail(
    ticket_number: str,
    state: MutableMapping[str, Any],
    *,
    ticket_fetcher: Callable[..., dict[str, Any]] = get_ticket,
) -> dict[str, Any]:
    """Fetch full details for a single ticket owned by the signed-in customer."""
    customer_identity = get_customer_identity(state)
    if customer_identity is None or not customer_identity.email:
        return {
            "status": "unauthorized",
            "error": "Authentication is required to view ticket details.",
        }

    try:
        ticket = ticket_fetcher(
            ticket_number,
            customer_identity.email,
            auth_context=customer_identity,
        )
        return {"status": "ok", "ticket": ticket}
    except (ValidationError, AuthorizationError, TicketNotFoundError) as exc:
        return {"status": "error", "error": str(exc)}
    except TicketServiceError:
        return {
            "status": "error",
            "error": "Unable to load ticket details right now.",
        }


def save_customer_ticket_updates(
    ticket_number: str,
    *,
    subject: str,
    description: str,
    category: str,
    state: MutableMapping[str, Any],
    ticket_updater: Callable[..., dict[str, Any]] = update_ticket,
) -> dict[str, Any]:
    """Update only customer-permitted fields on the signed-in customer's ticket."""
    customer_identity = get_customer_identity(state)
    if customer_identity is None or not customer_identity.email:
        return {
            "status": "unauthorized",
            "error": "Authentication is required to update a ticket.",
        }

    try:
        updated = ticket_updater(
            ticket_number,
            customer_identity.email,
            {
                "subject": subject,
                "description": description,
                "category": category,
            },
            auth_context=customer_identity,
        )
        return {"status": "ok", "ticket": updated}
    except (ValidationError, AuthorizationError, TicketNotFoundError) as exc:
        return {"status": "error", "error": str(exc)}
    except TicketServiceError:
        return {
            "status": "error",
            "error": "Unable to update the ticket right now.",
        }


def _render_customer_auth_gate() -> Optional[AuthenticatedIdentity]:
    """Render customer session sign-in or active session banner."""
    identity = get_customer_identity(st.session_state)
    if identity is not None:
        col_info, col_btn = st.columns([4, 1])
        with col_info:
            mode_note = (
                "Signed Token Session"
                if identity.auth_method == "signed_session_token"
                else "Demo Local Session"
            )
            st.success(f"Signed in as **{identity.email}** ({mode_note})")
        with col_btn:
            if st.button("Sign Out", key="dashboard_customer_signout", use_container_width=True):
                clear_customer_session(st.session_state)
                st.rerun()
        return identity

    st.warning(
        "**Demo Authentication Notice:** Production customer login (email OTP / OAuth) "
        "is not implemented yet. Sign in below to create a session-scoped demo identity "
        "(or provide a signed session token). Backend ownership checks remain enforced "
        "so you can only view or edit tickets matching your signed-in session."
    )
    with st.form("customer_demo_login_form"):
        email_input = st.text_input(
            "Your Email Address",
            placeholder="e.g., alice@example.com",
        )
        token_input = st.text_input(
            "Signed Session Token (optional, overrides email)",
            type="password",
            placeholder="Leave blank for local demo session",
        )
        sign_in_btn = st.form_submit_button(
            "Start Customer Session", type="primary", use_container_width=True
        )

    if sign_in_btn:
        result = sign_in_customer_demo(
            email_input,
            st.session_state,
            session_token=token_input,
        )
        if result["status"] == "error":
            st.error(result["error"])
        else:
            st.rerun()
    return None


def render_dashboard_page() -> None:
    """Render the Track My Tickets customer page."""
    init_customer_session_state(st.session_state)

    st.header("Track My Tickets")
    st.caption("View your submitted support tickets and update permitted details.")

    identity = _render_customer_auth_gate()
    if identity is None:
        return

    col_filter, col_refresh = st.columns([3, 1])
    with col_filter:
        status_filter = st.selectbox(
            "Filter by Status",
            options=["All"] + list(TICKET_STATUSES),
            key="customer_status_filter",
        )
    with col_refresh:
        st.write("")
        st.write("")
        refresh_clicked = st.button("Refresh", key="customer_refresh", use_container_width=True)
        if refresh_clicked:
            st.rerun()

    with st.spinner("Loading your tickets..."):
        list_result = load_customer_tickets(
            st.session_state, status_filter=status_filter
        )

    if list_result["status"] != "ok":
        st.error(list_result.get("error", "Unable to load tickets."))
        return

    tickets = list_result["tickets"]
    if not tickets:
        st.info(
            "No support tickets found for your account with the current filter. "
            "Use **Create Ticket** or **Customer Chat** to submit one."
        )
        return

    summary_rows = [
        {
            "Ticket Number": t["ticket_number"],
            "Subject": t["subject"],
            "Category": t["category"],
            "Priority": t["priority"],
            "Status": t["status"],
            "Created": format_timestamp(t["created_at"]),
        }
        for t in tickets
    ]
    st.dataframe(summary_rows, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Ticket Details & Permitted Updates")

    ticket_numbers = [t["ticket_number"] for t in tickets]
    selected_number = st.selectbox(
        "Select a Ticket to View or Edit",
        options=ticket_numbers,
        key="customer_selected_ticket",
    )

    detail_result = load_customer_ticket_detail(selected_number, st.session_state)
    if detail_result["status"] != "ok":
        st.error(detail_result.get("error", "Could not load ticket details."))
        return

    ticket = detail_result["ticket"]
    status_badge = format_badge_html(ticket["status"], STATUS_COLORS)
    priority_badge = format_badge_html(ticket["priority"], PRIORITY_COLORS)

    st.markdown(
        f"### `{ticket['ticket_number']}` &nbsp; {status_badge} &nbsp; {priority_badge}",
        unsafe_allow_html=True,
    )
    meta_c1, meta_c2, meta_c3 = st.columns(3)
    meta_c1.metric("Category", ticket["category"])
    meta_c2.metric("Created", format_timestamp(ticket["created_at"]))
    meta_c3.metric("Last Updated", format_timestamp(ticket["updated_at"]))

    with st.form("customer_update_ticket_form"):
        st.caption(
            "Customers may update **Subject**, **Category**, and **Description**. "
            "Status and priority are managed by support administrators."
        )
        new_subject = st.text_input("Subject", value=ticket["subject"])
        new_category = st.text_input("Category", value=ticket["category"])
        new_description = st.text_area(
            "Description", value=ticket["description"], height=130
        )
        update_clicked = st.form_submit_button(
            "Save Changes", type="primary", use_container_width=True
        )

    if update_clicked:
        with st.spinner("Updating ticket..."):
            update_outcome = save_customer_ticket_updates(
                ticket["ticket_number"],
                subject=new_subject,
                description=new_description,
                category=new_category,
                state=st.session_state,
            )
        if update_outcome["status"] == "ok":
            st.success(f"Ticket **{ticket['ticket_number']}** updated.")
            st.rerun()
        else:
            st.error(update_outcome["error"])
