"""Database initialization utility for creating PostgreSQL tables."""

from __future__ import annotations

import sys

from sqlalchemy.exc import SQLAlchemyError

from database.connection import DatabaseConnectionError, get_engine, test_connection
from database.models import Base, Ticket  # noqa: F401 - registers Ticket on Base.metadata


def init_db() -> None:
    """Verify PostgreSQL connectivity and create all registered tables."""
    test_connection()
    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def main() -> int:
    """CLI entry point for ``python -m database.init_db``."""
    try:
        init_db()
    except DatabaseConnectionError as exc:
        print(f"Database initialization failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "Database initialization failed while creating tables. "
            "Check database permissions and schema state.",
            file=sys.stderr,
        )
        return 1

    print("Database initialized successfully. All tables are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
