"""Combined local development entry point for the AI Support Ticket Assistant.

For production or isolated deployment, run ``customer_app.py`` and
``admin_app.py`` independently.
"""

from __future__ import annotations

import streamlit as st

from ui import (
    SHARED_PAGE_CSS,
    check_system_readiness,
    clear_admin_session,
    clear_customer_session,
    get_admin_identity,
    get_customer_identity,
    init_shared_session_state,
)
from ui.admin import render_admin_page
from ui.chatbot import render_chatbot_page
from ui.dashboard import render_dashboard_page
from ui.ticket_form import render_ticket_form_page

APP_TITLE = "AI Support Ticket Management Assistant"

NAV_PAGES: tuple[str, ...] = (
    "Customer Chat",
    "Create Ticket",
    "Track My Tickets",
    "Admin Dashboard",
)


def _render_sidebar() -> str:
    """Render sidebar navigation, session status, and environment readiness."""
    with st.sidebar:
        st.title("Support Portal")
        st.caption("AI-Powered Ticket Management")

        selected_page = st.radio(
            "Navigation",
            options=list(NAV_PAGES),
            key="nav_page",
        )

        st.divider()
        st.subheader("Session Status")

        customer = get_customer_identity(st.session_state)
        if customer is not None:
            st.caption(f"Customer: **{customer.email}**")
            if st.button("Sign Out Customer", use_container_width=True):
                clear_customer_session(st.session_state)
                st.rerun()
        else:
            st.caption("Customer: *Not signed in*")

        admin = get_admin_identity(st.session_state)
        if admin is not None:
            st.caption(f"Admin: **{admin.user_id}**")
            if st.button("Sign Out Admin", use_container_width=True):
                clear_admin_session(st.session_state)
                st.rerun()

        st.divider()
        if st.button("Check System Status", use_container_width=True):
            st.session_state["system_status_cache"] = check_system_readiness()

        cached_status = st.session_state.get("system_status_cache")
        if isinstance(cached_status, dict):
            if cached_status.get("ready"):
                st.success("PostgreSQL connected")
            else:
                st.error(cached_status.get("error", "Connection check failed."))

            groq_set = cached_status.get("config", {}).get("GROQ_API_KEY", False)
            if groq_set:
                st.caption("Groq API key: Configured")
            else:
                st.warning("Groq API key: Missing")

    return selected_page


def main() -> None:
    """Configure Streamlit page and dispatch to the selected view."""
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="🎫",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(SHARED_PAGE_CSS, unsafe_allow_html=True)
    init_shared_session_state(st.session_state)

    st.title(APP_TITLE)
    selected_page = _render_sidebar()

    page_renderers = {
        "Customer Chat": render_chatbot_page,
        "Create Ticket": render_ticket_form_page,
        "Track My Tickets": render_dashboard_page,
        "Admin Dashboard": render_admin_page,
    }
    renderer = page_renderers.get(selected_page, render_chatbot_page)

    try:
        renderer()
    except Exception:
        st.error(
            "An unexpected UI error occurred. Please check your configuration "
            "or refresh the page."
        )


if __name__ == "__main__":
    main()
