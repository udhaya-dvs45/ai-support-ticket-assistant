"""Groq LLM client configuration and bounded tool-calling chat workflow."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Any, Mapping, Optional, Sequence

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError as GroqAuthenticationError,
    Groq,
    GroqError,
    RateLimitError,
)
from sqlalchemy.orm import Session

from ai.prompts import build_system_prompt
from ai.tool_schemas import get_tool_schemas
from ai.tools import execute_tool
from config.settings import MissingConfigurationError, get_settings, load_environment
from services.auth_service import AuthenticatedIdentity

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_MAX_TOOL_ITERATIONS = 5
MAX_ALLOWED_TOOL_ITERATIONS = 10


class LLMError(RuntimeError):
    """Base exception for Groq LLM configuration and execution errors."""


class LLMConfigurationError(LLMError):
    """Raised when Groq API credentials or model settings are invalid."""


class LLMToolLoopError(LLMError):
    """Raised when tool calling exceeds the maximum allowed iterations."""


@dataclass(frozen=True)
class ChatResult:
    """Structured result returned by the bounded Groq tool-calling loop."""

    reply: str
    messages: list[dict[str, Any]]
    tool_calls_executed: list[dict[str, Any]]
    iterations: int
    model: str


def get_groq_model(model: Optional[str] = None) -> str:
    """Resolve the configured Groq model supporting native tool calling."""
    if model is not None:
        cleaned = model.strip()
        if not cleaned:
            raise LLMConfigurationError("Groq model name cannot be empty.")
        return cleaned

    load_environment()
    env_model = os.getenv("GROQ_MODEL", "").strip()
    return env_model or DEFAULT_GROQ_MODEL


def create_groq_client(api_key: Optional[str] = None) -> Groq:
    """Create a Groq client using configured credentials without exposing keys."""
    if api_key is not None:
        resolved_key = api_key.strip()
        if not resolved_key:
            raise LLMConfigurationError("GROQ_API_KEY cannot be empty.")
    else:
        try:
            resolved_key = get_settings().groq_api_key
        except MissingConfigurationError as exc:
            raise LLMConfigurationError(str(exc)) from None

    return Groq(api_key=resolved_key)


def _normalize_input_messages(
    messages: Sequence[Mapping[str, Any]],
    authenticated_email: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Copy caller messages and prepend the system prompt if not already set."""
    if not messages:
        raise ValueError("Conversation messages cannot be empty.")

    normalized: list[dict[str, Any]] = [dict(msg) for msg in messages]
    if normalized[0].get("role") != "system":
        normalized.insert(
            0,
            {
                "role": "system",
                "content": build_system_prompt(authenticated_email=authenticated_email),
            },
        )
    return normalized


def _format_assistant_tool_call_message(message: Any) -> dict[str, Any]:
    """Serialize a Groq assistant message containing tool_calls for replay."""
    serialized_calls: list[dict[str, Any]] = []
    for index, tool_call in enumerate(getattr(message, "tool_calls", None) or []):
        call_id = getattr(tool_call, "id", None) or f"call_{index}"
        fn = getattr(tool_call, "function", None)
        fn_name = getattr(fn, "name", "")
        fn_args = getattr(fn, "arguments", "{}")
        if not isinstance(fn_args, str):
            fn_args = json.dumps(fn_args)
        serialized_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": fn_name,
                    "arguments": fn_args,
                },
            }
        )

    return {
        "role": "assistant",
        "content": getattr(message, "content", None) or "",
        "tool_calls": serialized_calls,
    }


def _classify_groq_error(exc: Exception) -> str:
    """Convert Groq SDK exceptions into safe messages with no secrets exposed."""
    if isinstance(exc, GroqAuthenticationError):
        return (
            "Groq API authentication failed. Verify GROQ_API_KEY in your "
            "environment configuration."
        )
    if isinstance(exc, RateLimitError):
        return "Groq API rate limit reached. Please wait a moment and try again."
    if isinstance(exc, APITimeoutError):
        return "Groq API request timed out. Please try again."
    if isinstance(exc, APIConnectionError):
        return "Unable to reach the Groq API service. Check network connectivity."
    if isinstance(exc, APIStatusError):
        return (
            f"Groq API returned an error response (status {exc.status_code})."
        )
    return "An unexpected error occurred while communicating with the AI service."


