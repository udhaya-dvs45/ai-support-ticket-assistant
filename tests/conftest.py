"""Shared pytest fixtures providing isolated database and auth contexts.

Safety guarantees:
    - Tests NEVER connect to the production Neon PostgreSQL database.
    - If ``TEST_DATABASE_URL`` is set (and distinct from ``DATABASE_URL``),
      tests use that database; otherwise they use a per-test isolated SQLite
      database file under pytest's ``tmp_path``.
    - Production ``.env`` credential loading is bypassed during tests unless a
      test explicitly opts into it.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

import config.settings as settings_module
import database.connection as db_connection
from database.models import Base
from services.auth_service import (
    AuthenticatedIdentity,
    create_verified_customer_identity,
    hash_password,
    issue_customer_session_token,
    verify_admin_credentials,
    verify_customer_session_token,
)


def _resolve_test_database_url(tmp_path: Path) -> str:
    """Resolve an isolated test database URL without ever falling back to DATABASE_URL."""
    test_db_url = os.getenv("TEST_DATABASE_URL", "").strip()
    prod_db_url = os.getenv("DATABASE_URL", "").strip()

    if test_db_url:
        if prod_db_url and test_db_url == prod_db_url:
            raise RuntimeError(
                "TEST_DATABASE_URL must be separate from production DATABASE_URL."
            )
        return test_db_url

    sqlite_path = tmp_path / "test_support_tickets.db"
    return f"sqlite:///{sqlite_path.as_posix()}"


@pytest.fixture(autouse=True)
def isolated_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[str]:
    """Isolate every test from production .env and Neon PostgreSQL."""
    db_connection.dispose_engine()
    test_db_url = _resolve_test_database_url(tmp_path)

    # Point dotenv away from the real .env and override DATABASE_URL for tests.
    monkeypatch.setattr(
        settings_module, "DEFAULT_ENV_PATH", tmp_path / "nonexistent.env"
    )
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key-not-used")

    # Configure deterministic test-only auth credentials via environment vars.
    monkeypatch.setenv("ADMIN_USERNAME", "support_admin")
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        hash_password("TestAdmin!2026", salt=b"0123456789abcdef"),
    )
    monkeypatch.setenv("SESSION_SECRET_KEY", "test-session-signing-secret-2026")

    yield test_db_url

    db_connection.dispose_engine()


@pytest.fixture()
def test_engine(isolated_environment: str) -> Iterator[Engine]:
    """Create an isolated SQLAlchemy engine with all test tables."""
    engine = create_engine(isolated_environment, future=True)
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def test_session_factory(test_engine: Engine) -> sessionmaker[Session]:
    """Provide a SQLAlchemy session factory bound to the isolated test engine."""
    return sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


@pytest.fixture()
def db_session(test_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Provide a clean SQLAlchemy session per test and roll back/close afterward."""
    session = test_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def customer_identity(isolated_environment: str) -> AuthenticatedIdentity:
    """Verified customer identity issued via auth_service signed session token."""
    token = issue_customer_session_token("alice@example.com", user_id="cust-alice")
    return verify_customer_session_token(token)


@pytest.fixture()
def other_customer_identity(isolated_environment: str) -> AuthenticatedIdentity:
    """Second verified customer identity for cross-customer isolation tests."""
    return create_verified_customer_identity(
        "bob@example.com", user_id="cust-bob", auth_method="verified_session"
    )


@pytest.fixture()
def admin_identity(isolated_environment: str) -> AuthenticatedIdentity:
    """Verified administrator identity authenticated via auth_service."""
    return verify_admin_credentials("support_admin", "TestAdmin!2026")
