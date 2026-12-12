"""Unit and integration tests for app.py and ui/ modules."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from ai.llm import ChatResult, LLMConfigurationError, LLMError, LLMToolLoopError
from app import NAV_PAGES, check_system_readiness
from database.init_db import init_db
from services.auth_service import (
    AuthenticatedIdentity,
    AuthorizationError,
    issue_customer_session_token,
    require_admin,
)
from services.ticket_service import (
    admin_update_ticket,
    create_ticket,
    get_all_tickets,
)
from ui import (
    PRIORITY_COLORS,
    STATUS_COLORS,
    clear_admin_session,
    clear_customer_session,
    format_badge_html,
    format_timestamp,
    get_admin_identity,
    get_customer_identity,
    init_admin_session_state,
    init_customer_session_state,
    init_shared_session_state,
)
from ui.admin import (
    authenticate_admin_session,
    compute_ticket_stats,
    fetch_all_admin_tickets,
    update_admin_ticket,
)
from ui.chatbot import (
    extract_created_tickets,
    process_chat_turn,
    reset_chat_conversation,
)
from ui.dashboard import (
    load_customer_ticket_detail,
    load_customer_tickets,
    save_customer_ticket_updates,
    sign_in_customer_demo,
)
from ui.ticket_form import submit_ticket_form
from utils.constants import (
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
)


class TestSharedUIHelpers:
    def test_session_state_init_and_clear(
        self,
        customer_identity: AuthenticatedIdentity,
        admin_identity: AuthenticatedIdentity,
    ) -> None:
        state: dict[str, Any] = {}
        init_shared_session_state(state)
        assert state["customer_identity"] is None
        assert state["admin_identity"] is None
        assert state["chat_display_messages"] == []

        state["customer_identity"] = customer_identity
        state["admin_identity"] = admin_identity
        state["chat_display_messages"] = [{"role": "user", "content": "hi"}]

        assert get_customer_identity(state) == customer_identity
        assert get_admin_identity(state) == admin_identity

        clear_customer_session(state)
        assert get_customer_identity(state) is None
        assert state["chat_display_messages"] == []

        clear_admin_session(state)
        assert get_admin_identity(state) is None

    def test_badge_and_timestamp_formatting(self) -> None:
        badge = format_badge_html("<Open>", STATUS_COLORS)
        assert "&lt;Open&gt;" in badge
        assert "<Open>" not in badge
        assert "span" in format_badge_html("High", PRIORITY_COLORS)

        assert format_timestamp(None) == "—"
        assert format_timestamp("2026-12-12T10:15:30.123456+00:00") == "2026-12-12 10:15:30 UTC"


class TestChatbotUI:
    def test_multi_turn_chat_preserves_history_and_extracts_ticket(
        self, customer_identity: AuthenticatedIdentity
    ) -> None:
        state: dict[str, Any] = {"customer_identity": customer_identity}
        captured_histories: list[list[dict[str, Any]]] = []

        def fake_runner(messages, *, auth_context=None):
            captured_histories.append([dict(m) for m in messages])
            if len(captured_histories) == 1:
                return ChatResult(
                    reply="Please share the category for your ticket.",
                    messages=[
                        {"role": "system", "content": "sys"},
                        *messages,
                        {
                            "role": "assistant",
                            "content": "Please share the category for your ticket.",
                        },
                    ],
                    tool_calls_executed=[],
                    iterations=1,
                    model="openai/gpt-oss-120b",
                )
            return ChatResult(
                reply="Ticket TKT-20261212-ABC123 created.",
                messages=[
                    {"role": "system", "content": "sys"},
                    *messages,
                    {
                        "role": "assistant",
                        "content": "Ticket TKT-20261212-ABC123 created.",
                    },
                ],
                tool_calls_executed=[
                    {
                        "id": "c1",
                        "name": "create_ticket",
                        "result": {
                            "success": True,
                            "action": "create_ticket",
                            "data": {
                                "ticket_number": "TKT-20261212-ABC123",
                                "subject": "VPN Issue",
                                "category": "Technical",
                                "status": "Open",
                                "priority": "Medium",
                            },
                        },
                    }
                ],
                iterations=2,
                model="openai/gpt-oss-120b",
            )

        turn1 = process_chat_turn(
            "I cannot connect to VPN",
            state,
            prompt_id="p-1",
            chat_runner=fake_runner,
        )
        assert turn1["status"] == "ok"
        assert turn1["created_tickets"] == []

        # Duplicate prompt_id ignored on rerun
        dup = process_chat_turn(
            "I cannot connect to VPN",
            state,
            prompt_id="p-1",
            chat_runner=fake_runner,
        )
        assert dup["status"] == "duplicate"
        assert len(captured_histories) == 1

        turn2 = process_chat_turn(
            "Category is Technical",
            state,
            prompt_id="p-2",
            chat_runner=fake_runner,
        )
        assert turn2["status"] == "ok"
        assert len(turn2["created_tickets"]) == 1
        assert turn2["created_tickets"][0]["ticket_number"] == "TKT-20261212-ABC123"
        # System message stripped before re-sending, prior user+assistant preserved
        assert len(captured_histories[1]) == 3

        reset_chat_conversation(state)
        assert state["chat_display_messages"] == []
        assert state["chat_llm_messages"] == []

    def test_chatbot_handles_empty_and_groq_errors_gracefully(self) -> None:
        state: dict[str, Any] = {}
        empty = process_chat_turn("   ", state)
        assert empty["status"] == "ignored"

        for err, expected_substr in (
            (LLMConfigurationError("missing"), "GROQ_API_KEY"),
            (LLMToolLoopError("loop"), "too many steps"),
            (LLMError("Groq API rate limit reached."), "rate limit"),
            (RuntimeError("boom"), "unexpected error"),
        ):
            def failing_runner(messages, *, auth_context=None, exc=err):
                raise exc

            res = process_chat_turn("Help", state, chat_runner=failing_runner)
            assert res["status"] == "error"
            assert expected_substr in res["error"]

        assert extract_created_tickets(
            [{"name": "create_ticket", "result": {"success": False}}]
        ) == []


class TestManualTicketFormUI:
    def test_submit_ticket_form_creates_once_and_prevents_duplicates(self) -> None:
        init_db()
        state: dict[str, Any] = {}
        init_shared_session_state(state)

        outcome = submit_ticket_form(
            customer_name="Alice Smith",
            customer_email="alice@example.com",
            subject="Login error",
            description="401 on sign-in.",
            category="Authentication",
            priority="High",
            state=state,
            submission_id=1,
        )
        assert outcome["status"] == "ok"
        ticket_number = outcome["ticket"]["ticket_number"]
        assert ticket_number.startswith("TKT-")

        # Same submission_id simulates Streamlit rerun -> returns cached ticket
        rerun_outcome = submit_ticket_form(
            customer_name="Alice Smith",
            customer_email="alice@example.com",
            subject="Login error",
            description="401 on sign-in.",
            category="Authentication",
            priority="High",
            state=state,
            submission_id=1,
        )
        assert rerun_outcome["status"] == "duplicate"
        assert rerun_outcome["ticket"]["ticket_number"] == ticket_number

    def test_submit_ticket_form_validates_inputs(self) -> None:
        init_db()
        state: dict[str, Any] = {}
        bad_email = submit_ticket_form(
            customer_name="Alice",
            customer_email="not-an-email",
            subject="Sub",
            description="Desc",
            category="General",
            priority="Medium",
            state=state,
            submission_id=1,
        )
        assert bad_email["status"] == "error"
        assert "email" in bad_email["error"].lower()


class TestCustomerDashboardUI:
    def test_customer_tracking_and_permitted_updates(
        self, other_customer_identity: AuthenticatedIdentity
    ) -> None:
        init_db()
        alice_ticket = create_ticket(
            "Alice", "alice@example.com", "Old subject", "Old desc", "General"
        )
        create_ticket(
            "Bob", "bob@example.com", "Bob issue", "Private", "Billing"
        )

        unauthed_state: dict[str, Any] = {}
        assert load_customer_tickets(unauthed_state)["status"] == "unauthorized"
        assert (
            load_customer_ticket_detail(alice_ticket["ticket_number"], unauthed_state)[
                "status"
            ]
            == "unauthorized"
        )

        # Signed token login for Alice
        alice_state: dict[str, Any] = {}
        token = issue_customer_session_token("alice@example.com", user_id="u-alice")
        sign_in = sign_in_customer_demo("", alice_state, session_token=token)
        assert sign_in["status"] == "ok"

        listed = load_customer_tickets(alice_state)
        assert listed["status"] == "ok"
        assert len(listed["tickets"]) == 1
        assert listed["tickets"][0]["ticket_number"] == alice_ticket["ticket_number"]

        # Bob cannot inspect Alice's ticket via dashboard helper
        bob_state: dict[str, Any] = {"customer_identity": other_customer_identity}
        bob_detail = load_customer_ticket_detail(
            alice_ticket["ticket_number"], bob_state
        )
        assert bob_detail["status"] == "error"

        # Alice updates permitted fields
        updated = save_customer_ticket_updates(
            alice_ticket["ticket_number"],
            subject="New subject",
            description="Updated description",
            category="Account",
            state=alice_state,
        )
        assert updated["status"] == "ok"
        assert updated["ticket"]["subject"] == "New subject"
        assert updated["ticket"]["status"] == "Open"


class TestAdminDashboardUI:
    def test_admin_auth_stats_filtering_and_updates(
        self, customer_identity: AuthenticatedIdentity
    ) -> None:
        init_db()
        t1 = create_ticket("Alice", "alice@example.com", "Issue 1", "Desc 1", "Technical", priority="High")
        create_ticket("Bob", "bob@example.com", "Issue 2", "Desc 2", "Billing", priority="Low")

        # Customer identity cannot access admin helpers
        cust_state: dict[str, Any] = {"customer_identity": customer_identity}
        assert fetch_all_admin_tickets(cust_state)["status"] == "unauthorized"
        assert (
            update_admin_ticket(
                t1["ticket_number"], status="Closed", priority="Low", state=cust_state
            )["status"]
            == "unauthorized"
        )

        # Wrong admin password rejected
        admin_state: dict[str, Any] = {}
        bad_login = authenticate_admin_session("support_admin", "wrong", admin_state)
        assert bad_login["status"] == "error"

        # Valid admin credentials succeed
        ok_login = authenticate_admin_session(
            "support_admin", "TestAdmin!2026", admin_state
        )
        assert ok_login["status"] == "ok"

        all_res = fetch_all_admin_tickets(admin_state)
        assert all_res["status"] == "ok"
        stats = compute_ticket_stats(all_res["tickets"])
        assert stats == {
            "total": 2,
            STATUS_OPEN: 2,
            STATUS_IN_PROGRESS: 0,
            STATUS_RESOLVED: 0,
            STATUS_CLOSED: 0,
        }

        upd = update_admin_ticket(
            t1["ticket_number"],
            status="In Progress",
            priority="Critical",
            state=admin_state,
        )
        assert upd["status"] == "ok"
        assert upd["ticket"]["status"] == "In Progress"
        assert upd["ticket"]["priority"] == "Critical"

        filtered = fetch_all_admin_tickets(
            admin_state, status="In Progress", customer_email="alice"
        )
        assert len(filtered["tickets"]) == 1
        assert filtered["tickets"][0]["ticket_number"] == t1["ticket_number"]


class TestStreamlitAppIntegration:
    def test_check_system_readiness(self, monkeypatch: pytest.MonkeyPatch) -> None:
        init_db()
        ready = check_system_readiness()
        assert ready["ready"] is True

        monkeypatch.delenv("DATABASE_URL", raising=False)
        not_ready = check_system_readiness()
        assert not_ready["ready"] is False
        assert "DATABASE_URL" in not_ready["error"]

    def test_streamlit_app_renders_all_navigation_pages(self) -> None:
        init_db()
        app_path = Path(__file__).resolve().parent.parent / "app.py"
        at = AppTest.from_file(str(app_path))
        at.run(timeout=15)
        assert not at.exception
        assert at.title[0].value == "AI Support Ticket Management Assistant"

        for page_name in NAV_PAGES:
            at.sidebar.radio[0].set_value(page_name).run(timeout=15)
            assert not at.exception

    def test_streamlit_manual_form_and_admin_login_via_apptest(self) -> None:
        init_db()
        app_path = Path(__file__).resolve().parent.parent / "app.py"
        at = AppTest.from_file(str(app_path))
        at.run(timeout=15)

        # Navigate to Create Ticket and submit a valid ticket
        at.sidebar.radio[0].set_value("Create Ticket").run(timeout=15)
        at.text_input[0].set_value("Alice Smith")
        at.text_input[1].set_value("Integration")
        at.text_input[2].set_value("alice@example.com")
        at.text_input[3].set_value("Webhook timeout")
        at.text_area[0].set_value("Requests time out after 30s.")
        at.button[0].click().run(timeout=15)
        assert not at.exception
        assert any("TKT-" in msg.value for msg in at.success)

        # Navigate to Admin Dashboard and sign in
        at.sidebar.radio[0].set_value("Admin Dashboard").run(timeout=15)
        at.text_input[0].set_value("support_admin")
        at.text_input[1].set_value("TestAdmin!2026")
        at.button[0].click().run(timeout=15)
        assert not at.exception
        assert any(m.value == "1" for m in at.metric)


class TestSeparateCustomerAndAdminPortals:
    def test_entry_points_are_independent_of_app_and_each_other(self) -> None:
        root = Path(__file__).resolve().parent.parent
        customer_src = (root / "customer_app.py").read_text(encoding="utf-8")
        admin_src = (root / "admin_app.py").read_text(encoding="utf-8")

        def _imported_modules(source: str) -> set[str]:
            tree = ast.parse(source)
            mods: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    mods.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods.add(node.module)
            return mods

        customer_imports = _imported_modules(customer_src)
        admin_imports = _imported_modules(admin_src)

        assert "app" not in customer_imports
        assert "ui.admin" not in customer_imports
        assert "admin_app" not in customer_imports

        assert "app" not in admin_imports
        assert "ui.chatbot" not in admin_imports
        assert "ui.ticket_form" not in admin_imports
        assert "ui.dashboard" not in admin_imports
        assert "customer_app" not in admin_imports

    def test_session_state_isolation_and_privilege_escalation_blocked(
        self,
        customer_identity: AuthenticatedIdentity,
        admin_identity: AuthenticatedIdentity,
    ) -> None:
        customer_only_state: dict[str, Any] = {}
        init_customer_session_state(customer_only_state)
        assert "customer_identity" in customer_only_state
        assert "admin_identity" not in customer_only_state

        admin_only_state: dict[str, Any] = {}
        init_admin_session_state(admin_only_state)
        assert "admin_identity" in admin_only_state
        assert "customer_identity" not in admin_only_state

        # Tampering customer identity into admin_identity key must never grant admin role
        tampered_state: dict[str, Any] = {
            "customer_identity": customer_identity,
            "admin_identity": customer_identity,
        }
        assert get_admin_identity(tampered_state) is None
        assert fetch_all_admin_tickets(tampered_state)["status"] == "unauthorized"
        assert (
            update_admin_ticket(
                "TKT-20261212-A1B2C3",
                status="Closed",
                priority="Low",
                state=tampered_state,
            )["status"]
            == "unauthorized"
        )
        with pytest.raises(AuthorizationError):
            require_admin(customer_identity)

        # Logout clears only its own auth state
        shared_state: dict[str, Any] = {}
        init_shared_session_state(shared_state)
        shared_state["customer_identity"] = customer_identity
        shared_state["admin_identity"] = admin_identity
        shared_state["chat_display_messages"] = [{"role": "user", "content": "hi"}]

        clear_customer_session(shared_state)
        assert get_customer_identity(shared_state) is None
        assert get_admin_identity(shared_state) == admin_identity

        shared_state["customer_identity"] = customer_identity
        clear_admin_session(shared_state)
        assert get_admin_identity(shared_state) is None
        assert get_customer_identity(shared_state) == customer_identity

    def test_customer_app_renders_only_customer_pages(self) -> None:
        init_db()
        root = Path(__file__).resolve().parent.parent
        at = AppTest.from_file(str(root / "customer_app.py"))
        at.run(timeout=15)
        assert not at.exception
        assert "Customer Support Portal" in at.title[0].value

        nav_options = list(at.sidebar.radio[0].options)
        assert nav_options == ["Customer Chat", "Create Ticket", "Track My Tickets"]
        assert "Admin Dashboard" not in nav_options
        assert "admin_identity" not in at.session_state

        for page_name in nav_options:
            at.sidebar.radio[0].set_value(page_name).run(timeout=15)
            assert not at.exception

    def test_admin_app_blocks_unauthenticated_and_allows_authenticated_admin(self) -> None:
        init_db()
        created = create_ticket(
            "Alice",
            "alice@example.com",
            "Portal bug",
            "Button broken",
            "Technical",
            priority="Medium",
        )

        # Unauthenticated direct backend calls rejected
        with pytest.raises(AuthorizationError):
            get_all_tickets(auth_context=None)
        with pytest.raises(AuthorizationError):
            admin_update_ticket(
                created["ticket_number"], {"status": "Closed"}, auth_context=None
            )

        root = Path(__file__).resolve().parent.parent
        at = AppTest.from_file(str(root / "admin_app.py"))
        at.run(timeout=15)
        assert not at.exception
        assert "Admin Portal" in at.title[0].value
        assert "customer_identity" not in at.session_state

        # Before login: no metrics or ticket table exposed
        assert len(at.metric) == 0
        assert len(at.dataframe) == 0

        # Sign in via admin_app login form
        at.text_input[0].set_value("support_admin")
        at.text_input[1].set_value("TestAdmin!2026")
        at.button[0].click().run(timeout=15)
        assert not at.exception
        assert len(at.metric) == 5
        assert at.metric[0].value == "1"
        assert len(at.dataframe) == 1

        # Update status & priority inside admin_app
        status_box = next(s for s in at.selectbox if s.label == "Update Status")
        priority_box = next(s for s in at.selectbox if s.label == "Update Priority")
        apply_btn = next(b for b in at.button if b.label == "Apply Admin Update")
        status_box.set_value("Resolved")
        priority_box.set_value("Critical")
        apply_btn.click().run(timeout=15)
        assert not at.exception
        # Metric index 3 is Resolved; after st.rerun(), Resolved metric reflects 1
        assert at.metric[3].value == "1"

        # Confirm persisted via admin backend check
        admin_id = at.session_state["admin_identity"]
        refreshed = get_all_tickets(auth_context=admin_id)
        assert len(refreshed) == 1
        assert refreshed[0]["status"] == "Resolved"
        assert refreshed[0]["priority"] == "Critical"
