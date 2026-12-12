"""Independent customer-facing Streamlit application."""

from __future__ import annotations

import streamlit as st

from ui import (
    SHARED_PAGE_CSS,
    check_system_readiness,
    clear_customer_session,
    get_customer_identity,
    init_customer_session_state,
)
from ui.chatbot import render_chatbot_page
from ui.dashboard import render_dashboard_page
from ui.ticket_form import render_ticket_form_page

CUSTOMER_APP_TITLE = "Customer Support Portal — AI Ticket Assistant"

CUSTOMER_NAV_PAGES: tuple[str, ...] = (
    "Customer Chat",
    "Create Ticket",
    "Track My Tickets",
)


def _render_customer_sidebar() -> str:
    """Render customer-only sidebar navigation and customer session status."""
    with st.sidebar:
        st.title("Customer Support")
        st.caption("AI-Powered Support Portal")

        selected_page = st.radio(
            "Navigation",
            options=list(CUSTOMER_NAV_PAGES),
            key="customer_nav_page",
        )

        st.divider()
        st.subheader("Customer Session")

        customer = get_customer_identity(st.session_state)
        if customer is not None:
            st.caption(f"Signed in as: **{customer.email}**")
            if st.button("Sign Out", key="customer_sidebar_signout", use_container_width=True):
                clear_customer_session(st.session_state)
                st.rerun()
        else:
            st.caption("*Not signed in*")

        st.divider()
        if st.button(
            "Check System Status",
            key="customer_check_status",
            use_container_width=True,
        ):
            st.session_state["customer_system_status_cache"] = check_system_readiness()

        cached_status = st.session_state.get("customer_system_status_cache")
        if isinstance(cached_status, dict):
            if cached_status.get("ready"):
                st.success("Support service connected")
            else:
                st.error(cached_status.get("error", "Connection check failed."))

            groq_set = cached_status.get("config", {}).get("GROQ_API_KEY", False)
            if groq_set:
                st.caption("AI Assistant: Configured")
            else:
                st.warning("AI Assistant: API key missing")

    return selected_page


def main() -> None:
    """Configure and run the standalone customer support portal."""
    st.set_page_config(
        page_title=CUSTOMER_APP_TITLE,
        page_icon="💬",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(SHARED_PAGE_CSS, unsafe_allow_html=True)
    init_customer_session_state(st.session_state)

    st.title(CUSTOMER_APP_TITLE)
    selected_page = _render_customer_sidebar()

    page_renderers = {
        "Customer Chat": render_chatbot_page,
        "Create Ticket": render_ticket_form_page,
        "Track My Tickets": render_dashboard_page,
    }
    renderer = page_renderers.get(selected_page, render_chatbot_page)

    try:
        renderer()
    except Exception:
        st.error(
            "An unexpected error occurred in the customer portal. Please refresh "
            "the page or contact support."
        )


if __name__ == "__main__":
    main()
