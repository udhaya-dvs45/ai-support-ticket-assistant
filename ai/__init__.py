"""AI integration package powered by Groq native tool/function calling."""

from ai.llm import (
    DEFAULT_GROQ_MODEL,
    DEFAULT_MAX_TOOL_ITERATIONS,
    ChatResult,
    LLMConfigurationError,
    LLMError,
    LLMToolLoopError,
    create_groq_client,
    get_groq_model,
    run_support_chat,
)
from ai.prompts import SYSTEM_PROMPT, build_system_prompt
from ai.tool_schemas import CUSTOMER_TOOL_NAMES, TOOL_SCHEMAS, get_tool_schemas
from ai.tools import execute_tool

__all__ = [
    "CUSTOMER_TOOL_NAMES",
    "DEFAULT_GROQ_MODEL",
    "DEFAULT_MAX_TOOL_ITERATIONS",
    "SYSTEM_PROMPT",
    "TOOL_SCHEMAS",
    "ChatResult",
    "LLMConfigurationError",
    "LLMError",
    "LLMToolLoopError",
    "build_system_prompt",
    "create_groq_client",
    "execute_tool",
    "get_groq_model",
    "get_tool_schemas",
    "run_support_chat",
]