def run_support_chat(
    messages: Sequence[Mapping[str, Any]],
    *,
    auth_context: Optional[AuthenticatedIdentity] = None,
    session: Optional[Session] = None,
    client: Optional[Any] = None,
    model: Optional[str] = None,
    max_tool_iterations: int = DEFAULT_MAX_TOOL_ITERATIONS,
    temperature: float = 0.2,
) -> ChatResult:
    """Execute a bounded Groq chat completion loop with native tool calling.

    Args:
        messages: Conversation history ending with the latest user message.
        auth_context: Verified customer identity from the application session.
        session: Optional SQLAlchemy session (primarily for isolated testing).
        client: Optional pre-configured/mocked Groq client.
        model: Optional Groq model override (defaults to ``DEFAULT_GROQ_MODEL``).
        max_tool_iterations: Maximum consecutive tool-calling rounds allowed.
        temperature: Sampling temperature passed to Groq chat completions.

    Returns:
        A ``ChatResult`` containing the final assistant reply, updated message
        history, and structured metadata for all executed tool calls.
    """
    if (
        isinstance(max_tool_iterations, bool)
        or not isinstance(max_tool_iterations, int)
        or max_tool_iterations < 1
        or max_tool_iterations > MAX_ALLOWED_TOOL_ITERATIONS
    ):
        raise ValueError(
            f"max_tool_iterations must be an integer between 1 and "
            f"{MAX_ALLOWED_TOOL_ITERATIONS}."
        )

    selected_model = get_groq_model(model)
    groq_client = client if client is not None else create_groq_client()
    authenticated_email = (
        auth_context.email if auth_context and auth_context.role == "customer" else None
    )
    working_messages = _normalize_input_messages(
        messages, authenticated_email=authenticated_email
    )
    tools = get_tool_schemas()
    executed_tool_calls: list[dict[str, Any]] = []

    for iteration in range(1, max_tool_iterations + 1):
        try:
            response = groq_client.chat.completions.create(
                model=selected_model,
                messages=working_messages,
                tools=tools,
                tool_choice="auto",
                temperature=temperature,
            )
        except GroqError as exc:
            raise LLMError(_classify_groq_error(exc)) from None
        except Exception:
            raise LLMError(
                "An unexpected error occurred while requesting an AI response."
            ) from None

        choices = getattr(response, "choices", None)
        if not choices:
            raise LLMError("Groq API returned an empty response with no choices.")

        assistant_msg = getattr(choices[0], "message", None)
        if assistant_msg is None:
            raise LLMError("Groq API response choice did not contain a message.")

        tool_calls = getattr(assistant_msg, "tool_calls", None)
        if not tool_calls:
            reply_text = (getattr(assistant_msg, "content", None) or "").strip()
            if not reply_text:
                raise LLMError("Groq API returned an empty assistant reply.")
            working_messages.append({"role": "assistant", "content": reply_text})
            return ChatResult(
                reply=reply_text,
                messages=working_messages,
                tool_calls_executed=executed_tool_calls,
                iterations=iteration,
                model=selected_model,
            )

        assistant_record = _format_assistant_tool_call_message(assistant_msg)
        working_messages.append(assistant_record)

        for call_record in assistant_record["tool_calls"]:
            tool_name = call_record["function"]["name"]
            raw_args = call_record["function"]["arguments"]
            tool_result = execute_tool(
                tool_name,
                raw_args,
                auth_context=auth_context,
                session=session,
            )
            executed_tool_calls.append(
                {
                    "id": call_record["id"],
                    "name": tool_name,
                    "result": tool_result,
                }
            )
            working_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_record["id"],
                    "name": tool_name,
                    "content": json.dumps(tool_result),
                }
            )

    raise LLMToolLoopError(
        f"Exceeded maximum tool-call limit ({max_tool_iterations} iterations) "
        "without a final assistant response."
    )
