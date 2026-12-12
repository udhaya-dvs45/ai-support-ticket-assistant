"""Authentication and role-based authorization helpers.

This module enforces a strict separation between customer and administrator
identities. Raw email addresses or role strings supplied directly by users
or an LLM must never be trusted as proof of identity.

Streamlit UI integration (later phase):
    - Customer chatbot / portal: Authenticate the customer via login, email
      verification / OTP, OAuth, or an HMAC-signed session token verified
      with ``verify_customer_session_token()``, then store the resulting
      ``AuthenticatedIdentity`` in ``st.session_state`` and pass it as
      ``auth_context`` to ``ticket_service`` calls.
    - Admin dashboard: Prompt for admin credentials and call
      ``verify_admin_credentials(username, password)`` backed by environment
      variables (``ADMIN_USERNAME`` and ``ADMIN_PASSWORD_HASH`` or
      ``ADMIN_PASSWORD``), storing the verified ``AuthenticatedIdentity`` in
      ``st.session_state``.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from config.settings import load_environment
from utils.constants import ROLE_ADMIN, ROLE_CUSTOMER, VALID_ROLES
from utils.validators import ValidationError, validate_customer_email


class AuthenticationError(PermissionError):
    """Raised when credentials or session tokens cannot be verified."""


class AuthorizationError(PermissionError):
    """Raised when an actor lacks required role or ownership permissions."""


@dataclass(frozen=True)
class AuthenticatedIdentity:
    """Verified identity representing an authenticated customer or administrator."""

    role: str
    email: Optional[str] = None
    user_id: Optional[str] = None
    auth_method: str = "verified_session"
    is_verified: bool = True

    def __post_init__(self) -> None:
        if self.role not in VALID_ROLES:
            raise AuthorizationError(f"Unsupported identity role: {self.role!r}.")
        if self.role == ROLE_CUSTOMER:
            if not self.email:
                raise AuthorizationError(
                    "Customer identity must include a verified email address."
                )
            normalized = validate_customer_email(self.email)
            object.__setattr__(self, "email", normalized)


def _get_secret_setting(key: str) -> str:
    """Read an auth configuration value from environment or Streamlit secrets."""
    load_environment()
    env_value = os.getenv(key, "").strip()
    if env_value:
        return env_value

    try:
        import streamlit as st

        secrets = getattr(st, "secrets", None)
        if secrets is not None:
            secret_value = secrets.get(key)
            if secret_value is not None:
                cleaned = str(secret_value).strip()
                if cleaned:
                    return cleaned
    except Exception:
        return ""

    return ""


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """Create a PBKDF2-SHA256 password hash suitable for ADMIN_PASSWORD_HASH."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    salt_bytes = salt if salt is not None else os.urandom(16)
    iterations = 200_000
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, iterations
    )
    return f"pbkdf2_sha256${iterations}${salt_bytes.hex()}${derived.hex()}"


def _verify_password_hash(password: str, stored_hash: str) -> bool:
    """Verify a password against a PBKDF2-SHA256 hash using constant-time compare."""
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt_bytes = bytes.fromhex(parts[2])
        expected_digest = bytes.fromhex(parts[3])
    except ValueError:
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, iterations
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def is_admin_configured() -> bool:
    """Return True when admin authentication environment variables are configured."""
    username = _get_secret_setting("ADMIN_USERNAME")
    password_hash = _get_secret_setting("ADMIN_PASSWORD_HASH")
    password = _get_secret_setting("ADMIN_PASSWORD")
    return bool(username and (password_hash or password))


def verify_admin_credentials(username: str, password: str) -> AuthenticatedIdentity:
    """Verify administrator username and password from secure environment variables.

    Reads ``ADMIN_USERNAME`` and either ``ADMIN_PASSWORD_HASH`` (recommended,
    generated via ``hash_password()``) or ``ADMIN_PASSWORD``. Never uses
    hardcoded fallback credentials.
    """
    expected_username = _get_secret_setting("ADMIN_USERNAME")
    expected_hash = _get_secret_setting("ADMIN_PASSWORD_HASH")
    expected_password = _get_secret_setting("ADMIN_PASSWORD")

    if not expected_username or (not expected_hash and not expected_password):
        raise AuthenticationError(
            "Administrator authentication is not configured. Set ADMIN_USERNAME "
            "and ADMIN_PASSWORD_HASH (or ADMIN_PASSWORD) in environment variables."
        )

    if not isinstance(username, str) or not isinstance(password, str):
        raise AuthenticationError("Invalid administrator credentials.")

    username_ok = hmac.compare_digest(username.strip(), expected_username)
    if expected_hash:
        password_ok = _verify_password_hash(password, expected_hash)
    else:
        password_ok = hmac.compare_digest(password, expected_password)

    if not (username_ok and password_ok):
        raise AuthenticationError("Invalid administrator credentials.")

    return AuthenticatedIdentity(
        role=ROLE_ADMIN,
        user_id=expected_username,
        auth_method="env_admin_credentials",
        is_verified=True,
    )


