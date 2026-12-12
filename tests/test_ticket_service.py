"""Unit and integration tests for services/ticket_service.py and auth_service.py."""

from __future__ import annotations

import re
import time

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from database.models import Ticket
from services.auth_service import (
    AuthenticatedIdentity,
    AuthenticationError,
    AuthorizationError,
    hash_password,
    is_admin_configured,
    issue_customer_session_token,
    require_admin,
    require_authenticated_customer,
    verify_admin_credentials,
    verify_customer_session_token,
)
from services.ticket_service import (
    DuplicateTicketError,
    TicketDatabaseError,
    TicketNotFoundError,
    admin_get_ticket,
    admin_update_ticket,
    create_ticket,
    generate_ticket_number,
    get_all_tickets,
    get_customer_tickets,
    get_ticket,
    serialize_ticket,
    track_ticket_status,
    update_ticket,
)
from utils.constants import DEFAULT_TICKET_PRIORITY, DEFAULT_TICKET_STATUS
from utils.validators import ValidationError


class TestCreateTicket:
    def test_create_valid_ticket_defaults_and_persistence(
        self,
        db_session: Session,
        test_session_factory: sessionmaker[Session],
    ) -> None:
        created = create_ticket(
            customer_name="  Alice Smith  ",
            customer_email="  Alice@Example.com ",
            subject="  Cannot log in  ",
            description="  Receiving 401 error on login.  ",
            category="  Authentication ",
            session=db_session,
        )

        assert re.match(r"^TKT-\d{8}-[A-F0-9]{6}$", created["ticket_number"])
        assert created["customer_name"] == "Alice Smith"
        assert created["customer_email"] == "alice@example.com"
        assert created["priority"] == DEFAULT_TICKET_PRIORITY
        assert created["status"] == DEFAULT_TICKET_STATUS
        assert created["created_at"] is not None
        assert created["updated_at"] is not None

        with test_session_factory() as fresh_session:
            persisted = fresh_session.get(Ticket, created["id"])
            assert persisted is not None
            assert persisted.ticket_number == created["ticket_number"]
            assert persisted.status == "Open"
            assert persisted.priority == "Medium"

    def test_create_ticket_with_explicit_priority(self, db_session: Session) -> None:
        created = create_ticket(
            customer_name="Alice",
            customer_email="alice@example.com",
            subject="Outage",
            description="Service down.",
            category="Infrastructure",
            priority="critical",
            session=db_session,
        )
        assert created["priority"] == "Critical"

    @pytest.mark.parametrize(
        "kwargs",
        [
            {
                "customer_name": "",
                "customer_email": "alice@example.com",
                "subject": "Sub",
                "description": "Desc",
                "category": "Cat",
            },
            {
                "customer_name": "Alice",
                "customer_email": "bad-email",
                "subject": "Sub",
                "description": "Desc",
                "category": "Cat",
            },
            {
                "customer_name": "Alice",
                "customer_email": "alice@example.com",
                "subject": "   ",
                "description": "Desc",
                "category": "Cat",
            },
            {
                "customer_name": "Alice",
                "customer_email": "alice@example.com",
                "subject": "Sub",
                "description": "",
                "category": "Cat",
            },
            {
                "customer_name": "Alice",
                "customer_email": "alice@example.com",
                "subject": "Sub",
                "description": "Desc",
                "category": "Cat",
                "priority": "Urgent",
            },
        ],
    )
    def test_create_ticket_rejects_invalid_inputs(
        self, db_session: Session, kwargs: dict[str, str]
    ) -> None:
        with pytest.raises(ValidationError):
            create_ticket(**kwargs, session=db_session)

    def test_create_ticket_retries_duplicate_ticket_number(
        self, db_session: Session, mocker
    ) -> None:
        existing = create_ticket(
            "Alice", "alice@example.com", "First", "Desc 1", "General", session=db_session
        )
        dup_num = existing["ticket_number"]
        unique_num = "TKT-20261212-NEW999"

        mocker.patch(
            "services.ticket_service.generate_ticket_number",
            side_effect=[dup_num, unique_num],
        )

        second = create_ticket(
            "Alice", "alice@example.com", "Second", "Desc 2", "General", session=db_session
        )
        assert second["ticket_number"] == unique_num

    def test_create_ticket_raises_duplicate_error_when_retries_exhausted(
        self, db_session: Session, mocker
    ) -> None:
        existing = create_ticket(
            "Alice", "alice@example.com", "First", "Desc 1", "General", session=db_session
        )
        mocker.patch(
            "services.ticket_service.generate_ticket_number",
            return_value=existing["ticket_number"],
        )

        with pytest.raises(DuplicateTicketError):
            create_ticket(
                "Alice", "alice@example.com", "Second", "Desc 2", "General", session=db_session
            )

    def test_create_ticket_rolls_back_on_database_error(
        self, db_session: Session, mocker
    ) -> None:
        mocker.patch.object(
            db_session,
            "commit",
            side_effect=SQLAlchemyError("postgresql://user:secret@host/db failed"),
        )
        spy_rollback = mocker.spy(db_session, "rollback")

        with pytest.raises(TicketDatabaseError) as exc_info:
            create_ticket(
                "Alice", "alice@example.com", "Sub", "Desc", "Cat", session=db_session
            )

        assert spy_rollback.call_count >= 1
        assert "secret" not in str(exc_info.value)
        assert "postgresql://" not in str(exc_info.value)


