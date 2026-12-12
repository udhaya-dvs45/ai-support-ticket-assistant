"""Workflow tests for Groq LLM chat completions and bounded tool-calling loop."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from groq import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError as GroqAuthenticationError,
    RateLimitError,
)
from sqlalchemy.orm import Session

from ai.llm import (
    DEFAULT_GROQ_MODEL,
    LLMConfigurationError,
    LLMError,
    LLMToolLoopError,
    create_groq_client,
    get_groq_model,
    run_support_chat,
)
from services.auth_service import AuthenticatedIdentity
from services.ticket_service import get_ticket


def _make_tool_call(call_id: str, name: str, arguments: Any) -> SimpleNamespace:
    args_str = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=args_str),
    )


def _make_response(content: str = "", tool_calls: list[Any] | None = None) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeGroqClient:
    """Deterministic mock Groq client returning queued chat completion responses."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs: Any) -> Any:
        # Snapshot mutable messages list at call time for assertions.
        captured = dict(kwargs)
        captured["messages"] = [dict(m) for m in kwargs["messages"]]
        self.calls.append(captured)
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


class TestGroqClientAndModelConfig:
    def test_model_configuration_defaults_and_overrides(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GROQ_MODEL", raising=False)
        assert get_groq_model() == DEFAULT_GROQ_MODEL
        assert DEFAULT_GROQ_MODEL == "openai/gpt-oss-120b"

        monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
        assert get_groq_model() == "openai/gpt-oss-20b"
        assert get_groq_model("qwen/qwen3.8-27b") == "qwen/qwen3.8-27b"

        with pytest.raises(LLMConfigurationError):
            get_groq_model("   ")

    def test_create_groq_client_handles_missing_key_safely(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = create_groq_client()
        assert client is not None

        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        with pytest.raises(LLMConfigurationError, match="GROQ_API_KEY"):
            create_groq_client()

        with pytest.raises(LLMConfigurationError):
            create_groq_client("   ")


class TestSupportChatWorkflows:
    def test_follow_up_question_without_tool_call(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        fake_client = FakeGroqClient(
            [
                _make_response(
                    content="Could you please share the subject and category for your issue?"
                )
            ]
        )

        result = run_support_chat(
            [{"role": "user", "content": "I want to open a ticket."}],
            auth_context=customer_identity,
            session=db_session,
            client=fake_client,
        )

        assert "subject" in result.reply
        assert result.tool_calls_executed == []
        assert result.iterations == 1
        assert result.messages[0]["role"] == "system"
        assert "alice@example.com" in result.messages[0]["content"]

    def test_create_and_retrieve_workflow_via_tool_calling(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        create_call = _make_tool_call(
            "call_create_1",
            "create_ticket",
            {
                "customer_name": "Alice Smith",
                "customer_email": "alice@example.com",
                "subject": "VPN disconnects",
                "description": "Drops every 10 minutes.",
                "category": "Technical",
                "priority": "High",
            },
        )
        fake_client = FakeGroqClient(
            [
                _make_response(tool_calls=[create_call]),
                _make_response(content="Your ticket has been created."),
            ]
        )

        result = run_support_chat(
            [{"role": "user", "content": "Create a high priority VPN ticket."}],
            auth_context=customer_identity,
            session=db_session,
            client=fake_client,
        )

        assert result.reply == "Your ticket has been created."
        assert result.iterations == 2
        assert len(result.tool_calls_executed) == 1
        executed = result.tool_calls_executed[0]
        assert executed["name"] == "create_ticket"
        assert executed["result"]["success"] is True
        ticket_number = executed["result"]["data"]["ticket_number"]

        # Verify persisted in DB
        persisted = get_ticket(
            ticket_number,
            "alice@example.com",
            auth_context=customer_identity,
            session=db_session,
        )
        assert persisted["subject"] == "VPN disconnects"

        # Second conversation turn: retrieve & track in multiple tool calls
        second_client = FakeGroqClient(
            [
                _make_response(
                    tool_calls=[
                        _make_tool_call(
                            "call_get_1", "get_ticket", {"ticket_number": ticket_number}
                        ),
                        _make_tool_call(
                            "call_track_1",
                            "track_ticket_status",
                            {"ticket_number": ticket_number},
                        ),
                    ]
                ),
                _make_response(
                    content=f"Ticket {ticket_number} is currently Open with High priority."
                ),
            ]
        )

        follow_up_history = result.messages + [
            {"role": "user", "content": f"Check details and status for {ticket_number}."}
        ]
        turn_two = run_support_chat(
            follow_up_history,
            auth_context=customer_identity,
            session=db_session,
            client=second_client,
        )
        assert ticket_number in turn_two.reply
        assert len(turn_two.tool_calls_executed) == 2
        assert all(item["result"]["success"] for item in turn_two.tool_calls_executed)

    def test_malformed_tool_args_and_unauthorized_error_passed_back_to_groq(
        self, db_session: Session
    ) -> None:
        bad_call = _make_tool_call("call_bad", "get_ticket", "{broken-json")
        unauth_call = _make_tool_call(
            "call_unauth", "track_ticket_status", {"ticket_number": "TKT-20261212-A1B2C3"}
        )
        fake_client = FakeGroqClient(
            [
                _make_response(tool_calls=[bad_call, unauth_call]),
                _make_response(content="Please sign in first and provide a valid ticket number."),
            ]
        )

        result = run_support_chat(
            [{"role": "user", "content": "Track my ticket"}],
            auth_context=None,
            session=db_session,
            client=fake_client,
        )

        assert len(result.tool_calls_executed) == 2
        assert result.tool_calls_executed[0]["result"]["error_type"] == "validation_error"
        assert result.tool_calls_executed[1]["result"]["error_type"] == "authorization_error"
        assert "sign in" in result.reply

    def test_tool_call_loop_limit_enforced(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        infinite_call = _make_tool_call(
            "call_loop", "track_ticket_status", {"ticket_number": "TKT-20261212-000000"}
        )
        fake_client = FakeGroqClient(
            [
                _make_response(tool_calls=[infinite_call]),
                _make_response(tool_calls=[infinite_call]),
                _make_response(tool_calls=[infinite_call]),
            ]
        )

        with pytest.raises(LLMToolLoopError, match="Exceeded maximum tool-call limit"):
            run_support_chat(
                [{"role": "user", "content": "Track loop"}],
                auth_context=customer_identity,
                session=db_session,
                client=fake_client,
                max_tool_iterations=2,
            )
        assert len(fake_client.calls) == 2

    def test_groq_api_errors_handled_without_exposing_api_key(
        self, monkeypatch: pytest.MonkeyPatch, db_session: Session
    ) -> None:
        secret_key = "gsk_super_secret_should_never_leak"
        monkeypatch.setenv("GROQ_API_KEY", secret_key)

        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp_401 = httpx.Response(401, request=req)
        resp_429 = httpx.Response(429, request=req)

        for err, expected_text in (
            (
                GroqAuthenticationError(
                    f"Invalid key {secret_key}", response=resp_401, body=None
                ),
                "authentication failed",
            ),
            (
                RateLimitError("Too many requests", response=resp_429, body=None),
                "rate limit",
            ),
            (APITimeoutError(request=req), "timed out"),
            (APIConnectionError(request=req), "Unable to reach"),
        ):
            failing_client = FakeGroqClient([err])
            with pytest.raises(LLMError) as exc_info:
                run_support_chat(
                    [{"role": "user", "content": "Hello"}],
                    session=db_session,
                    client=failing_client,
                )
            assert expected_text in str(exc_info.value)
            assert secret_key not in str(exc_info.value)

    def test_invalid_inputs_and_empty_groq_responses_rejected(
        self, db_session: Session
    ) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            run_support_chat([], session=db_session, client=FakeGroqClient([]))

        with pytest.raises(ValueError, match="max_tool_iterations"):
            run_support_chat(
                [{"role": "user", "content": "Hi"}],
                session=db_session,
                client=FakeGroqClient([]),
                max_tool_iterations=0,
            )

        empty_choices_client = FakeGroqClient([SimpleNamespace(choices=[])])
        with pytest.raises(LLMError, match="empty response"):
            run_support_chat(
                [{"role": "user", "content": "Hi"}],
                session=db_session,
                client=empty_choices_client,
            )

        empty_content_client = FakeGroqClient([_make_response(content="   ")])
        with pytest.raises(LLMError, match="empty assistant reply"):
            run_support_chat(
                [{"role": "user", "content": "Hi"}],
                session=db_session,
                client=empty_content_client,
            )
