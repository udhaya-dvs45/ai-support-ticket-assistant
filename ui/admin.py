"""Administrator ticket management dashboard."""

from __future__ import annotations

from typing import Any, Callable, MutableMapping, Optional

import pandas as pd
import streamlit as st

from services.auth_service import (
    AuthenticatedIdentity,
    AuthenticationError,
    AuthorizationError,
    is_admin_configured,
    verify_admin_credentials,
)
from services.ticket_service import (
    TicketDatabaseError,
    TicketNotFoundError,
    TicketServiceError,
    admin_get_ticket,
    admin_update_ticket,
    get_all_tickets,
)
from ui import (
    PRIORITY_COLORS,
    STATUS_COLORS,
    clear_admin_session,
    format_badge_html,
    format_timestamp,
    get_admin_identity,
    init_admin_session_state,
)
from utils.constants import (
    MAX_PAGE_SIZE,
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
)
from utils.validators import ValidationError


def authenticate_admin_session(
    username: str,
    password: str,
    state: MutableMapping[str, Any],
    *,
    credential_verifier: Callable[[str, str], AuthenticatedIdentity] = verify_admin_credentials,
) -> dict[str, Any]:
    """Authenticate an administrator using environment-configured credentials."""
    init_admin_session_state(state)
    try:
        identity = credential_verifier(username, password)
    except AuthenticationError as exc:
        return {"status": "error", "error": str(exc)}
    except Exception:
        return {
            "status": "error",
            "error": "Administrator authentication failed.",
        }

    state["admin_identity"] = identity
    return {"status": "ok", "identity": identity}


def fetch_all_admin_tickets(
    state: MutableMapping[str, Any],
    *,
    ticket_number: Optional[str] = None,
    customer_email: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    ticket_fetcher: Callable[..., list[dict[str, Any]]] = get_all_tickets,
) -> dict[str, Any]:
    """Fetch paginated tickets from the backend for an authenticated admin."""
    admin_identity = get_admin_identity(state)
    if admin_identity is None:
        return {
            "status": "unauthorized",
            "tickets": [],
            "error": "Administrator authentication is required.",
        }

    collected: list[dict[str, Any]] = []
    offset = 0
    try:
        while True:
            batch = ticket_fetcher(
                auth_context=admin_identity,
                ticket_number=ticket_number,
                customer_email=customer_email,
                status=status if status and status != "All" else None,
                priority=priority if priority and priority != "All" else None,
                limit=MAX_PAGE_SIZE,
                offset=offset,
            )
            collected.extend(batch)
            if len(batch) < MAX_PAGE_SIZE:
                break
            offset += MAX_PAGE_SIZE
        return {"status": "ok", "tickets": collected}
    except (ValidationError, AuthorizationError) as exc:
        return {"status": "error", "tickets": [], "error": str(exc)}
    except TicketDatabaseError:
        return {
            "status": "error",
            "tickets": [],
            "error": "Database error occurred while loading admin tickets.",
        }
    except TicketServiceError:
        return {
            "status": "error",
            "tickets": [],
            "error": "Unable to retrieve tickets right now.",
        }


def compute_ticket_stats(tickets: list[dict[str, Any]]) -> dict[str, int]:
    """Compute real ticket counts from database records."""
    counts = {
        "total": len(tickets),
        STATUS_OPEN: 0,
        STATUS_IN_PROGRESS: 0,
        STATUS_RESOLVED: 0,
        STATUS_CLOSED: 0,
    }
    for ticket in tickets:
        status = ticket.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def update_admin_ticket(
    ticket_number: str,
    *,
    status: str,
    priority: str,
    state: MutableMapping[str, Any],
    admin_updater: Callable[..., dict[str, Any]] = admin_update_ticket,
) -> dict[str, Any]:
    """Update ticket status and priority via admin_update_ticket()."""
    admin_identity = get_admin_identity(state)
    if admin_identity is None:
        return {
            "status": "unauthorized",
            "error": "Administrator authentication is required.",
        }

    try:
        updated = admin_updater(
            ticket_number,
            {"status": status, "priority": priority},
            auth_context=admin_identity,
        )
        return {"status": "ok", "ticket": updated}
    except (ValidationError, AuthorizationError, TicketNotFoundError) as exc:
        return {"status": "error", "error": str(exc)}
    except TicketServiceError:
        return {
            "status": "error",
            "error": "Unable to update ticket status/priority right now.",
        }


def _render_admin_login() -> Optional[AuthenticatedIdentity]:
    """Render administrator authentication check and login form."""
    identity = get_admin_identity(st.session_state)
    if identity is not None:
        col_info, col_out = st.columns([4, 1])
        with col_info:
            st.success(f"Signed in as Administrator: **{identity.user_id}**")
        with col_out:
            if st.button("Sign Out", key="admin_signout", use_container_width=True):
                clear_admin_session(st.session_state)
                st.rerun()
        return identity

    if not is_admin_configured():
        _, center_col, _ = st.columns([1, 1.4, 1])
        with center_col:
            st.warning(
                "**Administrator authentication is not configured.** To enable the "
                "Admin Dashboard, set `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH` "
                "(generated with `services.auth_service.hash_password()`) or "
                "`ADMIN_PASSWORD` in `.env` or `.streamlit/secrets.toml`."
            )
        return None

    _, center_col, _ = st.columns([1, 1.35, 1])
    with center_col:
        with st.container(border=True):
            st.subheader("🛡️ Admin Sign In")
            st.caption("Sign in with your administrator credentials.")
            with st.form("admin_login_form", border=False):
                username = st.text_input(
                    "Username", placeholder="Enter admin username"
                )
                password = st.text_input(
                    "Password", type="password", placeholder="Enter admin password"
                )
                login_submitted = st.form_submit_button(
                    "Sign In", type="primary", use_container_width=True
                )

            if login_submitted:
                if not username.strip() or not password:
                    st.error("Please enter both username and password.")
                else:
                    outcome = authenticate_admin_session(
                        username, password, st.session_state
                    )
                    if outcome["status"] == "error":
                        st.error(outcome["error"])
                    else:
                        st.rerun()

    return None


