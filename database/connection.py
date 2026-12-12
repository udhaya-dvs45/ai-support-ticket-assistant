"""PostgreSQL database connection and session management via SQLAlchemy 2.x."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Optional
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from config.settings import MissingConfigurationError, get_settings


class DatabaseConnectionError(RuntimeError):
    """Raised when connecting to PostgreSQL fails, with credentials redacted."""


_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def _normalize_database_url(database_url: str) -> str:
    """Normalize PostgreSQL URLs to explicitly use the psycopg3 driver."""
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url[len("postgres://") :]
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url[len("postgresql://") :]
    return database_url


def _build_connect_args(database_url: str) -> dict[str, Any]:
    """Build safe driver connection arguments (including SSL for Neon)."""
    parsed = urlsplit(database_url)
    if not parsed.scheme.startswith("postgresql"):
        return {}

    connect_args: dict[str, Any] = {"connect_timeout": 10}
    query_params = parse_qs(parsed.query)
    hostname = parsed.hostname or ""

    # Enforce SSL for Neon hosts when sslmode is not already specified in the URL.
    if "sslmode" not in query_params and "neon.tech" in hostname:
        connect_args["sslmode"] = "require"

    return connect_args


def _create_configured_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine tuned for Neon serverless PostgreSQL."""
    normalized_url = _normalize_database_url(database_url)
    connect_args = _build_connect_args(normalized_url)

    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }

    if normalized_url.startswith("postgresql"):
        engine_kwargs.update(
            {
                "pool_size": 5,
                "max_overflow": 10,
                "pool_timeout": 30,
                "pool_recycle": 300,
            }
        )

    return create_engine(normalized_url, **engine_kwargs)


def get_engine() -> Engine:
    """Return the lazily initialized singleton SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = _create_configured_engine(settings.database_url)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the lazily initialized SQLAlchemy session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


@contextmanager
def get_db_session() -> Iterator[Session]:
    """Provide a transactional database session that always closes cleanly."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def dispose_engine() -> None:
    """Dispose the active SQLAlchemy engine and reset cached factories."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def _classify_connection_error(exc: Exception) -> str:
    """Map database connection exceptions to safe, actionable user messages."""
    detail = str(exc).lower()
    if "password authentication failed" in detail or "role" in detail:
        return (
            "PostgreSQL authentication failed. Verify the username and password "
            "in DATABASE_URL."
        )
    if "could not resolve" in detail or "getaddrinfo failed" in detail or "name or service not known" in detail:
        return (
            "Could not resolve the Neon PostgreSQL host. Check your network "
            "connection and verify the host name in DATABASE_URL."
        )
    if "ssl" in detail or "certificate" in detail:
        return (
            "SSL/TLS handshake with PostgreSQL failed. Ensure your Neon "
            "DATABASE_URL includes '?sslmode=require'."
        )
    if "timeout" in detail or "timed out" in detail:
        return (
            "Connection to Neon PostgreSQL timed out. The Neon compute endpoint "
            "may be waking up or unreachable over the network."
        )
    if "database" in detail and "does not exist" in detail:
        return (
            "Target PostgreSQL database does not exist. Verify the database name "
            "at the end of DATABASE_URL."
        )
    return (
        "Failed to connect to PostgreSQL. Verify DATABASE_URL in .env or "
        ".streamlit/secrets.toml and ensure the database is reachable."
    )


def test_connection() -> bool:
    """Verify PostgreSQL connectivity by executing ``SELECT 1``.

    Raises:
        DatabaseConnectionError: If settings are missing or the query fails.
    """
    try:
        engine = get_engine()
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar_one()
        return result == 1
    except MissingConfigurationError as exc:
        raise DatabaseConnectionError(str(exc)) from None
    except (OperationalError, SQLAlchemyError, OSError) as exc:
        raise DatabaseConnectionError(_classify_connection_error(exc)) from None
