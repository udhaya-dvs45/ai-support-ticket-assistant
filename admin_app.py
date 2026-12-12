"""Independent administrator Streamlit application."""

from __future__ import annotations

import streamlit as st

from services.auth_service import is_admin_configured
from ui import (
    SHARED_PAGE_CSS,
    check_system_readiness,
    clear_admin_session,
    get_admin_identity,
    init_admin_session_state,
)
from ui.admin import render_admin_page

ADMIN_APP_TITLE = "Admin Portal — AI Support Ticket Management"


def _render_admin_sidebar() -> None:
    """Render administrator-only sidebar status and sign-out controls."""
    with st.sidebar:
        st.title("Admin Portal")
        st.caption("Restricted Support Management")

        st.divider()
        st.subheader("Administrator Session")

        admin = get_admin_identity(st.session_state)
        if admin is not None:
            st.caption(f"Signed in as: **{admin.user_id}**")
            if st.button("Sign Out", key="admin_sidebar_signout", use_container_width=True):
                clear_admin_session(st.session_state)
                st.rerun()
        else:
            st.caption("*Authentication required*")
            if not is_admin_configured():
                st.warning("Admin credentials are not configured in environment.")

        st.divider()
        if st.button(
            "Check System Status",
            key="admin_check_status",
            use_container_width=True,
        ):
            st.session_state["admin_system_status_cache"] = check_system_readiness()

        cached_status = st.session_state.get("admin_system_status_cache")
        if isinstance(cached_status, dict):
            if cached_status.get("ready"):
                st.success("PostgreSQL connected")
            else:
                st.error(cached_status.get("error", "Connection check failed."))


def main() -> None:
    """Configure and run the standalone administrator ticket portal."""
    st.set_page_config(
        page_title=ADMIN_APP_TITLE,
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(SHARED_PAGE_CSS, unsafe_allow_html=True)
    init_admin_session_state(st.session_state)

    st.title(ADMIN_APP_TITLE)
    _render_admin_sidebar()

    try:
        render_admin_page()
    except Exception:
        st.error(
            "An unexpected error occurred in the administrator portal. Please "
            "check your configuration or refresh the page."
        )


if __name__ == "__main__":
    main()
