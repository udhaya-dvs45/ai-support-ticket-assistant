"""Unit tests for ai/tool_schemas.py, ai/tools.py, and ai/prompts.py."""

from __future__ import annotations

import json

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.prompts import SYSTEM_PROMPT, build_system_prompt
from ai.tool_schemas import CUSTOMER_TOOL_NAMES, get_tool_schemas
from ai.tools import execute_tool
from services.auth_service import AuthenticatedIdentity
from services.ticket_service import admin_update_ticket, create_ticket


class TestToolSchemasAndPrompts:
    def test_only_four_customer_tools_exposed(self) -> None:
        schemas = get_tool_schemas()
        names = {item["function"]["name"] for item in schemas}
        assert names == CUSTOMER_TOOL_NAMES
        assert names == {
            "create_ticket",
            "get_ticket",
            "update_ticket",
            "track_ticket_status",
        }
        assert "get_all_tickets" not in names
        assert "admin_update_ticket" not in names

    def test_identity_fields_not_exposed_in_authenticated_tool_schemas(self) -> None:
        schemas = {item["function"]["name"]: item["function"]["parameters"] for item in get_tool_schemas()}
        for tool_name in ("get_ticket", "update_ticket", "track_ticket_status"):
            props = schemas[tool_name]["properties"]
            assert "customer_email" not in props
            assert "auth_context" not in props
            assert "role" not in props

        assert "status" not in schemas["update_ticket"]["properties"]
        assert "priority" not in schemas["update_ticket"]["properties"]

    def test_get_tool_schemas_returns_defensive_copy(self) -> None:
        first = get_tool_schemas()
        first[0]["function"]["name"] = "tampered"
        second = get_tool_schemas()
        assert second[0]["function"]["name"] == "create_ticket"

    def test_prompts_include_rules_and_session_context(self) -> None:
        assert "Open" in SYSTEM_PROMPT
        assert "Critical" in SYSTEM_PROMPT
        assert "NEVER invent" in SYSTEM_PROMPT

        authed = build_system_prompt("alice@example.com")
        assert "alice@example.com" in authed

        unauthed = build_system_prompt(None)
        assert "No verified customer session" in unauthed


class TestExecuteToolCreateTicket:
    def test_create_ticket_succeeds_with_dict_and_json_string(
        self, db_session: Session
    ) -> None:
        res = execute_tool(
            "create_ticket",
            {
                "customer_name": "Alice Smith",
                "customer_email": "alice@example.com",
                "subject": "Login issue",
                "description": "Cannot log into portal.",
                "category": "Authentication",
                "priority": "High",
            },
            session=db_session,
        )
        assert res["success"] is True
        assert res["action"] == "create_ticket"
        assert res["data"]["ticket_number"].startswith("TKT-")
        assert res["data"]["priority"] == "High"
        assert res["data"]["status"] == "Open"

        json_res = execute_tool(
            "create_ticket",
            json.dumps(
                {
                    "customer_name": "Bob Jones",
                    "customer_email": "bob@example.com",
                    "subject": "Billing query",
                    "description": "Double charge.",
                    "category": "Billing",
                }
            ),
            session=db_session,
        )
        assert json_res["success"] is True
        assert json_res["data"]["priority"] == "Medium"

    def test_create_ticket_missing_or_invalid_arguments(
        self, db_session: Session
    ) -> None:
        missing = execute_tool(
            "create_ticket",
            {"customer_name": "Alice"},
            session=db_session,
        )
        assert missing["success"] is False
        assert missing["error_type"] == "validation_error"
        assert "Missing required field" in missing["error"]

        bad_email = execute_tool(
            "create_ticket",
            {
                "customer_name": "Alice",
                "customer_email": "invalid-email",
                "subject": "Sub",
                "description": "Desc",
                "category": "General",
            },
            session=db_session,
        )
        assert bad_email["success"] is False
        assert bad_email["error_type"] == "validation_error"

        extra_arg = execute_tool(
            "create_ticket",
            {
                "customer_name": "Alice",
                "customer_email": "alice@example.com",
                "subject": "Sub",
                "description": "Desc",
                "category": "General",
                "status": "Closed",
            },
            session=db_session,
        )
        assert extra_arg["success"] is False
        assert extra_arg["error_type"] == "validation_error"

    def test_create_ticket_database_error_safe_message(
        self, db_session: Session, mocker
    ) -> None:
        mocker.patch.object(
            db_session,
            "commit",
            side_effect=SQLAlchemyError("postgresql://user:secret_pw@host/db"),
        )
        res = execute_tool(
            "create_ticket",
            {
                "customer_name": "Alice",
                "customer_email": "alice@example.com",
                "subject": "Sub",
                "description": "Desc",
                "category": "General",
            },
            session=db_session,
        )
        assert res["success"] is False
        assert res["error_type"] == "database_error"
        assert "secret_pw" not in res["error"]