class TestRetrieveTicket:
    def test_retrieve_existing_ticket(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        created = create_ticket(
            "Alice", "alice@example.com", "Billing question", "Invoice wrong", "Billing",
            session=db_session,
        )
        retrieved = get_ticket(
            created["ticket_number"],
            "alice@example.com",
            auth_context=customer_identity,
            session=db_session,
        )
        assert retrieved == created

    def test_retrieve_nonexistent_ticket_raises_not_found(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        with pytest.raises(TicketNotFoundError):
            get_ticket(
                "TKT-20261212-000000",
                "alice@example.com",
                auth_context=customer_identity,
                session=db_session,
            )

    def test_retrieve_ticket_rejects_unauthenticated_and_wrong_customer(
        self,
        db_session: Session,
        other_customer_identity: AuthenticatedIdentity,
    ) -> None:
        created = create_ticket(
            "Alice", "alice@example.com", "Secret issue", "Private details", "Account",
            session=db_session,
        )

        with pytest.raises(AuthorizationError):
            get_ticket(created["ticket_number"], "alice@example.com", session=db_session)

        with pytest.raises(AuthorizationError):
            get_ticket(
                created["ticket_number"],
                "bob@example.com",
                auth_context=other_customer_identity,
                session=db_session,
            )

        with pytest.raises(AuthorizationError):
            get_ticket(
                created["ticket_number"],
                "alice@example.com",
                auth_context=other_customer_identity,
                session=db_session,
            )


class TestUpdateTicket:
    def test_customer_updates_permitted_fields_and_persists(
        self,
        db_session: Session,
        test_session_factory: sessionmaker[Session],
        customer_identity: AuthenticatedIdentity,
    ) -> None:
        created = create_ticket(
            "Alice", "alice@example.com", "Old subject", "Old desc", "General",
            session=db_session,
        )
        time.sleep(0.01)

        updated = update_ticket(
            created["ticket_number"],
            "alice@example.com",
            {
                "subject": "  New subject  ",
                "description": "  New description  ",
                "category": "  Billing  ",
            },
            auth_context=customer_identity,
            session=db_session,
        )

        assert updated["subject"] == "New subject"
        assert updated["description"] == "New description"
        assert updated["category"] == "Billing"
        assert updated["status"] == "Open"
        assert updated["updated_at"] != created["updated_at"]

        with test_session_factory() as fresh_session:
            persisted = get_ticket(
                created["ticket_number"],
                "alice@example.com",
                auth_context=customer_identity,
                session=fresh_session,
            )
            assert persisted["subject"] == "New subject"
            assert persisted["description"] == "New description"
            assert persisted["category"] == "Billing"

    @pytest.mark.parametrize(
        "restricted_updates",
        [
            {"status": "Closed"},
            {"priority": "Critical"},
            {"ticket_number": "TKT-20261212-FFFFFF"},
            {"customer_email": "bob@example.com"},
            {"customer_name": "Mallory"},
        ],
    )
    def test_customer_cannot_modify_restricted_fields(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        restricted_updates: dict[str, str],
    ) -> None:
        created = create_ticket(
            "Alice", "alice@example.com", "Subject", "Description", "General",
            session=db_session,
        )
        with pytest.raises(AuthorizationError):
            update_ticket(
                created["ticket_number"],
                "alice@example.com",
                restricted_updates,
                auth_context=customer_identity,
                session=db_session,
            )

    def test_update_nonexistent_and_invalid_updates(
        self, db_session: Session, customer_identity: AuthenticatedIdentity
    ) -> None:
        with pytest.raises(TicketNotFoundError):
            update_ticket(
                "TKT-20261212-000000",
                "alice@example.com",
                {"subject": "Valid"},
                auth_context=customer_identity,
                session=db_session,
            )

        with pytest.raises(ValidationError):
            update_ticket(
                "TKT-20261212-000000",
                "alice@example.com",
                {},
                auth_context=customer_identity,
                session=db_session,
            )

        with pytest.raises(ValidationError):
            update_ticket(
                "TKT-20261212-000000",
                "alice@example.com",
                {"unknown_field": "x"},
                auth_context=customer_identity,
                session=db_session,
            )


class TestTrackTicketStatus:
    def test_track_ticket_status_matches_database(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        admin_identity: AuthenticatedIdentity,
    ) -> None:
        created = create_ticket(
            "Alice", "alice@example.com", "Slow dashboard", "Takes 20s", "Performance",
            session=db_session,
        )
        admin_update_ticket(
            created["ticket_number"],
            {"status": "In Progress", "priority": "High"},
            auth_context=admin_identity,
            session=db_session,
        )

        tracked = track_ticket_status(
            created["ticket_number"],
            "alice@example.com",
            auth_context=customer_identity,
            session=db_session,
        )
        assert tracked["ticket_number"] == created["ticket_number"]
        assert tracked["status"] == "In Progress"
        assert tracked["priority"] == "High"
        assert tracked["created_at"] == created["created_at"]
        assert tracked["updated_at"] is not None

    def test_track_nonexistent_and_unauthorized(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        other_customer_identity: AuthenticatedIdentity,
    ) -> None:
        with pytest.raises(TicketNotFoundError):
            track_ticket_status(
                "TKT-20261212-000000",
                "alice@example.com",
                auth_context=customer_identity,
                session=db_session,
            )

        created = create_ticket(
            "Alice", "alice@example.com", "Issue", "Details", "General",
            session=db_session,
        )
        with pytest.raises(AuthorizationError):
            track_ticket_status(created["ticket_number"], "alice@example.com", session=db_session)

        with pytest.raises(AuthorizationError):
            track_ticket_status(
                created["ticket_number"],
                "bob@example.com",
                auth_context=other_customer_identity,
                session=db_session,
            )


class TestSupportingAndAdminOperations:
    def test_supporting_helpers_and_customer_tickets(
        self,
        db_session: Session,
        customer_identity: AuthenticatedIdentity,
        other_customer_identity: AuthenticatedIdentity,
    ) -> None:
        t1 = create_ticket(
            "Alice", "alice@example.com", "A1", "D1", "Billing", session=db_session
        )
        create_ticket(
            "Bob", "bob@example.com", "B1", "D2", "Account", session=db_session
        )

        num = generate_ticket_number()
        assert re.match(r"^TKT-\d{8}-[A-F0-9]{6}$", num)

        alice_tickets = get_customer_tickets(
            "alice@example.com", auth_context=customer_identity, status="Open", session=db_session
        )
        assert len(alice_tickets) == 1
        assert alice_tickets[0]["ticket_number"] == t1["ticket_number"]

        with pytest.raises(AuthorizationError):
            get_customer_tickets(
                "alice@example.com", auth_context=other_customer_identity, session=db_session
            )

        orm_ticket = db_session.get(Ticket, t1["id"])
        assert orm_ticket is not None
        serialized = serialize_ticket(orm_ticket)
        assert serialized["ticket_number"] == t1["ticket_number"]

    def test_admin_can_list_filter_view_and_update_status_and_priority(
        self,
        db_session: Session,
        admin_identity: AuthenticatedIdentity,
        customer_identity: AuthenticatedIdentity,
    ) -> None:
        t1 = create_ticket(
            "Alice", "alice@example.com", "Urgent bug", "Crash", "Bugs",
            priority="Low", session=db_session,
        )
        create_ticket(
            "Bob", "bob@example.com", "Question", "How to export", "General",
            priority="Medium", session=db_session,
        )

        # Unauthorized & customer callers rejected
        for caller in (None, customer_identity):
            with pytest.raises(AuthorizationError):
                get_all_tickets(auth_context=caller, session=db_session)
            with pytest.raises(AuthorizationError):
                admin_get_ticket(t1["ticket_number"], auth_context=caller, session=db_session)
            with pytest.raises(AuthorizationError):
                admin_update_ticket(
                    t1["ticket_number"], {"status": "Resolved"}, auth_context=caller, session=db_session
                )

        # Admin updates status and priority
        updated = admin_update_ticket(
            t1["ticket_number"],
            {"status": "Resolved", "priority": "Critical"},
            auth_context=admin_identity,
            session=db_session,
        )
        assert updated["status"] == "Resolved"
        assert updated["priority"] == "Critical"

        # Admin filters and fetches detail
        filtered = get_all_tickets(
            auth_context=admin_identity,
            ticket_number=t1["ticket_number"][-6:],
            customer_email="alice",
            status="Resolved",
            priority="Critical",
            session=db_session,
        )
        assert len(filtered) == 1
        assert filtered[0]["ticket_number"] == t1["ticket_number"]

        detail = admin_get_ticket(
            t1["ticket_number"], auth_context=admin_identity, session=db_session
        )
        assert detail["status"] == "Resolved"

        with pytest.raises(ValidationError):
            admin_update_ticket(
                t1["ticket_number"],
                {"ticket_number": "TKT-20261212-NOPE01"},
                auth_context=admin_identity,
                session=db_session,
            )


class TestAuthService:
    def test_admin_credential_verification_and_failures(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert is_admin_configured() is True
        admin = verify_admin_credentials("support_admin", "TestAdmin!2026")
        assert admin.role == "admin"
        assert require_admin(admin).user_id == "support_admin"

        with pytest.raises(AuthenticationError):
            verify_admin_credentials("support_admin", "WrongPassword")

        monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)
        monkeypatch.setenv("ADMIN_PASSWORD", "PlaintextSecret1")
        assert verify_admin_credentials("support_admin", "PlaintextSecret1").role == "admin"

        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        assert is_admin_configured() is False
        with pytest.raises(AuthenticationError):
            verify_admin_credentials("support_admin", "PlaintextSecret1")

    def test_customer_session_token_roundtrip_and_tamper_rejection(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        token = issue_customer_session_token("Alice@Example.com", user_id="u-1", ttl_seconds=60)
        identity = verify_customer_session_token(token)
        assert identity.email == "alice@example.com"
        assert require_authenticated_customer(identity, "alice@example.com") == identity

        tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
        with pytest.raises(AuthenticationError):
            verify_customer_session_token(tampered)

        expired = issue_customer_session_token("alice@example.com", ttl_seconds=1)
        future_time = time.time() + 120
        monkeypatch.setattr("services.auth_service.time.time", lambda: future_time)
        with pytest.raises(AuthenticationError, match="expired"):
            verify_customer_session_token(expired)

        monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)
        with pytest.raises(AuthenticationError):
            issue_customer_session_token("alice@example.com")
        with pytest.raises(AuthenticationError):
            verify_customer_session_token(token)

    def test_invalid_role_and_hash_password_validation(self) -> None:
        with pytest.raises(AuthorizationError):
            AuthenticatedIdentity(role="superuser")
        with pytest.raises(AuthorizationError):
            AuthenticatedIdentity(role="customer", email=None)
        with pytest.raises(ValueError):
            hash_password("")
