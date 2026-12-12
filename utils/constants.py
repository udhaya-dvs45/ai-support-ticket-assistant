"""Application-wide constants for the AI Support Ticket Management Assistant."""

from __future__ import annotations

# Ticket statuses
STATUS_OPEN = "Open"
STATUS_IN_PROGRESS = "In Progress"
STATUS_RESOLVED = "Resolved"
STATUS_CLOSED = "Closed"

TICKET_STATUSES: tuple[str, ...] = (
    STATUS_OPEN,
    STATUS_IN_PROGRESS,
    STATUS_RESOLVED,
    STATUS_CLOSED,
)
VALID_TICKET_STATUSES: frozenset[str] = frozenset(TICKET_STATUSES)
DEFAULT_TICKET_STATUS = STATUS_OPEN

# Ticket priorities
PRIORITY_LOW = "Low"
PRIORITY_MEDIUM = "Medium"
PRIORITY_HIGH = "High"
PRIORITY_CRITICAL = "Critical"

TICKET_PRIORITIES: tuple[str, ...] = (
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    PRIORITY_HIGH,
    PRIORITY_CRITICAL,
)
VALID_TICKET_PRIORITIES: frozenset[str] = frozenset(TICKET_PRIORITIES)
DEFAULT_TICKET_PRIORITY = PRIORITY_MEDIUM

# Ticket number formatting and generation
TICKET_NUMBER_PREFIX = "TKT"
TICKET_NUMBER_PATTERN = r"^TKT-[A-Z0-9-]{4,28}$"
MAX_TICKET_NUMBER_LENGTH = 32
MAX_TICKET_GENERATION_ATTEMPTS = 5

# Field length limits aligned with database/models.py
MIN_TEXT_LENGTH = 1
MAX_CUSTOMER_NAME_LENGTH = 150
MAX_CUSTOMER_EMAIL_LENGTH = 255
MAX_SUBJECT_LENGTH = 255
MAX_CATEGORY_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 5000

# Role-based field update permissions
CUSTOMER_UPDATABLE_FIELDS: frozenset[str] = frozenset(
    {"subject", "description", "category"}
)
ADMIN_UPDATABLE_FIELDS: frozenset[str] = frozenset(
    {"subject", "description", "category", "priority", "status"}
)
RESTRICTED_CUSTOMER_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "ticket_number",
        "customer_name",
        "customer_email",
        "priority",
        "status",
        "created_at",
        "updated_at",
    }
)

# Pagination defaults
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

# Authorization roles
ROLE_CUSTOMER = "customer"
ROLE_ADMIN = "admin"
VALID_ROLES: frozenset[str] = frozenset({ROLE_CUSTOMER, ROLE_ADMIN})
