"""Database package exposing connection utilities and ORM models."""

from database.connection import (
    DatabaseConnectionError,
    dispose_engine,
    get_db_session,
    get_engine,
    get_session_factory,
    test_connection,
)
from database.models import Base, Ticket

__all__ = [
    "Base",
    "Ticket",
    "DatabaseConnectionError",
    "dispose_engine",
    "get_db_session",
    "get_engine",
    "get_session_factory",
    "test_connection",
]
