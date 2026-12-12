"""Integration and unit tests for database/connection.py, models.py, and init_db.py."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

import database.connection as db_connection
from database.connection import (
    DatabaseConnectionError,
    _build_connect_args,
    _normalize_database_url,
    get_db_session,
    get_engine,
    get_session_factory,
)
from database.init_db import init_db, main as init_db_main
from database.models import Base, Ticket


class TestDatabaseUrlAndArgs:
    def test_normalize_database_url_adds_psycopg_driver(self) -> None:
        assert _normalize_database_url("postgres://u:p@host/db").startswith(
            "postgresql+psycopg://"
        )
        assert _normalize_database_url("postgresql://u:p@host/db").startswith(
            "postgresql+psycopg://"
        )
        assert _normalize_database_url("sqlite:///test.db") == "sqlite:///test.db"

    def test_build_connect_args_enforces_ssl_for_neon_when_missing(self) -> None:
        args = _build_connect_args(
            "postgresql+psycopg://u:p@ep-test.aws.neon.tech/neondb"
        )
        assert args["sslmode"] == "require"
        assert args["connect_timeout"] == 10

        already_has_ssl = _build_connect_args(
            "postgresql+psycopg://u:p@ep-test.aws.neon.tech/neondb?sslmode=require"
        )
        assert "sslmode" not in already_has_ssl
        assert _build_connect_args("sqlite:///local.db") == {}


class TestDatabaseConnectionAndInit:
    def test_engine_and_connection_select_1(self) -> None:
        engine = get_engine()
        assert engine is get_engine()
        assert db_connection.test_connection() is True

    def test_init_db_creates_tickets_table(self) -> None:
        init_db()
        inspector = inspect(get_engine())
        assert "tickets" in inspector.get_table_names()
        column_names = {col["name"] for col in inspector.get_columns("tickets")}
        assert {
            "id",
            "ticket_number",
            "customer_name",
            "customer_email",
            "subject",
            "description",
            "category",
            "priority",
            "status",
            "created_at",
            "updated_at",
        }.issubset(column_names)

    def test_init_db_main_succeeds(self, capsys: pytest.CaptureFixture[str]) -> None:
        exit_code = init_db_main()
        captured = capsys.readouterr()
        assert exit_code == 0
        assert "Database initialized successfully" in captured.out

    def test_connection_error_never_exposes_credentials(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_connection.dispose_engine()
        secret_pwd = "SuperSecretPassword999"
        monkeypatch.setenv(
            "DATABASE_URL",
            f"postgresql://neondb_owner:{secret_pwd}@invalid.host.local:5432/neondb?sslmode=require",
        )

        with pytest.raises(DatabaseConnectionError) as exc_info:
            db_connection.test_connection()

        assert secret_pwd not in str(exc_info.value)
        assert "neondb_owner" not in str(exc_info.value)

    def test_missing_config_raises_safe_database_connection_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_connection.dispose_engine()
        monkeypatch.delenv("DATABASE_URL", raising=False)

        with pytest.raises(DatabaseConnectionError) as exc_info:
            db_connection.test_connection()

        assert "DATABASE_URL" in str(exc_info.value)

    def test_init_db_main_returns_1_on_connection_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(
            "database.init_db.test_connection",
            lambda: (_ for _ in ()).throw(DatabaseConnectionError("safe failure")),
        )
        assert init_db_main() == 1
        assert "safe failure" in capsys.readouterr().err

    def test_init_db_main_returns_1_on_sqlalchemy_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("database.init_db.test_connection", lambda: True)
        monkeypatch.setattr(
            Base.metadata,
            "create_all",
            lambda bind: (_ for _ in ()).throw(SQLAlchemyError("ddl error")),
        )
        assert init_db_main() == 1
        assert "Database initialization failed" in capsys.readouterr().err


class TestSessionsAndTransactions:
    def test_session_factory_and_closure(self, mocker) -> None:
        init_db()
        factory = get_session_factory()
        assert factory is get_session_factory()

        spy_close = mocker.spy(Session, "close")
        with get_db_session() as session:
            assert session.execute(text("SELECT 1")).scalar_one() == 1
        assert spy_close.call_count >= 1

    def test_transaction_commit_persists_ticket(self) -> None:
        init_db()
        with get_db_session() as session:
            ticket = Ticket(
                ticket_number="TKT-20261212-AAA111",
                customer_name="Alice",
                customer_email="alice@example.com",
                subject="Sync test",
                description="Testing commit persistence.",
                category="General",
            )
            session.add(ticket)
            session.commit()

        with get_db_session() as verify_session:
            saved = verify_session.execute(
                select(Ticket).where(Ticket.ticket_number == "TKT-20261212-AAA111")
            ).scalar_one()
            assert saved.status == "Open"
            assert saved.priority == "Medium"
            assert "TKT-20261212-AAA111" in repr(saved)

    def test_transaction_rollback_after_failure(self, mocker) -> None:
        init_db()
        spy_rollback = mocker.spy(Session, "rollback")
        spy_close = mocker.spy(Session, "close")

        with pytest.raises(RuntimeError, match="boom"):
            with get_db_session() as session:
                session.add(
                    Ticket(
                        ticket_number="TKT-20261212-BBB222",
                        customer_name="Bob",
                        customer_email="bob@example.com",
                        subject="Rollback test",
                        description="Should not persist.",
                        category="Billing",
                    )
                )
                session.flush()
                raise RuntimeError("boom")

        assert spy_rollback.call_count >= 1
        assert spy_close.call_count >= 1

        with get_db_session() as verify_session:
            missing = verify_session.execute(
                select(Ticket).where(Ticket.ticket_number == "TKT-20261212-BBB222")
            ).scalar_one_or_none()
            assert missing is None

    def test_model_constraints_reject_invalid_status_and_duplicate_number(self) -> None:
        init_db()
        with get_db_session() as session:
            session.add(
                Ticket(
                    ticket_number="TKT-20261212-DUP001",
                    customer_name="Alice",
                    customer_email="alice@example.com",
                    subject="First",
                    description="First ticket.",
                    category="Support",
                )
            )
            session.commit()

        with pytest.raises(IntegrityError):
            with get_db_session() as session:
                session.add(
                    Ticket(
                        ticket_number="TKT-20261212-DUP001",
                        customer_name="Bob",
                        customer_email="bob@example.com",
                        subject="Duplicate",
                        description="Duplicate number.",
                        category="Support",
                    )
                )
                session.commit()

        with pytest.raises(IntegrityError):
            with get_db_session() as session:
                session.add(
                    Ticket(
                        ticket_number="TKT-20261212-BAD999",
                        customer_name="Alice",
                        customer_email="alice@example.com",
                        subject="Invalid status",
                        description="Should violate check constraint.",
                        category="Support",
                        status="InvalidStatus",
                    )
                )
                session.commit()