class TestExecuteToolRetrieveUpdateTrack:
    def test_get_update_and_track_workflow(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        admin_identity: AuthenticatedIdentity,
    ) -> None:
        created = create_ticket(
            "Alice",
            "alice@example.com",
            "Original subject",
            "Original description",
            "General",
            session=db_session,
        )
        ticket_num = created["ticket_number"]

        got = execute_tool(
            "get_ticket",
            {"ticket_number": ticket_num},
            auth_context=customer_identity,
            session=db_session,
        )
        assert got["success"] is True
        assert got["data"]["subject"] == "Original subject"

        updated = execute_tool(
            "update_ticket",
            {"ticket_number": ticket_num, "subject": "Updated subject", "category": "Account"},
            auth_context=customer_identity,
            session=db_session,
        )
        assert updated["success"] is True
        assert updated["data"]["subject"] == "Updated subject"
        assert updated["data"]["category"] == "Account"

        admin_update_ticket(
            ticket_num,
            {"status": "In Progress", "priority": "Critical"},
            auth_context=admin_identity,
            session=db_session,
        )

        tracked = execute_tool(
            "track_ticket_status",
            {"ticket_number": ticket_num},
            auth_context=customer_identity,
            session=db_session,
        )
        assert tracked["success"] is True
        assert tracked["data"]["status"] == "In Progress"
        assert tracked["data"]["priority"] == "Critical"

    def test_unauthorized_cross_customer_and_spoofed_email_rejected(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        other_customer_identity: AuthenticatedIdentity,
    ) -> None:
        created = create_ticket(
            "Alice",
            "alice@example.com",
            "Private issue",
            "Details",
            "Account",
            session=db_session,
        )
        ticket_num = created["ticket_number"]

        # Unauthenticated session
        for tool_name, payload in (
            ("get_ticket", {"ticket_number": ticket_num}),
            ("update_ticket", {"ticket_number": ticket_num, "subject": "Hack"}),
            ("track_ticket_status", {"ticket_number": ticket_num}),
        ):
            res = execute_tool(tool_name, payload, auth_context=None, session=db_session)
            assert res["success"] is False
            assert res["error_type"] == "authorization_error"

        # Another authenticated customer cannot access Alice's ticket
        other_res = execute_tool(
            "get_ticket",
            {"ticket_number": ticket_num},
            auth_context=other_customer_identity,
            session=db_session,
        )
        assert other_res["success"] is False
        assert other_res["error_type"] == "authorization_error"

        # LLM attempting to inject customer_email or restricted fields is rejected
        spoof_res = execute_tool(
            "get_ticket",
            {"ticket_number": ticket_num, "customer_email": "alice@example.com"},
            auth_context=other_customer_identity,
            session=db_session,
        )
        assert spoof_res["success"] is False
        assert spoof_res["error_type"] == "validation_error"

        restricted_res = execute_tool(
            "update_ticket",
            {"ticket_number": ticket_num, "status": "Closed"},
            auth_context=customer_identity,
            session=db_session,
        )
        assert restricted_res["success"] is False
        assert restricted_res["error_type"] == "authorization_error"

    def test_nonexistent_ticket_and_empty_updates(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        not_found = execute_tool(
            "get_ticket",
            {"ticket_number": "TKT-20261212-000000"},
            auth_context=customer_identity,
            session=db_session,
        )
        assert not_found["success"] is False
        assert not_found["error_type"] == "not_found"

        empty_upd = execute_tool(
            "update_ticket",
            {"ticket_number": "TKT-20261212-000000"},
            auth_context=customer_identity,
            session=db_session,
        )
        assert empty_upd["success"] is False
        assert empty_upd["error_type"] == "validation_error"

    def test_unknown_admin_tools_and_malformed_arguments_rejected(
        self, db_session: Session, admin_identity: AuthenticatedIdentity
    ) -> None:
        for forbidden_tool in ("get_all_tickets", "admin_update_ticket", "drop_tables"):
            res = execute_tool(
                forbidden_tool,
                {},
                auth_context=admin_identity,
                session=db_session,
            )
            assert res["success"] is False
            assert res["error_type"] == "unknown_tool"

        bad_json = execute_tool(
            "get_ticket", "{not valid json", auth_context=admin_identity, session=db_session
        )
        assert bad_json["success"] is False
        assert bad_json["error_type"] == "validation_error"

        non_dict = execute_tool(
            "get_ticket", "[1, 2, 3]", auth_context=admin_identity, session=db_session
        )
        assert non_dict["success"] is False
        assert non_dict["error_type"] == "validation_error"