def render_admin_page() -> None:
    """Render the Administrator Ticket Management Dashboard."""
    init_admin_session_state(st.session_state)

    admin_identity = _render_admin_login()
    if admin_identity is None:
        return

    st.header("Admin Ticket Dashboard")
    st.caption(
        "Manage all customer support tickets, inspect metrics, and update "
        "ticket status or priority."
    )

    with st.spinner("Loading database metrics..."):
        all_result = fetch_all_admin_tickets(st.session_state)

    if all_result["status"] != "ok":
        st.error(all_result.get("error", "Unable to load tickets."))
        return

    stats = compute_ticket_stats(all_result["tickets"])
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Tickets", stats["total"])
    m2.metric("Open", stats[STATUS_OPEN])
    m3.metric("In Progress", stats[STATUS_IN_PROGRESS])
    m4.metric("Resolved", stats[STATUS_RESOLVED])
    m5.metric("Closed", stats[STATUS_CLOSED])

    st.divider()
    st.subheader("Search & Filter Tickets")

    f1, f2, f3, f4, f5 = st.columns([2, 2, 1.5, 1.5, 1])
    with f1:
        search_ticket_number = st.text_input(
            "Search Ticket Number", placeholder="e.g., TKT-20261212"
        )
    with f2:
        search_email = st.text_input(
            "Search Customer Email", placeholder="e.g., alice@example.com"
        )
    with f3:
        filter_status = st.selectbox(
            "Status", options=["All"] + list(TICKET_STATUSES), key="admin_status_filter"
        )
    with f4:
        filter_priority = st.selectbox(
            "Priority",
            options=["All"] + list(TICKET_PRIORITIES),
            key="admin_priority_filter",
        )
    with f5:
        st.write("")
        st.write("")
        if st.button("Refresh", key="admin_refresh", use_container_width=True):
            st.rerun()

    filtered_result = fetch_all_admin_tickets(
        st.session_state,
        ticket_number=search_ticket_number,
        customer_email=search_email,
        status=filter_status,
        priority=filter_priority,
    )
    if filtered_result["status"] != "ok":
        st.error(filtered_result.get("error", "Unable to filter tickets."))
        return

    filtered_tickets = filtered_result["tickets"]
    if not filtered_tickets:
        st.info("No tickets match the current search or filter criteria.")
        return

    df = pd.DataFrame(
        [
            {
                "Ticket Number": t["ticket_number"],
                "Customer": t["customer_name"],
                "Email": t["customer_email"],
                "Subject": t["subject"],
                "Category": t["category"],
                "Priority": t["priority"],
                "Status": t["status"],
                "Created": format_timestamp(t["created_at"]),
                "Updated": format_timestamp(t["updated_at"]),
            }
            for t in filtered_tickets
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Ticket Details & Status Management")

    selected_number = st.selectbox(
        "Select Ticket",
        options=[t["ticket_number"] for t in filtered_tickets],
        key="admin_selected_ticket",
    )

    try:
        detail = admin_get_ticket(selected_number, auth_context=admin_identity)
    except (ValidationError, AuthorizationError, TicketNotFoundError, TicketServiceError) as exc:
        st.error(str(exc))
        return

    status_badge = format_badge_html(detail["status"], STATUS_COLORS)
    priority_badge = format_badge_html(detail["priority"], PRIORITY_COLORS)
    st.markdown(
        f"### `{detail['ticket_number']}` &nbsp; {status_badge} &nbsp; {priority_badge}",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"**Customer:** {detail['customer_name']} (`{detail['customer_email']}`) &nbsp;|&nbsp; "
        f"**Category:** {detail['category']}"
    )
    st.markdown(f"**Subject:** {detail['subject']}")
    st.text_area(
        "Issue Description",
        value=detail["description"],
        height=120,
        disabled=True,
    )

    with st.form("admin_update_ticket_form"):
        u1, u2 = st.columns(2)
        with u1:
            new_status = st.selectbox(
                "Update Status",
                options=list(TICKET_STATUSES),
                index=list(TICKET_STATUSES).index(detail["status"]),
            )
        with u2:
            new_priority = st.selectbox(
                "Update Priority",
                options=list(TICKET_PRIORITIES),
                index=list(TICKET_PRIORITIES).index(detail["priority"]),
            )
        save_btn = st.form_submit_button(
            "Apply Admin Update", type="primary", use_container_width=True
        )

    if save_btn:
        with st.spinner("Updating ticket..."):
            upd_outcome = update_admin_ticket(
                detail["ticket_number"],
                status=new_status,
                priority=new_priority,
                state=st.session_state,
            )
        if upd_outcome["status"] == "ok":
            st.success(
                f"Ticket **{detail['ticket_number']}** updated to "
                f"**{new_status}** ({new_priority})."
            )
            st.rerun()
        else:
            st.error(upd_outcome["error"])
