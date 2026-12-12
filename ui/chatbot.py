"""Customer-facing AI chatbot interface backed by Groq tool calling."""

from __future__ import annotations

from typing import Any, Callable, MutableMapping, Optional
import uuid

import streamlit as st

from ai.llm import LLMConfigurationError, LLMError, LLMToolLoopError, run_support_chat
from ui import (
    PRIORITY_COLORS,
    STATUS_COLORS,
    format_badge_html,
    get_customer_identity,
    init_customer_session_state,
)


def extract_created_tickets(tool_calls_executed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract newly created ticket payloads from successful create_ticket calls."""
    created: list[dict[str, Any]] = []
    for call in tool_calls_executed:
        if call.get("name") == "create_ticket":
            result = call.get("result") or {}
            if result.get("success") is True and isinstance(result.get("data"), dict):
                created.append(result["data"])
    return created


def process_chat_turn(
    user_prompt: str,
    state: MutableMapping[str, Any],
    *,
    prompt_id: Optional[str] = None,
    chat_runner: Callable[..., Any] = run_support_chat,
) -> dict[str, Any]:
    """Process one customer chat message safely while preventing duplicate reruns.

    Args:
        user_prompt: Raw text entered by the user.
        state: Mutable session-state mapping (typically ``st.session_state``).
        prompt_id: Optional unique turn identifier used to prevent duplicate
            execution if Streamlit reruns with the same submission.
        chat_runner: Callable matching ``ai.llm.run_support_chat`` (injectable
            for testing).

    Returns:
        Dictionary summarizing outcome (``status``, ``reply``, ``created_tickets``,
        and optional ``error``).
    """
    init_customer_session_state(state)
    cleaned_prompt = user_prompt.strip() if isinstance(user_prompt, str) else ""
    if not cleaned_prompt:
        return {
            "status": "ignored",
            "reply": "",
            "created_tickets": [],
            "error": "Please enter a message before sending.",
        }

    if prompt_id is not None and state.get("chat_last_prompt_id") == prompt_id:
        return {
            "status": "duplicate",
            "reply": "",
            "created_tickets": [],
        }

    customer_identity = get_customer_identity(state)
    llm_history = list(state.get("chat_llm_messages", []))
    # Strip any prior system prompt so build_system_prompt reflects current auth state.
    if llm_history and llm_history[0].get("role") == "system":
        llm_history = llm_history[1:]

    candidate_messages = llm_history + [{"role": "user", "content": cleaned_prompt}]

    try:
        chat_result = chat_runner(
            candidate_messages,
            auth_context=customer_identity,
        )
    except LLMConfigurationError:
        error_msg = (
            "The AI assistant is not configured yet. Please verify GROQ_API_KEY "
            "in your environment settings."
        )
        return {"status": "error", "reply": "", "created_tickets": [], "error": error_msg}
    except LLMToolLoopError:
        error_msg = (
            "The assistant needed too many steps to complete your request. "
            "Please rephrase or break your request into smaller steps."
        )
        return {"status": "error", "reply": "", "created_tickets": [], "error": error_msg}
    except LLMError as exc:
        return {"status": "error", "reply": "", "created_tickets": [], "error": str(exc)}
    except Exception:
        return {
            "status": "error",
            "reply": "",
            "created_tickets": [],
            "error": "An unexpected error occurred while contacting the AI assistant.",
        }

    created_tickets = extract_created_tickets(chat_result.tool_calls_executed)
    state["chat_llm_messages"] = chat_result.messages

    display_messages = list(state.get("chat_display_messages", []))
    display_messages.append({"role": "user", "content": cleaned_prompt})
    display_messages.append(
        {
            "role": "assistant",
            "content": chat_result.reply,
            "tool_calls": chat_result.tool_calls_executed,
            "created_tickets": created_tickets,
        }
    )
    state["chat_display_messages"] = display_messages

    if prompt_id is not None:
        state["chat_last_prompt_id"] = prompt_id

    return {
        "status": "ok",
        "reply": chat_result.reply,
        "created_tickets": created_tickets,
    }


def reset_chat_conversation(state: MutableMapping[str, Any]) -> None:
    """Clear conversation history in session state."""
    state["chat_display_messages"] = []
    state["chat_llm_messages"] = []
    state["chat_last_prompt_id"] = None


def _render_ticket_confirmation(ticket: dict[str, Any]) -> None:
    """Display a confirmation box for a ticket created during chat."""
    status_badge = format_badge_html(ticket.get("status", "Open"), STATUS_COLORS)
    priority_badge = format_badge_html(ticket.get("priority", "Medium"), PRIORITY_COLORS)
    st.success(f"Ticket created: **{ticket.get('ticket_number', '')}**")
    st.markdown(
        f"**Subject:** {ticket.get('subject', '')} &nbsp;|&nbsp; "
        f"**Category:** {ticket.get('category', '')} &nbsp;|&nbsp; "
        f"{status_badge} &nbsp; {priority_badge}",
        unsafe_allow_html=True,
    )


def render_chatbot_page() -> None:
    """Render the Streamlit AI Support Chatbot page."""
    init_customer_session_state(st.session_state)

    col_title, col_reset = st.columns([4, 1])
    with col_title:
        st.header("Customer Support AI Assistant")
        st.caption(
            "Ask to create a new support ticket, check status, update details, "
            "or ask questions about ticket statuses and priorities."
        )
    with col_reset:
        if st.button("New Chat", use_container_width=True):
            reset_chat_conversation(st.session_state)
            st.rerun()

    customer_identity = get_customer_identity(st.session_state)
    if customer_identity is None:
        st.info(
            "You can submit a new support ticket right away in chat. "
            "To retrieve, update, or track existing tickets, sign in on the "
            "**Track My Tickets** page (or via the sidebar session panel) first."
        )
    else:
        st.caption(f"Verified customer session: **{customer_identity.email}**")

    display_messages = st.session_state.get("chat_display_messages", [])
    if not display_messages:
        with st.chat_message("assistant"):
            st.write(
                "Hello! I'm your AI Support Assistant. Tell me what issue you're "
                "experiencing to open a ticket, or share a ticket number to check "
                "its status."
            )

    for message in display_messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
            for created_ticket in message.get("created_tickets", []):
                _render_ticket_confirmation(created_ticket)

    user_prompt = st.chat_input("Describe your issue or ask about a ticket...")
    if user_prompt:
        turn_id = f"turn-{uuid.uuid4().hex}"
        with st.chat_message("user"):
            st.write(user_prompt.strip())
        with st.spinner("Thinking and checking your request..."):
            outcome = process_chat_turn(
                user_prompt,
                st.session_state,
                prompt_id=turn_id,
            )

        if outcome["status"] == "error":
            st.error(outcome["error"])
        elif outcome["status"] == "ok":
            st.rerun()