def issue_customer_session_token(
    verified_email: str,
    user_id: Optional[str] = None,
    ttl_seconds: int = 3600,
) -> str:
    """Issue an HMAC-SHA256 signed token for an already-verified customer.

    Requires ``SESSION_SECRET_KEY`` in environment variables or Streamlit secrets.
    Must only be called after the UI/auth layer has verified the customer.
    """
    secret = _get_secret_setting("SESSION_SECRET_KEY")
    if not secret:
        raise AuthenticationError(
            "Session signing is not configured. Set SESSION_SECRET_KEY in "
            "environment variables."
        )
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")

    normalized_email = validate_customer_email(verified_email)
    payload = {
        "role": ROLE_CUSTOMER,
        "email": normalized_email,
        "user_id": user_id,
        "exp": int(time.time()) + ttl_seconds,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii")
    signature = hmac.new(
        secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{payload_b64}.{signature}"


def verify_customer_session_token(token: str) -> AuthenticatedIdentity:
    """Verify an HMAC-SHA256 customer session token and return an identity."""
    secret = _get_secret_setting("SESSION_SECRET_KEY")
    if not secret:
        raise AuthenticationError(
            "Session verification is not configured. Set SESSION_SECRET_KEY in "
            "environment variables."
        )
    if not isinstance(token, str) or "." not in token:
        raise AuthenticationError("Invalid session token format.")

    payload_b64, provided_sig = token.rsplit(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AuthenticationError("Invalid or tampered session token.")

    try:
        payload_bytes = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        raise AuthenticationError("Malformed session token payload.") from None

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise AuthenticationError("Customer session token has expired.")

    if payload.get("role") != ROLE_CUSTOMER:
        raise AuthenticationError("Session token does not grant customer access.")

    try:
        normalized_email = validate_customer_email(payload.get("email"))
    except ValidationError:
        raise AuthenticationError("Session token has an invalid customer email.") from None

    return AuthenticatedIdentity(
        role=ROLE_CUSTOMER,
        email=normalized_email,
        user_id=payload.get("user_id"),
        auth_method="signed_session_token",
        is_verified=True,
    )


def create_verified_customer_identity(
    verified_email: str,
    user_id: Optional[str] = None,
    auth_method: str = "streamlit_authenticated_session",
) -> AuthenticatedIdentity:
    """Construct a verified customer identity for the authenticated UI layer.

    Security note:
        Do NOT call this directly with unverified email input supplied in chat
        messages or LLM tool arguments. The calling authentication flow must
        first verify ownership of ``verified_email`` (e.g., via login, OTP, or
        OAuth) before constructing this identity.
    """
    normalized_email = validate_customer_email(verified_email)
    return AuthenticatedIdentity(
        role=ROLE_CUSTOMER,
        email=normalized_email,
        user_id=user_id,
        auth_method=auth_method,
        is_verified=True,
    )


def require_authenticated_customer(
    identity: Optional[AuthenticatedIdentity],
    expected_email: Optional[str] = None,
) -> AuthenticatedIdentity:
    """Verify that ``identity`` is an authenticated customer matching ownership."""
    if identity is None or not isinstance(identity, AuthenticatedIdentity):
        raise AuthorizationError(
            "Authenticated customer session is required. A raw email address "
            "alone cannot be used as proof of identity."
        )
    if not identity.is_verified or identity.role != ROLE_CUSTOMER or not identity.email:
        raise AuthorizationError("Valid authenticated customer identity is required.")

    if expected_email is not None:
        normalized_expected = validate_customer_email(expected_email)
        if not hmac.compare_digest(identity.email.lower(), normalized_expected):
            raise AuthorizationError(
                "You are not authorized to access tickets for another customer."
            )

    return identity


def require_admin(
    identity: Optional[AuthenticatedIdentity],
) -> AuthenticatedIdentity:
    """Verify that ``identity`` belongs to an authenticated administrator."""
    if identity is None or not isinstance(identity, AuthenticatedIdentity):
        raise AuthorizationError(
            "Authenticated administrator session is required for this operation."
        )
    if not identity.is_verified or identity.role != ROLE_ADMIN:
        raise AuthorizationError("Administrator privileges are required.")
    return identity
