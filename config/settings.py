"""Centralized configuration and secrets management.

Loads configuration from environment variables (via python-dotenv) with
Streamlit ``st.secrets`` as a deployment fallback. Sensitive values are
never logged, printed, or exposed in representations or error messages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

REQUIRED_ENV_VARS: tuple[str, ...] = ("DATABASE_URL", "GROQ_API_KEY")


class MissingConfigurationError(ValueError):
    """Raised when one or more required credentials are missing."""


@dataclass(frozen=True)
class Settings:
    """Application settings container with masked credential representations."""

    database_url: str = field(repr=False)
    groq_api_key: str = field(repr=False)

    def __repr__(self) -> str:
        db_status = "SET" if self.database_url else "MISSING"
        groq_status = "SET" if self.groq_api_key else "MISSING"
        return f"Settings(database_url=[{db_status}], groq_api_key=[{groq_status}])"


def load_environment(env_path: Optional[Path] = None) -> bool:
    """Load variables from a ``.env`` file without overriding existing env vars."""
    target_path = env_path or DEFAULT_ENV_PATH
    if target_path.is_file():
        return load_dotenv(dotenv_path=target_path, override=False)
    return False


def _read_from_streamlit_secrets(key: str) -> Optional[str]:
    """Read a secret from Streamlit ``st.secrets`` if available."""
    try:
        import streamlit as st

        secrets = getattr(st, "secrets", None)
        if secrets is None:
            return None
        value = secrets.get(key)
        if value is None:
            return None
        text = str(value).strip()
        return text or None
    except Exception:
        # Streamlit may raise when no secrets.toml exists or outside runtime.
        return None


def _get_credential(key: str) -> str:
    """Resolve a credential from environment variables, falling back to st.secrets."""
    env_value = os.getenv(key, "").strip()
    if env_value:
        return env_value

    secret_value = _read_from_streamlit_secrets(key)
    if secret_value:
        return secret_value

    return ""


def get_settings(
    env_path: Optional[Path] = None,
    validate: bool = True,
) -> Settings:
    """Load and optionally validate application credentials.

    Args:
        env_path: Optional explicit path to a ``.env`` file.
        validate: When True, raise ``MissingConfigurationError`` if any
            required variable is empty or unset.

    Returns:
        A ``Settings`` instance containing resolved credentials.
    """
    load_environment(env_path=env_path)

    database_url = _get_credential("DATABASE_URL")
    groq_api_key = _get_credential("GROQ_API_KEY")

    if validate:
        missing = [
            name
            for name, value in (
                ("DATABASE_URL", database_url),
                ("GROQ_API_KEY", groq_api_key),
            )
            if not value
        ]
        if missing:
            missing_list = ", ".join(missing)
            raise MissingConfigurationError(
                f"Missing required configuration variable(s): {missing_list}. "
                "Set them in your local .env file (copied from .env.example) "
                "or in .streamlit/secrets.toml for Streamlit deployment."
            )

    return Settings(database_url=database_url, groq_api_key=groq_api_key)


def get_config_status(env_path: Optional[Path] = None) -> dict[str, bool]:
    """Return boolean availability of required credentials without exposing values."""
    settings = get_settings(env_path=env_path, validate=False)
    return {
        "DATABASE_URL": bool(settings.database_url),
        "GROQ_API_KEY": bool(settings.groq_api_key),
    }
