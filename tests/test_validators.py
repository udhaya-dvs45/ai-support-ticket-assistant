"""Unit tests for utils/validators.py."""

from __future__ import annotations

import pytest

from utils.constants import (
    MAX_CATEGORY_LENGTH,
    MAX_CUSTOMER_NAME_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_PAGE_SIZE,
    MAX_SUBJECT_LENGTH,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
)
from utils.validators import (
    ValidationError,
    validate_category,
    validate_customer_email,
    validate_customer_name,
    validate_description,
    validate_pagination,
    validate_priority,
    validate_status,
    validate_subject,
    validate_ticket_number,
)


class TestCustomerNameValidation:
    def test_valid_customer_name_trims_whitespace(self) -> None:
        assert validate_customer_name("  Alice Smith  ") == "Alice Smith"

    @pytest.mark.parametrize("bad_name", ["", "   ", "\t\n", None, 123])
    def test_empty_or_non_string_customer_name_rejected(self, bad_name: object) -> None:
        with pytest.raises(ValidationError):
            validate_customer_name(bad_name)

    def test_customer_name_exceeding_max_length_rejected(self) -> None:
        with pytest.raises(ValidationError):
            validate_customer_name("A" * (MAX_CUSTOMER_NAME_LENGTH + 1))


class TestEmailValidation:
    def test_valid_email_normalized_and_trimmed(self) -> None:
        assert validate_customer_email("  Alice.Smith@Example.COM ") == "alice.smith@example.com"

    @pytest.mark.parametrize(
        "bad_email",
        ["", "   ", "not-an-email", "missing@", "@example.com", "a b@example.com", None],
    )
    def test_invalid_email_rejected(self, bad_email: object) -> None:
        with pytest.raises(ValidationError):
            validate_customer_email(bad_email)


class TestTextFieldsValidation:
    def test_valid_subject_and_description_and_category(self) -> None:
        assert validate_subject("  Login Issue ") == "Login Issue"
        assert validate_description("  Cannot sign in. ") == "Cannot sign in."
        assert validate_category("  Billing ") == "Billing"

    @pytest.mark.parametrize("bad_value", ["", "   ", None, 42])
    def test_empty_subject_rejected(self, bad_value: object) -> None:
        with pytest.raises(ValidationError):
            validate_subject(bad_value)

    @pytest.mark.parametrize("bad_value", ["", "   ", None, 42])
    def test_empty_description_rejected(self, bad_value: object) -> None:
        with pytest.raises(ValidationError):
            validate_description(bad_value)

    @pytest.mark.parametrize("bad_value", ["", "   ", None, 42])
    def test_empty_category_rejected(self, bad_value: object) -> None:
        with pytest.raises(ValidationError):
            validate_category(bad_value)

    def test_overlong_text_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            validate_subject("S" * (MAX_SUBJECT_LENGTH + 1))
        with pytest.raises(ValidationError):
            validate_description("D" * (MAX_DESCRIPTION_LENGTH + 1))
        with pytest.raises(ValidationError):
            validate_category("C" * (MAX_CATEGORY_LENGTH + 1))


class TestPriorityAndStatusValidation:
    @pytest.mark.parametrize("priority", TICKET_PRIORITIES)
    def test_valid_priorities(self, priority: str) -> None:
        assert validate_priority(priority) == priority
        assert validate_priority(f"  {priority.lower()} ") == priority

    @pytest.mark.parametrize("bad_priority", ["", "   ", "Urgent", "P0", None, 1])
    def test_invalid_priority_rejected(self, bad_priority: object) -> None:
        with pytest.raises(ValidationError):
            validate_priority(bad_priority)

    @pytest.mark.parametrize("status", TICKET_STATUSES)
    def test_valid_statuses(self, status: str) -> None:
        assert validate_status(status) == status
        assert validate_status(f" {status.upper()} ") == status

    @pytest.mark.parametrize("bad_status", ["", "   ", "Pending", "Deleted", None, 0])
    def test_invalid_status_rejected(self, bad_status: object) -> None:
        with pytest.raises(ValidationError):
            validate_status(bad_status)


class TestTicketNumberValidation:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("TKT-20261212-A1B2C3", "TKT-20261212-A1B2C3"),
            ("  tkt-20261212-ab12cd ", "TKT-20261212-AB12CD"),
            ("TKT-12345", "TKT-12345"),
        ],
    )
    def test_valid_ticket_number(self, raw: str, expected: str) -> None:
        assert validate_ticket_number(raw) == expected

    @pytest.mark.parametrize(
        "bad_number",
        ["", "   ", "12345", "BAD-2026-1234", "TKT-12", "TKT-!@#$%", None],
    )
    def test_invalid_ticket_number_rejected(self, bad_number: object) -> None:
        with pytest.raises(ValidationError):
            validate_ticket_number(bad_number)


class TestPaginationValidation:
    def test_valid_pagination(self) -> None:
        assert validate_pagination(25, 10) == (25, 10)

    @pytest.mark.parametrize(
        "limit, offset",
        [
            (0, 0),
            (-1, 0),
            (MAX_PAGE_SIZE + 1, 0),
            (True, 0),
            ("10", 0),
            (10, -1),
            (10, False),
            (10, "0"),
        ],
    )
    def test_invalid_pagination_rejected(self, limit: object, offset: object) -> None:
        with pytest.raises(ValidationError):
            validate_pagination(limit, offset)
